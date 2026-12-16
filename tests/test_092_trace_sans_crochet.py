"""0.92, défauts du 14/12, point 4 : une trace interne imitée SANS crochet.

Le modèle a ouvert sa réponse par une fausse trace du moteur, écrite sans le
crochet que le filtre de la 0.91 attendait (« Trace du logiciel, pas une
réponse rédigée : … »). Elle s'est affichée et enregistrée comme réponse.
Une ligne qui commence par cette marque ne s'affiche ni ne s'enregistre ;
une phrase ordinaire qui en parle reste. Données inventées.
"""

import httpx
from app.services.consentements import enregistrer_accord
from app.services.notes_du_logiciel import FiltreNotesDuLogiciel, retirer_notes_du_logiciel

from tests.test_091_ecran3 import _transport
from tests.test_091_ecran6 import _sse_en_morceaux
from tests.test_t4_7_rfc import evenements, preparer

TRACE = ("Trace du logiciel, pas une réponse rédigée : la carte a été écartée ; rien n'a été lancé. "
         "Signale-le et propose autre chose.")
SUITE = "Je n'ai pas encore les cours de la société Fictive SA. Veux-tu que je relance une recherche ?"


async def test_une_trace_sans_crochet_en_tete_ne_s_affiche_ni_ne_s_enregistre(client, monkeypatch):
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    reponse = f"{TRACE}\n\n{SUITE}"
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport([_sse_en_morceaux(reponse, 5)], envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": "Où en sont les cours de Fictive SA ?", "include_memory": False, "stream": True}))
    texte = "".join(e.get("content") or "" for e in ev if e.get("type") == "text")
    assert "Trace du logiciel" not in texte, texte
    assert texte.strip() == SUITE
    fil = next(e["conversation_id"] for e in ev if e.get("conversation_id"))
    messages = (await client.get(f"/api/chat/conversations/{fil}/messages")).json()
    gardee = next(m["content"] for m in messages if m["role"] == "assistant")
    assert "Trace du logiciel" not in gardee and SUITE in gardee


def test_les_formes_mises_en_forme_sont_retirees_aussi():
    for ligne in (TRACE, f"**Trace du logiciel** : {SUITE[:20]}", f"> Note du logiciel : {SUITE[:30]}",
                  "« Trace du logiciel : l'action a échoué. »", "_Note du logiciel_ - ne le redis pas."):
        assert retirer_notes_du_logiciel(f"Bonjour.\n\n{ligne}\n\n{SUITE}") == f"Bonjour.\n\n{SUITE}", ligne
        assert retirer_notes_du_logiciel(f"{ligne}\n{SUITE}") == SUITE, ligne


def test_une_phrase_qui_parle_de_la_trace_reste():
    for texte in ("La trace du logiciel montre une erreur de connexion.",
                  "Bonjour.\nTrace du logiciel conservée dans le journal.",
                  "Bonjour.\n\nTrace du logiciel",
                  "Bonjour, voici la Trace du logiciel : rien à signaler."):
        assert retirer_notes_du_logiciel(texte) == texte, texte


def test_coupee_n_importe_ou_la_ligne_de_note_est_retiree_pareil():
    texte = f"Bonjour.\n\n**{TRACE}**\n\n{SUITE}\n> Note du logiciel : fin."
    attendu = retirer_notes_du_logiciel(texte)
    assert attendu == f"Bonjour.\n\n{SUITE}\n"
    for taille in (1, 2, 3, 5, 11, 40):
        filtre = FiltreNotesDuLogiciel()
        sortie = "".join(filtre.pousser(texte[i:i + taille]) for i in range(0, len(texte), taille)) + filtre.vider()
        assert sortie == attendu, taille
