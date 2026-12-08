"""0.90.2 (lot retrouve, Nadia) : « retrouve-le » juste après un document créé.

Paquet 0.90.2 du 08/12, avec Mistral comme avec Synthetic : THÉRÈSE crée un
compte rendu Word (carte confirmée, carte « Fichier généré », fichier dans
`~/.therese/outputs/`), la personne tape « retrouve-le », `search_files`
revient vide et le logiciel écrit « Je n'ai trouvé aucun fichier pour cette
recherche. ». La recherche ne couvre que les fichiers indexés, pas ceux que
THÉRÈSE crée. La phrase du logiciel cite désormais les documents créés dans la
conversation (lus dans ses messages, donc aussi après un rechargement), sans
relancer le modèle : il n'a lu aucun de ces fichiers.
"""

import json
import uuid
from unittest.mock import AsyncMock

import pytest
from app.models.entities import Conversation, Message
from app.routers import chat
from app.services.context import ContextWindow
from app.services.providers.base import StreamEvent, ToolCall

VIDE = '{"found": false, "total": 0, "documents": []}'
NOM_CR = "Compte rendu de visite - T3 rue des Lilas, Manosque_731244ac.docx"
NOM_TABLEUR = "Suivi des visites_5b2e90aa.xlsx"


class ModeleInventeur:
    config = None

    def __init__(self):
        self.continuations = 0

    def prepare_context(self, messages):
        return ContextWindow(messages=messages)

    async def continue_with_tool_results(self, *args, **kwargs):
        self.continuations += 1
        yield StreamEvent(type="text", content="Le compte rendu parle d'un T5 imaginaire.")
        yield StreamEvent(type="done", stop_reason="end_turn")


def _fichier(nom: str, format_: str) -> dict:
    return {"file_id": uuid.uuid4().hex, "file_name": nom, "file_size": 2048,
            "download_url": f"/api/skills/download/{nom}", "format": format_,
            "local_dir": "/home/test/.therese/outputs"}


async def _conversation(session) -> str:
    conversation = Conversation(id=f"c-retrouve-{uuid.uuid4().hex[:8]}", title="Visite fictive")
    session.add(conversation)
    await session.commit()
    return conversation.id


async def _recu_de_document(session, conversation_id: str, nom: str, format_: str = "docx",
                            origine: str = "sans_document") -> None:
    """Le reçu écrit après la carte confirmée de generate_document (marqué par `_ecrire_reponse`)."""
    session.add(Message(
        conversation_id=conversation_id, role="assistant", model=chat.MODELE_RECU_CONFIRME,
        content=f"Document {format_.upper()} créé : {nom}",
        extra_data=json.dumps({"skill_files": [_fichier(nom, format_)],
                               "contenu_de_l_appel": "Compte rendu fictif.",
                               "provenance_documents": origine}),
    ))
    await session.commit()


async def _rechercher(monkeypatch, session, conversation_id: str, resultat: str = VIDE):
    modele = ModeleInventeur()
    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    monkeypatch.setattr(chat, "execute_memory_tool", AsyncMock(return_value=resultat))
    appel = ToolCall(id="recherche", name="search_files", arguments={"query": "compte rendu"})
    outils = [{"type": "function", "function": {"name": "search_files"}}]
    evenements = [json.loads(bloc.removeprefix("data: ")) async for bloc in
                  chat._execute_tools_and_continue(
                      modele, None, ContextWindow(messages=[]), "", [appel], outils,
                      conversation_id, 3, session=session,
                  )]
    texte = " ".join(e.get("content", "") for e in evenements if e["type"] == "text")
    return texte, modele


@pytest.mark.asyncio
async def test_document_cree_puis_recherche_vide_cite_le_document(monkeypatch, db_session):
    conversation_id = await _conversation(db_session)
    await _recu_de_document(db_session, conversation_id, NOM_CR)

    texte, modele = await _rechercher(monkeypatch, db_session, conversation_id)

    assert "aucun fichier" not in texte.lower()
    assert NOM_CR in texte
    assert "« Fichier généré »" in texte and "« Télécharger »" in texte
    assert "« Afficher dans le dossier »" in texte
    assert "T5 imaginaire" not in texte
    assert "joins-le" not in texte  # un seul document : il est relu d'office
    assert modele.continuations == 0


@pytest.mark.asyncio
async def test_deux_documents_crees_sont_cites_tous_les_deux(monkeypatch, db_session):
    conversation_id = await _conversation(db_session)
    await _recu_de_document(db_session, conversation_id, NOM_CR)
    # Le second vient d'un skill lancé après une réponse (BUG-130/136) :
    # le fichier est gardé sur la réponse elle-même, pas sur un reçu.
    db_session.add(Message(
        conversation_id=conversation_id, role="assistant", model="mistral-fictif",
        content="Voici le tableau.", extra_data=json.dumps({"skill_files": [_fichier(NOM_TABLEUR, "xlsx")],
                               "provenance_documents": "sans_document"}),
    ))
    await db_session.commit()

    texte, modele = await _rechercher(monkeypatch, db_session, conversation_id)

    assert "aucun fichier" not in texte.lower()
    assert NOM_CR in texte and NOM_TABLEUR in texte
    assert texte.index(NOM_CR) < texte.index(NOM_TABLEUR)
    # Karim : seul le dernier document est relu d'office, la phrase le dit.
    assert "que le dernier" in texte and "joins-le" in texte
    assert modele.continuations == 0


@pytest.mark.asyncio
async def test_document_ne_d_un_document_joint_n_est_pas_nomme(monkeypatch, db_session):
    """La phrase est gardée dans le fil et relue : le nom d'un fichier que le
    filtre de provenance retire ne doit pas y passer. Le document existe quand
    même, et la personne est renvoyée à sa carte, qui porte son nom."""
    conversation_id = await _conversation(db_session)
    await _recu_de_document(db_session, conversation_id, NOM_CR, origine="documents")

    texte, modele = await _rechercher(monkeypatch, db_session, conversation_id)

    assert NOM_CR not in texte
    assert "aucun fichier" not in texte.lower()
    assert "bien là" in texte and "« Fichier généré »" in texte
    assert modele.continuations == 0


@pytest.mark.asyncio
async def test_sans_document_cree_la_phrase_reste_la_meme(monkeypatch, db_session):
    conversation_id = await _conversation(db_session)
    db_session.add(Message(conversation_id=conversation_id, role="assistant", model="mistral-fictif",
                           content="Bonjour.", extra_data=json.dumps({"contexte": {}})))
    await db_session.commit()

    texte, modele = await _rechercher(monkeypatch, db_session, conversation_id)

    assert texte.strip() == "Je n'ai trouvé aucun fichier pour cette recherche."
    assert modele.continuations == 0


@pytest.mark.asyncio
async def test_document_d_une_autre_conversation_n_est_pas_cite(monkeypatch, db_session):
    autre = await _conversation(db_session)
    await _recu_de_document(db_session, autre, NOM_CR)
    conversation_id = await _conversation(db_session)

    texte, _ = await _rechercher(monkeypatch, db_session, conversation_id)

    assert NOM_CR not in texte
    assert "aucun fichier" in texte.lower()


@pytest.mark.asyncio
async def test_apres_rechargement_le_document_est_toujours_cite(monkeypatch, db_session):
    from app.models import database as db_module

    conversation_id = await _conversation(db_session)
    await _recu_de_document(db_session, conversation_id, NOM_CR)

    # Rechargement : une session neuve, rien en mémoire, tout se relit en base.
    async with db_module.AsyncSessionLocal() as session_neuve:
        texte, modele = await _rechercher(monkeypatch, session_neuve, conversation_id)

    assert "aucun fichier" not in texte.lower()
    assert NOM_CR in texte
    assert modele.continuations == 0


@pytest.mark.asyncio
async def test_recherche_qui_trouve_garde_son_comportement(monkeypatch, db_session):
    conversation_id = await _conversation(db_session)
    await _recu_de_document(db_session, conversation_id, NOM_CR)
    trouve = json.dumps({"found": True, "total": 1, "documents": [{"nom": "visite.md"}]})

    texte, modele = await _rechercher(monkeypatch, db_session, conversation_id, trouve)

    assert modele.continuations == 1
    assert "T5 imaginaire" in texte
