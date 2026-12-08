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


# Point 3 (Karim, Synthetic) : dans la reprise après recherche, web_search n'est
# pas offert (garde voulue : pas de recherche en chaîne). Le modèle l'appelait
# quand même, recevait « pas disponible pour ce tour », annonçait « Je complète
# sur France 2030… » et redisait ce paragraphe mot pour mot.

from app.routers.chat import RESULTAT_OUTIL_NON_PROPOSE  # noqa: E402
from app.services.notes_du_logiciel import sans_paragraphe_redit  # noqa: E402

from tests.test_091_ecran5 import _texte_puis_outil  # noqa: E402
from tests.test_t4_5_chemins_differes import texte_sse  # noqa: E402

REDIT = "Les premières recherches aboutissent pour l’ADEME et Bpifrance. Je complète sur France 2030 et les échéances 2026."


async def test_un_outil_non_propose_reste_refuse_et_le_modele_sait_quoi_ne_pas_annoncer(client, monkeypatch):
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    reponses = [_texte_puis_outil("Je cherche.", "outil_fantome", {"query": "France 2030"}),
                texte_sse("Je n'ai pas pu vérifier France 2030.")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": "Quelles aides pour ma PME ?", "include_memory": False, "stream": True}))
    assert len(envois) == 2, ev
    resultat = next(m for m in json.loads(envois[1])["messages"] if m["role"] == "tool")
    # La garde ne bouge pas : rien d'exécuté ; le modèle reçoit une consigne claire.
    assert "n'a pas été exécuté" in resultat["content"]
    assert "N'annonce pas" in resultat["content"]
    # (suivi de la note du lot ecran5 sur le texte déjà affiché)
    assert resultat["content"].startswith(RESULTAT_OUTIL_NON_PROPOSE.format(nom="outil_fantome"))


def test_un_paragraphe_redit_a_la_typographie_pres_n_est_garde_qu_une_fois():
    double = REDIT.replace("’", "'").replace(" et les", "  et les")
    texte = f"{REDIT}\n\n{double}\n\nLa recherche n'a pas permis de confirmer un guichet France 2030."
    assert sans_paragraphe_redit(texte) == (
        f"{REDIT}\n\nLa recherche n'a pas permis de confirmer un guichet France 2030.")


def test_un_rappel_plus_loin_ou_un_paragraphe_voisin_different_reste():
    assert sans_paragraphe_redit("A.\n\nB.\n\nA.") == "A.\n\nB.\n\nA."
    assert sans_paragraphe_redit(f"{REDIT}\n\n{REDIT} Et plus.") == f"{REDIT}\n\n{REDIT} Et plus."


def test_la_reprise_apres_recherche_passe_par_le_filet():
    import inspect

    from app.routers import chat

    assert "sans_paragraphe_redit(texte)" in inspect.getsource(chat._jouer_la_reprise)


# Point 4 (Bruno, Mistral) : « L'action n'a pas abouti : Vous n'êtes pas autorisé
# à accéder aux enregistrements 'Modèles' (ir.model). … Contactez votre
# administrateur », affiché brut. Le serveur Odoo attrape ce refus (list_models,
# « Failed to query models in YOLO mode ») et rend un résultat réussi qui porte
# `error` : le chemin du lot odoo4 ne voyait que les échecs de transport.

import pytest  # noqa: E402
from app.routers import chat as routeur_chat  # noqa: E402
from app.services import mcp_odoo  # noqa: E402
from app.services.mcp_service import ToolCallResult  # noqa: E402

from tests.test_091_odoo4_conversation import _confirmer  # noqa: E402

REFUS_IR_MODEL = ("Vous n'êtes pas autorisé à accéder aux enregistrements 'Modèles' (ir.model).' \n\nCette opération "
                  "est autorisée pour les groupes suivants :\n\t- Administration/Droits d'accès\n\nContactez votre "
                  "administrateur pour demander l'accès si nécessaire.")


def _resultat_mcp(donnees):
    return {"content": [{"type": "text", "text": json.dumps(donnees, ensure_ascii=False)}]}


@pytest.mark.parametrize("donnees", [
    {"error": REFUS_IR_MODEL},
    {"success": False, "error": REFUS_IR_MODEL, "models": []},
])
async def test_un_refus_d_odoo_rendu_dans_un_resultat_est_traduit_comme_celui_des_achats(monkeypatch, donnees):
    assert routeur_chat is not None
    payload, ecrits = await _confirmer(
        monkeypatch, ToolCallResult("list_models", "0fc69b51", True, result=_resultat_mcp(donnees)),
        outil="0fc69b51__list_models")
    assert payload["status"] == "refused"
    assert payload["result"] == mcp_odoo.ECHEC_ACCES_REFUSE
    assert "autorisé" not in payload["result"] and "administrateur pour demander" not in payload["result"]
    # Le message d'Odoo reste sous « Détail technique », jamais dans le fil.
    assert payload["detail_technique"].startswith("Vous n'êtes pas autorisé")
    assert ecrits == [mcp_odoo.ECHEC_ACCES_REFUSE]


async def test_un_refus_marque_is_error_est_traduit_aussi(monkeypatch):
    resultat = {"isError": True, "content": [{"type": "text", "text": REFUS_IR_MODEL}]}
    payload, _ = await _confirmer(monkeypatch, ToolCallResult("list_models", "0fc69b51", True, result=resultat),
                                  outil="0fc69b51__list_models")
    assert payload["result"] == mcp_odoo.ECHEC_ACCES_REFUSE


def test_un_resultat_normal_n_est_pas_pris_pour_un_refus():
    assert mcp_odoo.erreur_du_resultat(_resultat_mcp({"success": True, "records": []})) is None
    assert mcp_odoo.erreur_du_resultat(_resultat_mcp({"records": [{"name": "Gemini"}], "total": 1})) is None
    assert mcp_odoo.erreur_du_resultat({"content": [{"type": "text", "text": "texte libre"}]}) is None


# Point 5 (Bruno) : « active : oui », « autopost_bills : ask »,
# « email_normalized : … », « commercial_company_name : … » sur la fiche
# Gemini Furniture. Texte rendu par notre connecteur (presenter_resultat),
# pas par le modèle : traité à la source, comme le lot odoo4.

def test_la_fiche_odoo_ne_montre_plus_les_noms_de_champs_de_service():
    fiche = {"id": 11, "name": "Gemini Furniture", "active": True, "autopost_bills": "ask",
             "email_normalized": "john.b@tech.info", "street": "317 Fairchild Dr", "city": "Fairfield",
             "email": "john.b@tech.info", "phone": "+1 312 349 2324", "commercial_company_name": "Gemini Furniture"}
    texte = mcp_odoo.presenter_resultat("search_records", _resultat_mcp(
        {"model": "res.partner", "records": [fiche], "total": 1}))
    for brut in ("active", "autopost_bills", "email_normalized", "commercial_company_name"):
        assert brut not in texte, texte
    assert "- Société commerciale : Gemini Furniture" in texte
    assert "- E-mail : john.b@tech.info" in texte and "- Ville : Fairfield" in texte
