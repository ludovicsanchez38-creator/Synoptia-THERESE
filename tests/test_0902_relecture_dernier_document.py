"""0.90.2, décision de Ludo du 08/12 (13h22) : ne relire que le dernier document créé.

Depuis le lot docs6, le contenu de chaque document créé dans la conversation
est relu par le modèle à chaque message suivant (jusqu'à 30 000 caractères par
document). Avec plusieurs documents, le coût des conversations longues monte.
Seul le contenu du document créé le plus récemment est désormais relu ; les
plus anciens gardent leur reçu (nom, type, existence du fichier) et une
mention courte qui dit au modèle que leur contenu n'est pas relu, pour qu'il
ne l'invente pas et ne nie pas non plus le fichier.
"""
import json

from app.models.database import get_sync_session
from app.models.entities import Message
from app.routers import chat
from app.services.recu_du_document import MENTION_CONTENU_NON_RELU, contenu_relu, extra_du_recu
from app.services.tool_confirmations import register_pending
from app.services.workspace_tools import _CONSIGNE_AVEC_CARTE, record_generated_file
from sqlmodel import select

from tests.test_091_docs6_lignes_du_classeur_relues import _fil_de_camille, _fil_envoye, _service

PREMIER = "Suivi notes de frais - novembre_PREMIER.xlsx"
SECOND = "Suivi notes de frais - décembre_SECOND.xlsx"
CONTENU_PREMIER = (
    "| Date | Collaborateur | Motif | Montant HT |\n|---|---|---|---|\n"
    "| 04/11/2026 | Camille Roux | Train Lyon TEMOIN_PREMIER | 241,70 |\n"
)
CONTENU_SECOND = (
    "| Date | Collaborateur | Motif | Montant HT |\n|---|---|---|---|\n"
    "| 03/12/2026 | Julien Mercier | Déjeuner client TEMOIN_SECOND | 86,40 |\n"
)


def _outil_qui_cree(noms: list[str]):
    """Chaque appel crée le fichier suivant de la liste."""
    async def execute(*a, **k):
        nom = noms.pop(0)
        record_generated_file({"file_id": f"f-{nom}", "file_name": nom, "format": "xlsx", "file_size": 6000})
        return f"Document XLSX genere : {nom}.{_CONSIGNE_AVEC_CARTE}"
    return execute


async def _confirmer(client, cid: str, titre: str, contenu: str) -> None:
    confirmation = register_pending("generate_document", {
        "format": "xlsx", "title": titre, "content": contenu,
        "_provenance_documents": "sans_document"}, cid)
    rep = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": confirmation, "approved": True, "conversation_id": cid})
    assert rep.status_code == 200


async def _demander(client, cid: str, envois: list, message: str) -> str:
    rep = await client.post("/api/chat/send", json={
        "message": message, "conversation_id": cid, "include_memory": False,
        "stream": False, "disable_tools": True,
    })
    assert rep.status_code == 200
    return _fil_envoye(envois[-1])


async def _deux_documents(client, monkeypatch) -> tuple[str, list]:
    monkeypatch.setattr(chat, "execute_workspace_tool", _outil_qui_cree([PREMIER, SECOND]))
    envois: list = []
    monkeypatch.setattr(chat, "get_llm_service", lambda: _service(envois))
    cid = _fil_de_camille()
    await _confirmer(client, cid, "Novembre", CONTENU_PREMIER)
    await _confirmer(client, cid, "Décembre", CONTENU_SECOND)
    return cid, envois


async def test_deux_documents_seul_le_second_est_relu(client, monkeypatch):
    cid, envois = await _deux_documents(client, monkeypatch)
    fil = await _demander(client, cid, envois, "Ajoute une colonne « Justificatif fourni ».")
    # Le dernier document est relu en entier, comme depuis docs6.
    assert "Julien Mercier | Déjeuner client TEMOIN_SECOND | 86,40" in fil
    # Le premier n'est plus relu, mais il existe toujours pour le modèle.
    assert "TEMOIN_PREMIER" not in fil
    assert f"Document XLSX créé : {PREMIER}." in fil
    assert fil.count(MENTION_CONTENU_NON_RELU.strip()) == 1
    # La mention suit le reçu du premier, pas celui du second.
    assert fil.index(PREMIER) < fil.index(MENTION_CONTENU_NON_RELU.strip()) < fil.index(SECOND)
    # Le contenu reste gardé en base : seule la relecture change.
    with get_sync_session() as session:
        recus = session.exec(select(Message).where(Message.conversation_id == cid)
                             .where(Message.model == chat.MODELE_RECU_CONFIRME)
                             .order_by(Message.created_at)).all()
    assert "TEMOIN_PREMIER" in (recus[0].extra_data or "")


async def test_un_seul_document_comportement_inchange(client, monkeypatch):
    monkeypatch.setattr(chat, "execute_workspace_tool", _outil_qui_cree([SECOND]))
    envois: list = []
    monkeypatch.setattr(chat, "get_llm_service", lambda: _service(envois))
    cid = _fil_de_camille()
    await _confirmer(client, cid, "Décembre", CONTENU_SECOND)
    fil = await _demander(client, cid, envois, "Ajoute une colonne « Justificatif fourni ».")
    assert "Julien Mercier | Déjeuner client TEMOIN_SECOND | 86,40" in fil
    assert MENTION_CONTENU_NON_RELU.strip() not in fil


async def test_rechargement_de_la_conversation_meme_resultat(client, monkeypatch):
    """Le fil se reconstruit depuis la base à chaque message : au tour suivant
    (conversation rouverte, réponse du modèle entre-temps), toujours le second seul."""
    cid, envois = await _deux_documents(client, monkeypatch)
    premier_fil = await _demander(client, cid, envois, "Ajoute une colonne « Justificatif fourni ».")
    rep = await client.get(f"/api/chat/conversations/{cid}/messages")
    assert rep.status_code == 200
    second_fil = await _demander(client, cid, envois, "Et trie les lignes par date.")
    for fil in (premier_fil, second_fil):
        assert "TEMOIN_SECOND" in fil and "TEMOIN_PREMIER" not in fil
        assert f"Document XLSX créé : {PREMIER}." in fil
        assert fil.count(MENTION_CONTENU_NON_RELU.strip()) == 1


def test_la_mention_dit_que_le_fichier_existe_et_comment_le_reprendre() -> None:
    extra = extra_du_recu([{"file_id": "f", "file_name": PREMIER}], {"content": CONTENU_PREMIER})
    relu = contenu_relu(extra, relire=False)
    assert relu == MENTION_CONTENU_NON_RELU and "TEMOIN_PREMIER" not in relu
    assert "existe" in relu and "joindre" in relu
    # Un reçu sans contenu gardé (avant docs6) ne reçoit aucune mention.
    assert contenu_relu(json.dumps({"skill_files": []}), relire=False) == ""
