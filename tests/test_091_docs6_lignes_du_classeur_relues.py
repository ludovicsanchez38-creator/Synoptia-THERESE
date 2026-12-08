"""0.91, sixième vague (08/12), Camille, Synthetic, trois essais sur trois.

« Ajoute une colonne « Justificatif fourni » » : les six lignes d'exemple
revenaient réécrites (290,04 € TTC devenait 521,76) et la réponse disait
« reprises telles quelles ». Au second tour, le modèle ne recevait du premier
classeur que le reçu « Document XLSX créé : … » : l'appel d'outil n'est gardé
nulle part (base de Camille relue : `contexte.messages_transmis` = 3, la
demande, la prose de la carte, le reçu). Il ne pouvait pas reprendre des
lignes qu'il ne voyait plus.

Le contenu de l'appel confirmé est gardé avec le reçu et relu avec lui ; le
filtre de provenance continue de décider seul (un reçu retiré ne transmet que
sa trace fixe).
"""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_sync_session
from app.models.entities import Conversation, Message, Preference
from app.routers import chat
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.providers.base import StreamEvent
from app.services.tool_confirmations import register_pending
from app.services.workspace_tools import _CONSIGNE_AVEC_CARTE, record_generated_file
from sqlmodel import select

NOM = "Suivi notes de frais - novembre 2026_TEMOIN.xlsx"
FICHIER = {"file_id": "f-docs6", "file_name": NOM, "format": "xlsx", "file_size": 6638}
CONTENU = (
    "| Date | Collaborateur | Motif | Montant HT | TVA | TTC |\n"
    "|---|---|---|---|---|---|\n"
    "| 04/11/2026 | Camille Roux | Train Lyon TEMOIN_LIGNE | 241,70 | =D2*0.2 | =D2+E2 |\n"
    "| 06/11/2026 | Julien Mercier | Déjeuner client | 86,40 | =D3*0.2 | =D3+E3 |\n"
)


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


def _fil_envoye(envoi) -> str:
    for arg in envoi:
        if isinstance(arg, list) and arg and isinstance(arg[0], dict) and "role" in arg[0]:
            return "\n".join(m["content"] if isinstance(m["content"], str) else json.dumps(m["content"])
                             for m in arg)
    raise AssertionError("aucune liste de messages dans l'envoi")


def _fil_de_camille() -> str:
    enregistrer_accord("llm", "openai", True, "3", [])
    with get_sync_session() as session:
        session.merge(Preference(key="auto_extract_entities", value="false"))
        conv = Conversation(title="Notes de frais")
        session.add(conv)
        session.commit()
        for role, contenu, extra in (
            ("user", "Prépare-moi un tableau Excel de suivi des notes de frais de novembre.",
             {"provenance_documents": "sans_document"}),
            ("assistant", "Le fichier Excel est prêt, en attente de ta validation.",
             {"provenance_documents": "sans_document", "cartes_outils": ["generate_document"]}),
        ):
            session.add(Message(conversation_id=conv.id, role=role, content=contenu, extra_data=json.dumps(extra)))
            session.commit()
        return conv.id


def _recu(cid: str) -> Message:
    with get_sync_session() as session:
        return session.exec(select(Message).where(Message.conversation_id == cid)
                            .where(Message.model == chat.MODELE_RECU_CONFIRME)).one()


async def _confirmer_puis_demander(client, monkeypatch, origine: str) -> tuple[str, str]:
    monkeypatch.setattr(chat, "execute_workspace_tool", _outil_qui_cree())
    envois: list = []
    monkeypatch.setattr(chat, "get_llm_service", lambda: _service(envois))
    cid = _fil_de_camille()
    confirmation = register_pending("generate_document", {
        "format": "xlsx", "title": "Suivi notes de frais", "content": CONTENU,
        "_provenance_documents": origine}, cid)
    rep = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": confirmation, "approved": True, "conversation_id": cid})
    assert rep.status_code == 200
    rep = await client.post("/api/chat/send", json={
        "message": "Ajoute une colonne « Justificatif fourni » (oui/non) au tableau.",
        "conversation_id": cid, "include_memory": False, "stream": False, "disable_tools": True,
    })
    assert rep.status_code == 200
    return cid, _fil_envoye(envois[-1])


async def test_le_second_tour_relit_les_lignes_du_classeur_cree(client, monkeypatch):
    cid, fil = await _confirmer_puis_demander(client, monkeypatch, "sans_document")
    # Les lignes du premier classeur partent au modèle, avec ses formules.
    assert "Camille Roux | Train Lyon TEMOIN_LIGNE | 241,70 | =D2*0.2" in fil
    assert "Julien Mercier | Déjeuner client | 86,40" in fil
    # Le reçu de l'écran ne change pas ; le contenu est relu après sa trace.
    recu = _recu(cid)
    assert recu.content == f"Document XLSX créé : {NOM}."
    relu = chat._contenu_rejoue(recu)
    assert relu.startswith("[Trace du logiciel") and relu.index(NOM) < relu.index("TEMOIN_LIGNE")


@pytest.mark.parametrize("origine", ["documents", "inconnue"])
async def test_garde_un_recu_retire_par_le_filtre_ne_transmet_aucune_ligne(client, monkeypatch, origine):
    _cid, fil = await _confirmer_puis_demander(client, monkeypatch, origine)
    assert "TEMOIN" not in fil
    assert chat.TRACES_DE_RETRAIT["fichier"] in fil


async def test_garde_un_refus_ne_garde_aucun_contenu(client, monkeypatch):
    monkeypatch.setattr(chat, "execute_workspace_tool", AsyncMock(
        return_value="Le classeur n'a pas été créé, il serait faux : TEMOIN."))
    cid = _fil_de_camille()
    confirmation = register_pending("generate_document", {
        "format": "xlsx", "content": CONTENU, "_provenance_documents": "sans_document"}, cid)
    rep = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": confirmation, "approved": True, "conversation_id": cid})
    assert rep.status_code == 200
    recu = _recu(cid)
    assert "TEMOIN_LIGNE" not in (recu.extra_data or "") and "TEMOIN_LIGNE" not in chat._contenu_rejoue(recu)


def test_un_contenu_trop_long_est_coupe_et_le_dit() -> None:
    from app.services.recu_du_document import PLAFOND_CARACTERES, contenu_relu, extra_du_recu

    extra = extra_du_recu([FICHIER], {"content": "x" * (PLAFOND_CARACTERES + 10)})
    relu = contenu_relu(extra)
    assert relu.count("x") == PLAFOND_CARACTERES and "Contenu coupé" in relu
    assert contenu_relu(json.dumps({"skill_files": [FICHIER]})) == ""
