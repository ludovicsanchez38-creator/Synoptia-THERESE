"""0.94 : dans l'atelier Documents, « raccourcis le deuxième paragraphe », et le service d'IA lâche en route.

Deux pages rédigées, relues, validées. La retouche s'écrivait par-dessus au fil de l'eau : coupée au premier paragraphe, ou la
personne partie sur un autre document, il ne restait que ce paragraphe, et le texte d'origine n'existait plus nulle part."""
import app.models.database as db_module
import pytest
from app.models.entities import Document, DocumentSection
from app.routers import documents as routeur
from app.services.error_handler import ErreurPourEcran
from sqlmodel import select

from tests.test_documents_draft_validate import _create_document, _create_section, _parse_sse

ORIGINE = "Deux pages relues par Zoé, avec le prix de 4 800 €.\n\nEt les délais, au jour près."


@pytest.fixture
async def section(client, monkeypatch):
    """Une section écrite et validée, dans un document terminé ; l'écriture au fil de l'eau n'attend pas ses deux secondes."""
    monkeypatch.setattr(routeur, "DRAFT_FLUSH_INTERVAL_SECONDS", 0.0)

    async def resume(self, **_):
        return "Résumé."

    monkeypatch.setattr("app.services.llm.LLMService.generate_content", resume)
    document = await _create_document(client)
    creee = await _create_section(client, document["id"], "Notre proposition", order=10.0)
    await client.patch(f"/api/documents/sections/{creee['id']}", json={"content": ORIGINE})
    assert (await client.post(f"/api/documents/sections/{creee['id']}/validate")).status_code == 200
    return creee["id"]


def _flux(monkeypatch, morceaux, panne=None):
    async def flux(self, contexte, **_):
        for morceau in morceaux:
            yield morceau
        if panne:
            raise panne

    monkeypatch.setattr("app.services.llm.LLMService.stream_response", flux)


async def _lire(identifiant):
    async with db_module.AsyncSessionLocal() as session:
        lue = await session.get(DocumentSection, identifiant)
        document = await session.get(Document, lue.document_id)
        return lue.content, lue.status, document.status


async def test_une_retouche_coupee_garde_le_texte_d_origine(client, monkeypatch, section):
    _flux(monkeypatch, ["Notre proposition, en ", "plus court.\n\n"], ErreurPourEcran("Le service d'IA ne répond plus."))
    reponse = await client.post(f"/api/documents/sections/{section}/draft", json={"instruction": "Raccourcis le deuxième paragraphe"})
    fin = _parse_sse(reponse.text)[-1]
    assert await _lire(section) == (ORIGINE, "validee", "termine")
    assert fin["type"] == "error" and "ne répond plus" in fin["content"] and "comme elle était" in fin["content"]


async def test_partir_sur_un_autre_document_garde_le_texte_d_origine(client, monkeypatch, section):
    _flux(monkeypatch, ["Notre proposition, en ", "plus court.", " Jamais lu."])
    async with db_module.AsyncSessionLocal() as session:
        cible = await session.get(DocumentSection, section)
        document = await session.get(Document, cible.document_id)
        flux = routeur._draft_stream(document, [cible], cible, "Raccourcis", session)
        await flux.__anext__()
        await flux.__anext__()
        await flux.aclose()
    assert await _lire(section) == (ORIGINE, "validee", "termine")


async def test_une_retouche_menee_au_bout_remplace_le_texte(client, monkeypatch, section):
    _flux(monkeypatch, ["Notre proposition, ", "en plus court.\n\nPISTES:\n- Une option"])
    await client.post(f"/api/documents/sections/{section}/draft", json={"instruction": "Raccourcis"})
    assert await _lire(section) == ("Notre proposition, en plus court.", "brouillon", "en_cours")


async def test_une_premiere_redaction_coupee_garde_ce_qui_est_ecrit(client, monkeypatch):
    monkeypatch.setattr(routeur, "DRAFT_FLUSH_INTERVAL_SECONDS", 0.0)
    document = await _create_document(client)
    creee = await _create_section(client, document["id"], "Neuve", order=10.0)
    _flux(monkeypatch, ["Premier fragment. ", "Second fragment."], ErreurPourEcran("Le service d'IA ne répond plus."))
    reponse = await client.post(f"/api/documents/sections/{creee['id']}/draft", json={"instruction": None})
    assert await _lire(creee["id"]) == ("Premier fragment. Second fragment.", "brouillon", "en_cours")
    assert "comme elle était" not in _parse_sse(reponse.text)[-1]["content"]
    async with db_module.AsyncSessionLocal() as session:
        assert len((await session.execute(select(DocumentSection))).scalars().all()) == 1
