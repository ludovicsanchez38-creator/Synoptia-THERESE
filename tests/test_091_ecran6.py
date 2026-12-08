"""0.91, lot ecran6 : interface et fil de conversation (sixième vague de personas).

Point 2 (Bruno) : Mistral a imité la trace interne du moteur
(« [Trace du logiciel : …] », TRACE_TOUR_DE_CARTE) et l'a écrite dans sa
réponse, affichée telle quelle. Aucune note de cette famille ne s'affiche ni
ne s'enregistre, en flux, au rechargement et à l'export ; le reste de la
réponse et un texte légitime entre crochets restent.
"""

import json
from datetime import datetime
from types import SimpleNamespace

import httpx
from app.models.entities import Conversation, Message
from app.routers.chat import _conversation_to_markdown
from app.services.consentements import enregistrer_accord
from app.services.notes_du_logiciel import FiltreNotesDuLogiciel, retirer_notes_du_logiciel

from tests.test_091_ecran3 import _transport
from tests.test_t4_7_rfc import evenements, preparer

TRACE_IMITEE = ("[Trace du logiciel : les cartes annoncées ci-dessus proviennent des appels d'outils ; "
                "écrire qu'une carte attend n'en crée aucune.]")
NOTE_ECRAN5 = ("[Note du logiciel : avant cet appel, tu as déjà écrit à l'utilisateur ce texte, "
               "qu'il a sous les yeux : « Je prépare la commande ». Ne le redis pas.]")
AVANT = "La commande de Garage Duval est prête [voir la ligne 2] : 4 pneus, 480 € HT."
APRES = "Valide la carte pour l'enregistrer dans Odoo."


def _sse_en_morceaux(texte: str, taille: int = 7) -> str:
    morceaux = [{"choices": [{"index": 0, "delta": {"content": texte[i:i + taille]}, "finish_reason": None}]}
                for i in range(0, len(texte), taille)]
    morceaux.append({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
    return "".join("data: " + json.dumps(m) + "\n\n" for m in morceaux) + "data: [DONE]\n\n"


async def test_une_trace_imitee_ne_s_affiche_ni_ne_s_enregistre(client, monkeypatch):
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    reponse = f"{AVANT}\n\n{TRACE_IMITEE}\n\n{APRES}"
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport([_sse_en_morceaux(reponse)], envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": "Prépare la commande de Garage Duval.", "include_memory": False, "stream": True}))
    texte = "".join(e.get("content") or "" for e in ev if e.get("type") == "text")
    assert "Trace du logiciel" not in texte
    # Rien d'avalé : ni ce qui précède (crochets légitimes compris), ni ce qui suit.
    assert AVANT in texte and APRES in texte, texte
    fil = next(e["conversation_id"] for e in ev if e.get("conversation_id"))
    messages = (await client.get(f"/api/chat/conversations/{fil}/messages")).json()
    reponse_gardee = next(m["content"] for m in messages if m["role"] == "assistant")
    assert "Trace du logiciel" not in reponse_gardee
    assert AVANT in reponse_gardee and APRES in reponse_gardee


async def test_une_trace_deja_enregistree_ne_revient_ni_au_rechargement_ni_a_l_export(client, db_session):
    conv = Conversation(title="Commande Duval")
    db_session.add(conv)
    await db_session.commit()
    db_session.add(Message(conversation_id=conv.id, role="user", content="Prépare la commande."))
    db_session.add(Message(conversation_id=conv.id, role="assistant", model="mistral-large-latest",
                           content=f"{AVANT}\n\n{TRACE_IMITEE}\n\n{APRES}"))
    await db_session.commit()
    messages = (await client.get(f"/api/chat/conversations/{conv.id}/messages")).json()
    rechargee = next(m["content"] for m in messages if m["role"] == "assistant")
    assert "Trace du logiciel" not in rechargee and AVANT in rechargee and APRES in rechargee
    export = await client.get(f"/api/chat/conversations/{conv.id}/export?format=md")
    assert export.status_code == 200, export.text
    from app.services.skills import get_skills_registry

    texte = (get_skills_registry().output_dir / export.json()["file_name"]).read_text(encoding="utf-8")
    assert "Trace du logiciel" not in texte and APRES in texte


def test_l_export_retire_une_trace_et_garde_le_reste():
    conv = SimpleNamespace(title="Commande", created_at=datetime(2026, 12, 7, 10, 0))
    msg = SimpleNamespace(role="assistant", content=f"{AVANT} {TRACE_IMITEE} {APRES}", model="mistral-large-latest",
                          provider="mistral", created_at=datetime(2026, 12, 7, 10, 1))
    md = _conversation_to_markdown(conv, [msg])
    assert "Trace du logiciel" not in md
    assert AVANT in md and APRES in md


def test_la_note_du_lot_ecran5_recopiee_est_retiree_aussi():
    assert retirer_notes_du_logiciel(f"{NOTE_ECRAN5}\n\n{APRES}") == APRES


def test_coupee_n_importe_ou_la_note_est_retiree_pareil():
    texte = f"{AVANT}\n\n{TRACE_IMITEE}\n\n{APRES}"
    attendu = retirer_notes_du_logiciel(texte)
    for taille in (1, 2, 3, 5, 11, 40):
        filtre = FiltreNotesDuLogiciel()
        sortie = "".join(filtre.pousser(texte[i:i + taille]) for i in range(0, len(texte), taille)) + filtre.vider()
        assert sortie == attendu, taille
    assert attendu == f"{AVANT}\n\n{APRES}"


def test_un_texte_legitime_entre_crochets_reste_intact():
    for texte in ("Voir [l'annexe 2] et [Trace] du chantier.", "Un lien [Tracé GPS](https://exemple.fr).",
                  "Réponse qui finit par [Trace du"):
        assert retirer_notes_du_logiciel(texte) == texte


def test_une_note_non_fermee_n_avale_pas_la_suite():
    texte = f"{AVANT}\n\n[Trace du logiciel : les cartes viennent d'un appel d'outil\n\n{APRES}"
    sortie = retirer_notes_du_logiciel(texte)
    assert "Trace du logiciel" not in sortie
    assert AVANT in sortie and APRES in sortie
