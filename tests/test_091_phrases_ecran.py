"""0.91, lot phrases : ce que la personne lit à l'écran est écrit pour elle.

Constats des personas (Hélène, Nadia, Karim, 07/12/2026) : des phrases
écrites pour le modèle ou pour un développeur s'affichaient dans le chat.
Chaque garde reste entière ; seule la phrase lue change, ou disparaît
quand elle n'apprend rien à la personne.
"""
import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.models.entities import Contact, Conversation, FileMetadata, Message
from app.routers import chat
from app.services import memory_tools, provenance_documents
from app.services.context import ContextWindow
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall
from app.services.tool_confirmations import register_pending
from sqlmodel import select

AVIS_FICHIERS_MODELE = (
    "Le contenu des fichiers n'a pas été consulté : l'accord « documents » est absent "
    "ou n'a pas pu être vérifié pour ce service. Pour autoriser cet envoi, joins le "
    "fichier au chat et choisis « Autoriser et envoyer »."
)


def _texte(evenements):
    return " ".join(e.get("content", "") for e in evenements if e["type"] == "text")


class ModeleQuiCherchePuisRepond:
    """Premier retour : il relance search_files ; second : il répond."""
    config = None

    def __init__(self):
        self.continuations = 0

    async def continue_with_tool_results(self, *args, **kwargs):
        self.continuations += 1
        if self.continuations == 1:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="recherche-2", name="search_files", arguments={"query": "Martin"}))
            yield StreamEvent(type="done", stop_reason="tool_use")
            return
        yield StreamEvent(type="text", content="Je ne trouve pas de dossier Martin.")
        yield StreamEvent(type="done", stop_reason="end_turn")


@pytest.mark.asyncio
async def test_avis_fichiers_dit_une_seule_fois_et_en_mots_simples(monkeypatch):
    # Hélène, « où en est le dossier Martin ? » : l'avis s'affichait deux fois.
    resultat = json.dumps({
        "found": True, "total": 1, "affiches": 1,
        "documents": [{"id": "f1", "nom": "Martin.txt", "trouve_dans": "nom"}],
        "contenu_non_consulte": AVIS_FICHIERS_MODELE,
    }, ensure_ascii=False)
    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    monkeypatch.setattr(chat, "execute_memory_tool", AsyncMock(return_value=resultat))
    monkeypatch.setattr(chat, "execute_workspace_tool", AsyncMock(return_value=resultat))
    modele = ModeleQuiCherchePuisRepond()
    evenements = [json.loads(b.removeprefix("data: ")) async for b in chat._execute_tools_and_continue(
        modele, None, ContextWindow(messages=[]), "",
        [ToolCall(id="recherche-1", name="search_files", arguments={"query": "Martin"})],
        [{"type": "function", "function": {"name": "search_files"}}], "c-test", 4, session=object(),
    )]
    texte = _texte(evenements)

    assert modele.continuations == 2
    assert texte.count(chat._ECRAN_CONTENU_NON_CONSULTE) == 1
    assert "accord « documents »" not in texte and "Autoriser et envoyer" not in texte
    assert "Je ne trouve pas de dossier Martin." in texte


@pytest.mark.asyncio
async def test_sans_aucun_fichier_indexe_pas_d_avis_de_contenu(monkeypatch, db_session):
    # Rien à lire : l'avis n'apprend rien. Aucun contenu n'est lu pour autant.
    index = MagicMock(async_fichiers_contenant=AsyncMock())
    monkeypatch.setattr(memory_tools, "get_qdrant_service", lambda: index)
    monkeypatch.setattr("app.services.consentements.accord_valide", lambda *args: False)
    fichiers, total, rapproches, avis = await memory_tools._rapprocher_par_mots(
        db_session, "dossier Martin", "global", None, None, project_only=False,
        llm_config=LLMConfig(LLMProvider.MISTRAL, "service-fictif"), document_grants=None,
    )
    assert (fichiers, total, avis) == ([], 0, None)
    index.async_fichiers_contenant.assert_not_awaited()

    db_session.add(FileMetadata(path="/general/devis.txt", name="devis.txt", extension=".txt",
                                size=10, chunk_count=1, scope="global"))
    await db_session.commit()
    *_, avis = await memory_tools._rapprocher_par_mots(
        db_session, "dossier Martin", "global", None, None, project_only=False,
        llm_config=LLMConfig(LLMProvider.MISTRAL, "service-fictif"), document_grants=None,
    )
    assert avis and "Autoriser et envoyer" in avis  # la consigne du modèle reste
    index.async_fichiers_contenant.assert_not_awaited()


def test_avis_historique_en_mots_simples_et_filtre_intact():
    avis = provenance_documents.AVIS_HISTORIQUE
    for jargon in ("contexte transmis", "provenance", "accord documents", "historique"):
        assert jargon not in avis
    assert "documents" in avis and "conversation" in avis

    from app.services.providers.base import Message as LLMMessage
    messages = [LLMMessage(role="user", content="a", contient_documents=False),
                LLMMessage(role="assistant", content="b", contient_documents=None)]
    gardes, dit = provenance_documents.filtrer_historique(messages, LLMConfig(LLMProvider.MISTRAL, "x"))
    assert [m.content for m in gardes] == ["a"] and dit == avis


@pytest.mark.asyncio
@pytest.mark.parametrize(("outil", "retour", "attendu"), [
    ("create_task", {"success": True, "task_id": "t1", "message": "Tâche créée : Relancer Mme Rossi."},
     "Tâche créée : Relancer Mme Rossi."),
    ("create_invoice", {"success": True, "invoice_id": "i1", "message": "Brouillon de devis créé dans Devis et factures."},
     "Brouillon de devis créé dans Devis et factures."),
])
async def test_creation_confirmee_laisse_son_recu_dans_le_fil(client, db_session, monkeypatch, outil, retour, attendu):
    # Nadia : la tâche confirmée était reproposée au tour suivant, faute de trace dans le fil.
    monkeypatch.setattr(chat, "execute_workspace_tool", AsyncMock(return_value=json.dumps(retour, ensure_ascii=False)))
    conv = Conversation(title="Fil fictif")
    db_session.add(conv)
    await db_session.commit()
    cid = register_pending(outil, {"_provenance_documents": "sans_document", "title": "Relancer Mme Rossi",
                                   "document_type": "devis", "contact_id": "c-fictif",
                                   "lines": [{"description": "x", "quantity": 1, "unit_price_ht": 1}]}, conv.id)
    rep = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": conv.id})
    assert rep.status_code == 200
    messages = (await db_session.execute(select(Message).where(Message.conversation_id == conv.id))).scalars().all()
    assert [m.content for m in messages] == [attendu]
    assert rep.json()["message_id"] == messages[0].id
    assert messages[0].model == chat.MODELE_RECU_CONFIRME
    # Le reçu repart vers le modèle (sans document) : rien de déjà fait n'est reproposé.
    assert provenance_documents.provenance(messages[0]) == "sans_document"


def test_recu_sans_nom_quand_la_carte_n_etait_pas_sans_document():
    # Un nom tiré d'un document ne rejoint pas le fil : seule la phrase fixe y va.
    retour = json.dumps({"success": True, "message": "Tâche créée : Extrait du contrat."})
    assert chat._recu_de_creation("create_task", retour, {"_provenance_documents": "inconnue"},
                                  "Tâche créée : Extrait du contrat.") == "Tâche créée."
    assert chat._recu_de_creation("send_email", retour, {}, "x") is None


@pytest.mark.asyncio
async def test_creation_echouee_ou_deja_existante_ne_laisse_pas_de_recu(client, db_session, monkeypatch):
    conv = Conversation(title="Fil fictif")
    db_session.add(conv)
    await db_session.commit()
    for retour in ({"success": False, "error": "Échec factice"}, {"success": True, "already_existed": True}):
        monkeypatch.setattr(chat, "execute_workspace_tool", AsyncMock(return_value=json.dumps(retour)))
        cid = register_pending("create_task", {"_provenance_documents": "sans_document", "title": "t"}, conv.id)
        await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": cid, "approved": True, "conversation_id": conv.id})
    messages = (await db_session.execute(select(Message).where(Message.conversation_id == conv.id))).scalars().all()
    assert messages == []


@pytest.mark.asyncio
async def test_carte_du_devis_porte_le_nom_du_client(monkeypatch, db_session):
    # Hélène : « Client : c75536a8-… » sur la carte du devis.
    martin = Contact(first_name="M. et Mme", last_name="Martin")
    db_session.add(martin)
    await db_session.commit()
    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    appel = ToolCall(id="devis", name="create_invoice", arguments={
        "contact_id": martin.id, "document_type": "devis", "tva_applicable": True,
        "lines": [{"description": "Fenêtre", "quantity": 4, "unit_price_ht": 1450, "tva_rate": 10}],
    })
    evenements = [json.loads(b.removeprefix("data: ")) async for b in chat._execute_tools_and_continue(
        MagicMock(), None, ContextWindow(messages=[], contient_documents=False), "", [appel],
        [{"type": "function", "function": {"name": "create_invoice"}}], "c-test", 3, session=db_session,
    )]
    carte = next(e for e in evenements if e["type"] == "confirmation_required")
    assert carte["confirmation"]["arguments"]["_contact_ecran"] == "M. et Mme Martin"


def test_le_recu_se_relit_comme_une_trace_du_logiciel():
    # Banc Mistral : un reçu relu comme une réponse s'imitait (« Contact créé » sans outil).
    recu = Message(conversation_id="c", role="assistant", content="Tâche créée.", model=chat.MODELE_RECU_CONFIRME)
    relu = chat._contenu_rejoue(recu)
    assert relu.startswith("[Trace du logiciel") and "Tâche créée." in relu
    ordinaire = Message(conversation_id="c", role="assistant", content="Bonjour.", model="mistral")
    assert chat._contenu_rejoue(ordinaire) == "Bonjour."
