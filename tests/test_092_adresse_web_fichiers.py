"""0.92, défauts du 14/12, point 3 : un outil de fichiers locaux choisi pour une adresse web.

Le modèle a appelé l'outil de lecture du connecteur Filesystem pour un CSV en
ligne ; la carte validée a échoué et l'écran a dit « Vérifie son accès ».
Maintenant l'appel est écarté avant toute carte et le modèle apprend que cet
outil ne lit pas une adresse web ; une carte de ce genre déjà posée est
écartée à l'accord avec une phrase qui n'accuse pas le poste.
Données inventées.
"""
import json

import httpx
from app.models.database import get_sync_session
from app.models.entities import Conversation
from app.routers import chat
from app.services.adresse_web_fichiers import (
    PHRASE_APRES_ACCORD,
    adresse_web_donnee_a_un_outil_de_fichiers,
)
from app.services.consentements import enregistrer_accord
from app.services.tool_confirmations import register_pending

from tests.test_091_ecran3 import _transport
from tests.test_091_ecran5 import _texte_puis_outil
from tests.test_t4_5_chemins_differes import texte_sse
from tests.test_t4_7_rfc import evenements, preparer

OUTIL = "fictif__read_text_file"
ADRESSE = "https://donnees.exemple.invalid/cours-fictive-sa.csv"


class _Connecteur:
    servers: dict = {}

    def __init__(self) -> None:
        self.appels: list = []

    def get_tools_for_llm(self):
        return [{"type": "function", "function": {
            "name": OUTIL, "description": "Read a text file from the local filesystem.",
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        }}]

    async def execute_tool_call(self, nom, arguments):
        self.appels.append((nom, arguments))
        raise AssertionError("le connecteur ne doit pas être appelé pour une adresse web")


async def test_l_appel_est_ecarte_sans_carte_et_le_modele_sait_pourquoi(client, monkeypatch):
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    connecteur = _Connecteur()
    reponses = [_texte_puis_outil("Je récupère le fichier.", OUTIL, {"path": ADRESSE}),
                texte_sse("Je ne peux pas ouvrir cette adresse avec les outils de ce poste.")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteur)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": "Télécharge les cours de Fictive SA depuis cette adresse.",
            "include_memory": False, "stream": True}))
    assert not [e for e in ev if e.get("type") == "confirmation_required"], ev
    assert connecteur.appels == []
    assert len(envois) == 2, ev
    resultat = next(m for m in json.loads(envois[1])["messages"] if m["role"] == "tool")["content"]
    assert "ne peut pas ouvrir une adresse web" in resultat and ADRESSE in resultat
    assert "N'appelle plus un outil de fichiers pour une adresse web" in resultat


async def test_une_carte_deja_posee_est_ecartee_a_l_accord_sans_accuser_l_acces(client, monkeypatch):
    connecteur = _Connecteur()
    monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteur)
    with get_sync_session() as session:
        fil = Conversation(title="Fil fictif")
        session.add(fil)
        session.commit()
        cid = fil.id
    confirmation = register_pending(OUTIL, {"path": ADRESSE}, cid)
    rep = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": confirmation, "approved": True, "conversation_id": cid})
    assert rep.status_code == 200
    corps = rep.json()
    assert corps["status"] == "refused" and corps["result"] == PHRASE_APRES_ACCORD
    assert "Vérifie son accès" not in corps["result"] and "adresse web" in corps["result"]
    assert connecteur.appels == []
    messages = (await client.get(f"/api/chat/conversations/{cid}/messages")).json()
    assert [m["content"] for m in messages if m["role"] == "assistant"] == [PHRASE_APRES_ACCORD]


def test_la_detection_porte_sur_la_forme_du_chemin():
    for nom, arguments in ((OUTIL, {"path": ADRESSE}), ("read_file", {"path": "  http://exemple.invalid/a.csv"}),
                           ("srv__read_multiple_files", {"paths": ["/tmp/a.txt", "www.exemple.invalid/b.csv"]}),
                           ("srv__list_directory", {"path": "ftp://exemple.invalid/"})):
        assert adresse_web_donnee_a_un_outil_de_fichiers(nom, arguments), (nom, arguments)
    for nom, arguments in ((OUTIL, {"path": "/home/moi/Documents/cours.csv"}),
                           (OUTIL, {"path": "C:\\Users\\moi\\cours.csv"}),
                           (OUTIL, {"path": "file:///home/moi/cours.csv"}),
                           ("web_search", {"query": ADRESSE}),
                           ("browser_navigate", {"url": ADRESSE})):
        assert adresse_web_donnee_a_un_outil_de_fichiers(nom, arguments) is None, (nom, arguments)
