"""0.92, défauts du 14/12, point 5 : un paragraphe doublé en fin de flux.

Le modèle écrit un paragraphe, appelle un outil, puis rouvre sa suite par le
même paragraphe, à l'identique. Le filet de la 0.91 ne couvrait que la
reprise après recherche ; dans le flux du chat, la personne lisait le
paragraphe deux fois, et le message enregistré aussi. Données inventées.
"""
import httpx
from app.services.consentements import enregistrer_accord
from app.services.notes_du_logiciel import FiltreRediteDeJonction

from tests.test_091_ecran3 import CONTACT, PHRASE, _transport
from tests.test_091_ecran5 import _texte_puis_outil
from tests.test_091_ecran6 import _sse_en_morceaux
from tests.test_t4_7_rfc import evenements, preparer

AVANT = "Ta demande est bien notée : je prépare la fiche de Claire Rossi."
APRES = "Confirme la carte pour l’enregistrer."


async def test_le_paragraphe_redit_au_retour_de_l_outil_ne_s_affiche_qu_une_fois(client, monkeypatch):
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    redite = AVANT.replace(" : ", "  :  ").replace("’", "'")  # même paragraphe, typographie près
    reponses = [_texte_puis_outil(AVANT, "create_contact", CONTACT), _sse_en_morceaux(f"{redite}\n\n{APRES}", 4)]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": PHRASE, "include_memory": False, "stream": True}))
    assert [e for e in ev if e.get("type") == "confirmation_required"], ev
    texte = "".join(e.get("content") or "" for e in ev if e.get("type") == "text")
    assert texte.count("je prépare la fiche de Claire Rossi") == 1, texte
    assert APRES in texte
    fil = next(e["conversation_id"] for e in ev if e.get("conversation_id"))
    messages = (await client.get(f"/api/chat/conversations/{fil}/messages")).json()
    garde = next(m["content"] for m in messages if m["role"] == "assistant")
    assert garde.count("je prépare la fiche de Claire Rossi") == 1 and APRES in garde, garde


def _passer(filtre: FiltreRediteDeJonction, texte: str, taille: int) -> str:
    return "".join(filtre.pousser(texte[i:i + taille]) for i in range(0, len(texte), taille)) + filtre.vider()


def test_seule_la_redite_immediate_est_retiree_quel_que_soit_le_decoupage():
    cas = (
        (f"Bonjour.\n\n{AVANT}", f"{AVANT}\n\n{APRES}", APRES),           # redite puis suite
        (AVANT, AVANT, ""),                                                # redite seule
        (AVANT, f"{AVANT} Et le reste.\n\n{APRES}", f"{AVANT} Et le reste.\n\n{APRES}"),  # paragraphe plus long
        (AVANT, f"{APRES}\n\n{AVANT}", f"{APRES}\n\n{AVANT}"),             # rappel plus loin
        ("", f"{AVANT}\n\n{APRES}", f"{AVANT}\n\n{APRES}"),                # rien d'affiché avant
        (AVANT, "Ta demande", "Ta demande"),                               # début commun, fin du flux
    )
    for avant, suite, attendu in cas:
        for taille in (1, 2, 3, 7, 50, 500):
            assert _passer(FiltreRediteDeJonction(avant), suite, taille) == attendu, (avant, suite, taille)
