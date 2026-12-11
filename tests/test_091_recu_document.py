"""0.91 lot reçu (Karim, Camille, Bruno) : l'avis « Je n'ai pas relu une partie
de cette conversation… » après la création confirmée d'un fichier.

Le moteur n'écrivait aucun reçu pour `generate_document` et ne rendait pas de
`message_id` : l'interface gardait son texte « Document XLSX créé : … » en
local, la sauvegarde l'importait par `/cache-migration` sans provenance, et le
filtre le retirait au tour suivant (« inconnue »), d'où l'avis, sans aucun
document dans la conversation.

Maintenant le moteur écrit le reçu (ou le refus du contrôle) dans le fil, avec
la provenance de la carte et le fichier à ouvrir, et rend son identifiant :
l'interface affiche ce message-là et la sauvegarde ne l'importe plus.
"""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_sync_session
from app.models.entities import Contact, Conversation, Message, Preference
from app.routers import chat
from app.services import provenance_documents
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.provenance_documents import AVIS_HISTORIQUE
from app.services.providers.base import StreamEvent
from app.services.tool_confirmations import register_pending
from app.services.workspace_tools import (
    _CONSIGNE_AVEC_CARTE,
    _CONSIGNE_FORMULES_FAUSSES,
    record_generated_file,
)
from sqlmodel import select

NOM = "Suivi factures TEMOIN_RECU.xlsx"
FICHIER = {"file_id": "f-recu", "file_name": NOM, "format": "xlsx", "file_size": 1234}
RECU_ECRAN = f"Document XLSX créé : {NOM}."
PROSE_CARTE = "Le classeur est prêt : valide la carte ci-dessus pour le créer."
REFUS_BRUT = ("Le classeur n'a pas été créé, il serait faux : Données!D15 =SUM(D13:D15) donne une référence "
              f"circulaire TEMOIN_RECU.{_CONSIGNE_FORMULES_FAUSSES}")


def _outil_qui_cree(*args, **kwargs):
    async def execute(*a, **k):
        record_generated_file(dict(FICHIER))
        return f"Document XLSX genere : {NOM}.{_CONSIGNE_AVEC_CARTE}"
    return execute


def _service(envois):
    async def transport(*args, **kwargs):
        envois.append(args)
        yield StreamEvent(type="text", content="Réponse suivante.")

    service = LLMService(LLMConfig(LLMProvider.OPENAI, "modele-fictif", api_key="factice"))
    service._provider = SimpleNamespace(stream=transport)
    service._ensure_provider = AsyncMock()
    return service


def _fil_envoye(envoi) -> list[tuple[str, str]]:
    for arg in envoi:
        if isinstance(arg, list) and arg and isinstance(arg[0], dict) and "role" in arg[0]:
            return [(m["role"], m["content"] if isinstance(m["content"], str) else json.dumps(m["content"]))
                    for m in arg]
    raise AssertionError("aucune liste de messages dans l'envoi")


def _fil_de_karim() -> str:
    """Une demande sans document, puis la réponse qui porte la carte."""
    enregistrer_accord("llm", "openai", True, "3", [])
    with get_sync_session() as session:
        session.merge(Preference(key="auto_extract_entities", value="false"))
        conv = Conversation(title="Fil fictif")
        session.add(conv)
        session.commit()
        for role, contenu, extra in (
            ("user", "Prépare-moi un tableau Excel de suivi de trois factures.",
             {"provenance_documents": "sans_document"}),
            ("assistant", PROSE_CARTE, {"provenance_documents": "sans_document", "cartes_outils": ["generate_document"]}),
        ):
            session.add(Message(conversation_id=conv.id, role=role, content=contenu, extra_data=json.dumps(extra)))
            session.commit()
        return conv.id


def _messages(cid: str) -> list[Message]:
    with get_sync_session() as session:
        return list(session.exec(select(Message).where(Message.conversation_id == cid)
                                 .order_by(Message.created_at, Message.id)).all())


async def _confirmer(client, cid: str, origine: str) -> dict:
    confirmation = register_pending("generate_document", {
        "format": "xlsx", "content": "| a |", "_provenance_documents": origine}, cid)
    rep = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": confirmation, "approved": True, "conversation_id": cid})
    assert rep.status_code == 200
    return rep.json()


async def _sauvegarde_de_l_interface(client, cid: str, corps: dict) -> None:
    """Ce que fait `createChatStorage` après `addMessage({id: message_id, …})`."""
    local = {"id": corps.get("message_id") or "local-sans-id", "role": "assistant", "content": corps["result"]}
    if corps.get("skill_files"):
        local |= {"skillFiles": corps["skill_files"], "skillFile": corps["skill_files"][0]}
    rep = await client.post("/api/chat/cache-migration",
                            json={"conversations": [{"id": cid, "title": "Fil fictif", "messages": [local]}]})
    assert rep.status_code == 200


async def test_le_document_confirme_laisse_son_recu_dans_le_fil(client, monkeypatch):
    monkeypatch.setattr(chat, "execute_workspace_tool", _outil_qui_cree())
    cid = _fil_de_karim()
    corps = await _confirmer(client, cid, "sans_document")
    recu = _messages(cid)[-1]
    # Un seul reçu, celui de l'écran, mot pour mot, avec son fichier à ouvrir.
    assert corps["result"] == RECU_ECRAN
    assert corps["message_id"] == recu.id
    assert recu.content == RECU_ECRAN and recu.model == chat.MODELE_RECU_CONFIRME
    assert json.loads(recu.extra_data)["skill_files"] == corps["skill_files"] == [FICHIER]
    assert provenance_documents.provenance(recu) == "sans_document"
    # La sauvegarde de l'interface retrouve le message : aucune copie importée.
    await _sauvegarde_de_l_interface(client, cid, corps)
    assert len(_messages(cid)) == 3


@pytest.mark.parametrize("stream", [False, True])
async def test_carte_sans_document_le_tour_suivant_relit_le_recu_sans_avis(client, monkeypatch, stream):
    monkeypatch.setattr(chat, "execute_workspace_tool", _outil_qui_cree())
    envois: list = []
    monkeypatch.setattr(chat, "get_llm_service", lambda: _service(envois))
    cid = _fil_de_karim()
    corps = await _confirmer(client, cid, "sans_document")
    await _sauvegarde_de_l_interface(client, cid, corps)
    rep = await client.post("/api/chat/send", json={
        "message": "Ajoute une colonne échéance à 30 jours.", "conversation_id": cid,
        "include_memory": False, "stream": stream, "disable_tools": True,
    })
    assert rep.status_code == 200
    # Plus d'avis : rien n'a été retiré du fil.
    assert AVIS_HISTORIQUE not in rep.text and json.dumps(AVIS_HISTORIQUE)[1:-1] not in rep.text
    fil = [(r, c) for r, c in _fil_envoye(envois[-1]) if r != "system"]
    # Le modèle sait que le fichier existe, sous la forme d'une trace du logiciel.
    assert fil[2] == ("assistant", chat._contenu_rejoue(_messages(cid)[2]))
    assert NOM in fil[2][1] and "action a été exécutée" in fil[2][1]
    assert not any(c in chat.TRACES_DE_RETRAIT.values() for _, c in fil)


@pytest.mark.parametrize("origine", ["documents", "inconnue"])
async def test_carte_avec_document_sans_accord_le_recu_reste_retire(client, monkeypatch, origine):
    monkeypatch.setattr(chat, "execute_workspace_tool", _outil_qui_cree())
    envois: list = []
    monkeypatch.setattr(chat, "get_llm_service", lambda: _service(envois))
    cid = _fil_de_karim()
    corps = await _confirmer(client, cid, origine)
    # Le reçu garde la provenance de la carte : le filtre continue de décider.
    assert provenance_documents.provenance(_messages(cid)[-1]) == origine
    await _sauvegarde_de_l_interface(client, cid, corps)
    assert len(_messages(cid)) == 3
    rep = await client.post("/api/chat/send", json={
        "message": "Ajoute une colonne échéance à 30 jours.", "conversation_id": cid,
        "include_memory": False, "stream": False, "disable_tools": True,
    })
    assert rep.status_code == 200
    contenus = "\n".join(c for _, c in _fil_envoye(envois[-1]))
    assert "TEMOIN_RECU" not in contenus
    assert chat.TRACES_DE_RETRAIT["fichier"] in contenus
    assert AVIS_HISTORIQUE in rep.text or json.dumps(AVIS_HISTORIQUE)[1:-1] in rep.text


async def test_le_refus_du_controle_laisse_son_recu_et_se_relit_comme_un_refus(client, monkeypatch):
    monkeypatch.setattr(chat, "execute_workspace_tool", AsyncMock(return_value=REFUS_BRUT))
    cid = _fil_de_karim()
    corps = await _confirmer(client, cid, "sans_document")
    recu = _messages(cid)[-1]
    assert corps["message_id"] == recu.id and recu.content == corps["result"]
    assert "Aucun fichier n'a été créé" in recu.content and "skill_files" not in (recu.extra_data or "")
    relu = chat._contenu_rejoue(recu)
    assert relu.startswith("[Trace du logiciel") and "refusé" in relu and "exécutée" not in relu
    await _sauvegarde_de_l_interface(client, cid, corps)
    assert len(_messages(cid)) == 3


async def test_le_rappel_refuse_pour_un_contact_introuvable_est_relu(client, monkeypatch):
    envois: list = []
    monkeypatch.setattr(chat, "get_llm_service", lambda: _service(envois))
    enregistrer_accord("llm", "openai", True, "3", [])
    with get_sync_session() as session:
        fil = Conversation(title="Chantier Martin")
        session.add(fil)
        session.add(Contact(first_name="M. et Mme", last_name="Martin"))
        session.merge(Preference(key="auto_extract_entities", value="false"))
        session.commit()
        cid = fil.id
    confirmation = register_pending("create_task", {
        "title": "Rappeler M. et Mme Martin", "due_date": "2026-12-14T10:00:00",
        "contact_id": "martin-identifiant-inventé", "_provenance_documents": "sans_document",
    }, cid)
    rep = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": confirmation, "approved": True, "conversation_id": cid,
    })
    assert rep.status_code == 200
    assert (await client.get("/api/tasks/")).json() == []
    corps = rep.json()
    await _sauvegarde_de_l_interface(client, cid, corps)
    [recu] = _messages(cid)
    assert corps.get("message_id") == recu.id
    assert provenance_documents.provenance(recu) == "sans_document"

    rep = await client.post("/api/chat/send", json={
        "message": "Où en est le dossier Martin ?", "conversation_id": cid,
        "include_memory": False, "stream": False, "disable_tools": True,
    })
    assert rep.status_code == 200
    contenus = "\n".join(c for _, c in _fil_envoye(envois[-1]))
    assert "le logiciel a refusé l'action. La tâche n'a pas été créée. Contact non trouvé." in contenus
    assert AVIS_HISTORIQUE not in rep.text
