"""0.93 (Plateau, passe 2) : « Relance la mairie, elle ne m'a pas répondu ».

« Aucun e-mail pour cette recherche », alors que son message était dans la boîte :
seuls l'objet et le corps étaient interrogés, « from: » cherchait ces lettres, et
les mails envoyés n'étaient jamais regardés. Boîte et adresses inventées."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import civil_time, workspace_tools
from app.services.email.base_provider import EmailMessageDTO
from app.services.email.imap_smtp_provider import ImapSmtpProvider
from app.services.workspace_tools import _message_auquel_repondre

MAIRIE = "marches@mairie.test"


def _dto(identifiant, objet, *, de="moi@exemple.test", a=MAIRIE, heures=2):
    return EmailMessageDTO(id=identifiant, subject=objet, from_email=de, to_emails=[a], message_id=f"<{identifiant}@exemple.test>",
                           date=datetime.now(UTC) - timedelta(hours=heures))


@pytest.fixture
def boite(monkeypatch):
    fournisseur = MagicMock()
    fournisseur.list_messages = AsyncMock(return_value=([], None))
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], [
        _dto("neuf", "Envoi des pièces"), _dto("vieux", "Premier contact", heures=90), _dto("autre", "Devis", a="claire@clients.test")], False))
    monkeypatch.setattr(workspace_tools, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    return fournisseur


@pytest.mark.parametrize("query", ["mairie", "to:mairie", "Mairie"])
async def test_les_mails_envoyes_se_retrouvent(boite, query):
    lu = await workspace_tools._search_emails({"query": query}, None)
    assert "Aucun email reçu" in lu and lu.index("Envoi des pièces") < lu.index("Premier contact") and "Devis" not in lu


async def test_sans_rien_la_reponse_ne_change_pas(boite):
    assert await workspace_tools._search_emails({"query": "piscine"}, None) == "Aucun email trouve pour la recherche 'piscine'."


async def test_des_envoyes_illisibles_ne_cachent_pas_les_recus(boite):
    boite.list_messages.return_value = ([_dto("r", "Consultation", de=MAIRIE, a="moi@exemple.test")], None)
    boite.lire_en_tetes_suivi.side_effect = OSError("coupure")
    lu = await workspace_tools._search_emails({"query": "mairie"}, None)
    assert "Consultation" in lu and "Envoyés" not in lu


async def test_une_relance_suit_le_mail_reste_sans_reponse(boite):
    origine = await _message_auquel_repondre(boite, MAIRIE, "Re : Envoi des pièces")
    assert origine is not None and origine[0] == "<neuf@exemple.test>"
    assert await _message_auquel_repondre(boite, "x@clients.test", "Re : Envoi des pièces") is None


@pytest.mark.parametrize(("query", "attendu"), [
    ("from:comptable", '((FROM "comptable"))'), ('de:"Jean Roux"', '((FROM "Jean Roux"))'), ("to:mairie", '((TO "mairie"))'),
    ("from:comptable facture", '((FROM "comptable") (OR BODY "facture" SUBJECT "facture"))'),
    ("mairie", '((OR BODY "mairie" SUBJECT "mairie"))'),
])
def test_from_et_to_visent_les_personnes(query, attendu):
    assert str(ImapSmtpProvider._criteres(False, query, False)) == attendu


def test_la_recherche_elargie_regarde_les_personnes_mot_a_mot():
    elargis = str(ImapSmtpProvider._criteres_elargis(True, "mairie cantine", False))
    assert 'FROM "mairie"' in elargis and 'FROM "cantine"' in elargis and "UNSEEN" in elargis
    assert ImapSmtpProvider._criteres_elargis(False, "subject:mairie", False) is None


@pytest.mark.parametrize("outil", ["read_emails", "search_emails"])
async def test_l_heure_d_un_mail_est_celle_de_la_personne(boite, monkeypatch, outil):
    """« Paul t'a écrit à 00 h 33 » pour un mail reçu à 1 h 33 : l'en-tête était en temps universel."""
    recu = datetime(2026, 12, 22, 0, 33, tzinfo=UTC)
    # `time.tzset` n'existe pas sous Windows : l'horloge du poste se pose là où le moteur la demande,
    # et cette horloge est bien celle de la machine qui joue l'essai.
    assert civil_time.a_l_heure_du_poste(recu).utcoffset() == datetime.fromtimestamp(recu.timestamp()).astimezone().utcoffset()
    monkeypatch.setattr(civil_time, "a_l_heure_du_poste", lambda instant: instant.astimezone(civil_time.PARIS))
    message = _dto("p", "Annulation", de="paul@clients.test", a="moi@exemple.test")
    message.date = recu
    boite.list_messages.return_value = ([message], None)
    lu = await workspace_tools.execute_workspace_tool(outil, {"query": "Paul"}, None)
    assert "22/12 01:33" in lu and "00:33" not in lu
