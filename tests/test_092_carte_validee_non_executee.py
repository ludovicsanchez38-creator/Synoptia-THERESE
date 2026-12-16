"""0.92, défauts du 14/12, point 2 : « Outil non proposé pour ce tour » après un oui.

Cause lue dans `chat.py` : l'accord sur une carte de recherche lance la
recherche, puis une reprise avec les outils du tour SANS le web (choix de la
0.91 : pas de recherche en chaîne). Le modèle rappelait `web_search`, le
moteur le refusait sans dire pourquoi, et la personne lisait que
« l'extraction a été interrompue » alors que sa recherche avait eu lieu.

La règle ne change pas (aucune recherche en chaîne, aucune carte de plus) :
le modèle apprend que la recherche validée est faite et qu'aucune autre ne
part dans cette réponse. Quand l'outil rappelé a une carte qui attend encore
l'accord, la personne le lit aussi à la suite de la réponse. Données inventées.
"""
import pytest
from app.routers import chat
from app.services.llm import StreamEvent, ToolCall
from app.services.tool_confirmations import register_pending

from tests.test_091_reprise_apres_recherche import ModeleScenarise, _brancher, _fil

FIL = "fil-recherche-091"
MESSAGES = [{"role": "user", "content": "Les cours de clôture de Fictive SA sur trois mois, dans un Excel.",
             "contient_documents": False}]


@pytest.fixture(autouse=True)
def _file_de_cartes_isolee(monkeypatch):
    from app.services import tool_confirmations

    monkeypatch.setattr(tool_confirmations, "_pending", {})


@pytest.mark.asyncio
async def test_apres_le_oui_la_recherche_faite_est_dite_et_la_seconde_n_est_pas_maquillee(client, monkeypatch):
    await _fil(client)
    relance = ToolCall(id="web000002", name="web_search", arguments={"query": "Fictive SA historique complet"})
    modele = ModeleScenarise([
        [StreamEvent(type="text", content="J'ai deux cours. Je complète la série."),
         StreamEvent(type="tool_call", tool_call=relance), StreamEvent(type="done", stop_reason="tool_calls")],
        [StreamEvent(type="text", content="L'extraction complète a été interrompue."),
         StreamEvent(type="done", stop_reason="end_turn")],
    ])
    recherche = _brancher(monkeypatch, modele)
    cid = register_pending("web_search", {
        "query": "Fictive SA cours de clôture", "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES, "_outils_du_tour": ["web_search", "generate_document"],
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    # La carte validée s'est exécutée, une fois ; la seconde recherche n'est pas partie.
    assert recherche.await_count == 1
    # Le modèle reçoit la vraie cause, pas un « pas disponible » qui l'invite à conclure à une panne.
    resultat = modele.appels[1]["tool_results"][0]
    assert resultat.is_error and resultat.result == chat.RESULTAT_RECHERCHE_DEJA_FAITE.format(nom="web_search")
    assert "N'écris pas que la recherche a été interrompue" in resultat.result


@pytest.mark.asyncio
async def test_un_outil_dont_la_carte_attend_encore_son_accord_le_dit_a_la_personne(client, monkeypatch):
    await _fil(client)
    # Une carte de document du même fil attend encore l'accord pendant la reprise.
    register_pending("generate_document", {"format": "xlsx", "content": "| a |"}, FIL)
    document = ToolCall(id="doc000002", name="generate_document", arguments={"format": "xlsx", "content": "| b |"})
    modele = ModeleScenarise([
        [StreamEvent(type="tool_call", tool_call=document), StreamEvent(type="done", stop_reason="tool_calls")],
        [StreamEvent(type="text", content="Le classeur attend ta validation."),
         StreamEvent(type="done", stop_reason="end_turn")],
    ])
    _brancher(monkeypatch, modele)
    monkeypatch.setattr(chat, "_outils_de_reprise", _outils_document)
    cid = register_pending("web_search", {
        "query": "Fictive SA cours de clôture", "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES, "_outils_du_tour": ["web_search", "generate_document"],
    }, FIL)
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })
    assert reponse.status_code == 200, reponse.text
    resultat = modele.appels[1]["tool_results"][0]
    assert resultat.result == chat.RESULTAT_CARTE_EN_ATTENTE.format(nom="generate_document")
    annonce = chat._ANNONCES_OUTIL_NON_PROPOSE[chat.MOTIF_CARTE_EN_ATTENTE]
    assert reponse.json()["result"].count(annonce) == 1, reponse.json()["result"]
    assert not reponse.json().get("confirmations")


async def _outils_document(*_args, **_kwargs):
    # Un outil offert à la reprise, autre que celui de la carte en attente.
    return [{"type": "function", "function": {"name": "create_task", "parameters": {"type": "object"}}}]


def test_les_motifs_connus_et_la_garde_generique():
    register_pending("generate_document", {"format": "xlsx", "content": "| a |"}, "fil-attente")
    motif, resultat = chat._motif_outil_non_propose("generate_document", "fil-attente",
                                                    apres_recherche_confirmee=True)
    assert motif == chat.MOTIF_CARTE_EN_ATTENTE and "attend déjà la validation" in resultat
    # Sans cause connue, la garde générique de la 0.91 ne bouge pas.
    motif, resultat = chat._motif_outil_non_propose("outil_fantome", "fil-attente", apres_recherche_confirmee=False)
    assert motif == chat.MOTIF_NON_PROPOSE
    assert resultat == chat.RESULTAT_OUTIL_NON_PROPOSE.format(nom="outil_fantome")
