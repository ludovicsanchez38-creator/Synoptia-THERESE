"""0.93 : « transfère le mail de Rexel » finissait par « ouvre-le et colle son contenu ici ».

Aucun outil ne rendait le texte d'un mail : la liste ne porte que les objets. Une recherche qui
désigne un à trois messages rend maintenant leur texte entier. Boîte et adresses inventées."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import workspace_tools as wt
from app.services.email.base_provider import EmailMessageDTO

MOI = "moi@exemple.test"


def _dto(identifiant, objet, de, a=MOI, corps=None, html=None, heures=5):
    return EmailMessageDTO(id=identifiant, subject=objet, from_email=de, to_emails=[a], body_plain=corps, body_html=html,
                           message_id=f"<{identifiant}@exemple.test>", date=datetime.now(UTC) - timedelta(hours=heures))


CORPS = "Monsieur,\n\nLa facture 4471, d'un montant de 1 284,60 €, reste impayée.\nMerci de régler sous huit jours."


def _boite(monkeypatch, entetes, complets, envoyes=()):
    fournisseur = MagicMock()
    fournisseur.list_messages = AsyncMock(return_value=(entetes, None))
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], list(envoyes), False))
    fournisseur.get_message = AsyncMock(side_effect=lambda i: next(m for m in complets if m.id == i))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    return fournisseur


@pytest.mark.parametrize("lire", [lambda: wt._read_emails({"max_results": 1}, None), lambda: wt._search_emails({"query": "facture"}, None)])
@pytest.mark.parametrize("corps,html", [(CORPS, None), (None, "<p>" + CORPS.replace("\n", "<br>") + "</p>")])
async def test_le_message_designe_se_lit_en_entier(monkeypatch, lire, corps, html):
    _boite(monkeypatch, [_dto("m1", "Relance", "compta@exemple.test")], [_dto("m1", "Relance", "compta@exemple.test", corps=corps, html=html)])
    lu = await lire()
    assert "1 284,60 €, reste impayée." in lu and "Merci de régler sous huit jours." in lu


async def test_une_longue_liste_dit_comment_lire_un_message(monkeypatch):
    entetes = [_dto(f"m{n}", f"Objet {n}", f"a{n}@exemple.test") for n in range(6)]
    fournisseur = _boite(monkeypatch, entetes, [])
    lu = await wt._read_emails({}, None)
    assert "texte entier d'un message" in lu
    fournisseur.get_message.assert_not_awaited()


async def test_un_message_tres_long_le_dit(monkeypatch):
    _boite(monkeypatch, [_dto("m1", "Contrat", "a@exemple.test")], [_dto("m1", "Contrat", "a@exemple.test", corps="mot " * 9000)])
    lu = await wt._read_emails({}, None)
    assert "la suite n'a pas été lue" in lu and len(lu) < 9000


async def test_un_message_envoye_se_relit_aussi(monkeypatch):
    envoi = _dto("Sent::1", "Devis éclairage", MOI, a="paul@exemple.test", heures=200)
    _boite(monkeypatch, [], [_dto("Sent::1", "Devis éclairage", MOI, a="paul@exemple.test", corps="Mon prix : 2 180 € HT.")], [envoi])
    lu = await wt._search_emails({"query": "éclairage"}, None)
    assert "Mon prix : 2 180 € HT." in lu and "contenu non lu" not in lu


async def test_un_texte_illisible_laisse_la_liste(monkeypatch):
    fournisseur = _boite(monkeypatch, [_dto("m1", "Relance", "compta@exemple.test")], [])
    fournisseur.get_message.side_effect = OSError("coupure")
    assert "Relance" in await wt._read_emails({}, None)
