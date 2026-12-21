"""Restaurer une sauvegarde sans document produit efface `outputs/`.

Le registre des documents, déjà créé, ne recréait pas ce dossier : le premier
export Markdown d'un document ou d'une conversation tombait en erreur 500
jusqu'au redémarrage de THÉRÈSE. C'est aussi ce qui faisait tomber
`test_documents_router.py::TestExport` après les essais de sauvegarde.
"""

import shutil

import pytest
from app.models.database import get_session_context
from app.models.entities import Conversation, Message
from app.services.skills.registry import get_skills_registry


@pytest.fixture
def sorties_effacees(client):
    """L'état laissé par la restauration : registre en place, dossier absent."""
    dossier = get_skills_registry().output_dir
    shutil.rmtree(dossier)
    yield dossier
    dossier.mkdir(parents=True, exist_ok=True)


async def test_exporter_un_document_apres_une_restauration(client, sorties_effacees):
    document = (await client.post("/api/documents", json={"title": "Guide", "brief": "Le besoin"})).json()
    section = (await client.post(
        f"/api/documents/{document['id']}/sections", json={"title": "Introduction", "order": 10.0, "depth": 0},
    )).json()
    await client.patch(f"/api/documents/sections/{section['id']}", json={"content": "Le texte."})

    reponse = await client.get(f"/api/documents/{document['id']}/export?format=md")

    assert reponse.status_code == 200, reponse.text
    fichier = await client.get(reponse.json()["download_url"])
    assert fichier.status_code == 200 and "Le texte." in fichier.text


async def test_exporter_une_conversation_apres_une_restauration(client, sorties_effacees):
    async with get_session_context() as session:
        session.add(Conversation(id="fil-export", title="Devis"))
        await session.flush()
        session.add(Message(conversation_id="fil-export", role="user", content="Bonjour"))

    reponse = await client.get("/api/chat/conversations/fil-export/export?format=md")

    assert reponse.status_code == 200, reponse.text
    assert (await client.get(reponse.json()["download_url"])).status_code == 200


async def test_generer_un_word_apres_une_restauration(client, sorties_effacees):
    from app.services.skills.docx_generator import DocxSkill

    competence = DocxSkill(sorties_effacees)
    shutil.rmtree(sorties_effacees)
    assert competence.get_output_path("abc", "Note").parent.is_dir()
