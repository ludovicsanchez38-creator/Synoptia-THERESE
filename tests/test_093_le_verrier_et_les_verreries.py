"""0.93 (Plateau, passe 8) : « Fais suivre la facture du verrier » : rien trouvé, le message venait de « Verreries du Sud »."""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import workspace_tools
from app.services.email.base_provider import EmailMessageDTO


@pytest.fixture
def boite(monkeypatch):
    recu = EmailMessageDTO(id="v", thread_id="v", subject="Facture VS-12", from_email="compta@verreries.test", from_name="Verreries du Sud", to_emails=["moi@exemple.test"], date=datetime(2026, 12, 20, tzinfo=UTC))
    fournisseur = MagicMock()
    fournisseur.list_messages = AsyncMock(side_effect=lambda **k: ([], None) if k.get("query") else ([recu], None))
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], [], False))
    monkeypatch.setattr(workspace_tools, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    return fournisseur


@pytest.mark.parametrize("outil", ["_read_emails", "_search_emails"])
async def test_les_derniers_recus_partent_avec_la_reponse(boite, outil):
    lu = await getattr(workspace_tools, outil)({"query": "verrier"}, None)
    assert "Verreries du Sud" in lu and "compta@verreries.test" in lu and "avec d'autres mots" in lu


@pytest.mark.parametrize("query", ["from:verrier", "paul@exemple.test"])
async def test_une_adresse_exacte_absente_reste_absente(boite, query):
    assert (await workspace_tools._search_emails({"query": query}, None)).startswith("Aucun email trouve")


async def test_une_boite_illisible_ne_change_rien(boite):
    boite.list_messages.side_effect = lambda **k: ([], None) if k.get("query") else (_ for _ in ()).throw(OSError("coupure"))
    assert await workspace_tools._search_emails({"query": "verrier"}, None) == "Aucun email trouve pour la recherche 'verrier'."
