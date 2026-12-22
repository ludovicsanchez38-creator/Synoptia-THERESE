"""0.93 : « combien de mails j'ai envoyés aujourd'hui ? » s'arrêtait à la limite des 25 étapes, sans réponse.

Aucune lecture ne rendait la boîte d'envoi. Boîte et adresses inventées."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import workspace_tools as wt
from app.services.email.base_provider import EmailMessageDTO


def _envoi(n, a, objet, jours=0):
    midi = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).astimezone(UTC)
    return EmailMessageDTO(id=f"Sent::{n}", subject=objet, from_email="moi@exemple.test", to_emails=[a], body_plain=f"Texte {n}",
                           message_id=f"<{n}@exemple.test>", date=midi - timedelta(days=jours))


@pytest.fixture
def boite(monkeypatch):
    envois = [_envoi(n, "karim@exemple.test", f"Planning {n}") for n in range(4)] + [_envoi(8, "paolo@exemple.test", "Devis", jours=1), _envoi(9, "paolo@exemple.test", "Ancien", jours=20)]
    fournisseur = MagicMock(list_messages=AsyncMock(return_value=([], None)), lire_en_tetes_suivi=AsyncMock(return_value=([], envois, False)))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    return fournisseur


@pytest.mark.parametrize("lire", [lambda q: wt._read_emails({"query": q}, None), lambda q: wt._search_emails({"query": q}, None)])
@pytest.mark.parametrize("requete,nombre,present,absent", [
    ("in:sent newer_than:0d", 4, "Planning 3", "Devis"), ("mails envoyés aujourd'hui", 4, "Planning 0", "Devis"), ("in:sent", 6, "Ancien", None),
    ("in:sent to:paolo", 2, "Texte 8", "Planning"), ("label:sent hier", 1, "Devis", "Planning")])
async def test_la_boite_d_envoi_se_lit(boite, lire, requete, nombre, present, absent):
    lu = await lire(requete)
    assert f"**{nombre} mail(s) envoyé(s)" in lu and present in lu and (absent is None or absent not in lu)
    boite.list_messages.assert_not_awaited()


async def test_aucun_envoi_et_une_panne_ne_se_confondent_pas(boite):
    boite.lire_en_tetes_suivi.return_value = ([], [], False)
    assert (await wt._read_emails({"query": "in:sent"}, None)).startswith("Aucun mail envoyé")
    boite.lire_en_tetes_suivi.side_effect = OSError("coupure")
    assert "n'a pas pu être lue" in await wt._read_emails({"query": "in:sent"}, None)


@pytest.mark.parametrize("requete", ["is:unread", "from:karim", "formulaire envoyé par Paul", None])
async def test_les_autres_demandes_lisent_la_boite_de_reception(boite, requete):
    await wt._read_emails({"query": requete}, None)
    boite.list_messages.assert_awaited()
