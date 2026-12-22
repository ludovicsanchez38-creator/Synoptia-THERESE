"""0.93 (Plateau, passe 1) : le point du matin parle de personnes, et pas des lettres d'information.

« lettre@… attend une réponse : « Vos aides 2027 » » et « c.rolland@… attend une
réponse » : la lettre se désabonnait par List-Unsubscribe, et la boîte IMAP
perdait le nom de l'expéditeur. Adresses inventées.
"""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from app.models.entities import EmailAccount
from app.services import workspace_tools
from app.services.courrier_en_attente import _courriers
from app.services.email.base_provider import EmailMessageDTO
from app.services.email.imap_smtp_provider import ImapSmtpProvider
from app.services.point_du_jour import rubrique_du_courrier
from imap_tools import MailMessage

MAINTENANT = datetime(2026, 12, 22, 7, tzinfo=UTC)


def _dto(**champs) -> EmailMessageDTO:
    return EmailMessageDTO(**{"id": "1", "subject": "Chauffe-eau", "from_email": "c.rolland@clients.test", "from_name": "Mme Rolland",
                              "to_emails": ["moi@exemple.test"], "date": MAINTENANT - timedelta(hours=20), **champs})


@pytest.mark.parametrize(("entetes", "attendu"), [
    ({"list-unsubscribe": ("<mailto:stop@info.test>",)}, True), ({"precedence": "Bulk"}, True), ({"list-id": "<l.info.test>"}, True),
    ({"auto-submitted": "auto-generated; x"}, True), ({"auto-submitted": "no"}, False), ({}, False), ({"precedence": "normal"}, False),
])
def test_une_lettre_d_information_n_attend_pas_de_reponse(entetes, attendu):
    dto = _dto()
    dto.ajouter_entetes_de_suivi(entetes)
    assert dto.automatique is attendu
    boite = EmailAccount(id="b", email="moi@exemple.test", provider="imap")
    recus = list(_courriers(boite, [dto], {"moi@exemple.test"}, MAINTENANT - timedelta(days=9), MAINTENANT, envoye=False))
    assert bool(recus) is not attendu


def test_le_point_nomme_la_personne():
    boite = EmailAccount(id="b", email="moi@exemple.test", provider="imap")
    recus = list(_courriers(boite, [_dto(), _dto(id="2", from_name=None, from_email="x@clients.test")], {"moi@exemple.test"},
                            MAINTENANT - timedelta(days=9), MAINTENANT, envoye=False))
    rubrique = rubrique_du_courrier([], recus, MAINTENANT)
    assert "Mme Rolland attend une réponse : « Chauffe-eau »" in rubrique and "x@clients.test attend une réponse" in rubrique


@pytest.mark.parametrize(("de", "attendu"), [
    ("Mme Rolland <c.rolland@clients.test>", "Mme Rolland"), ('"Rolland, Claire" <c.rolland@clients.test>', "Rolland, Claire"),
    ("=?utf-8?q?N=C3=A9goce?= Sanitaire <compta@negoce.test>", "Négoce Sanitaire"), ("c.rolland@clients.test", None),
])
def test_la_boite_imap_garde_le_nom_de_l_expediteur(de, attendu):
    message = MailMessage.from_bytes(f"From: {de}\r\nTo: moi@exemple.test\r\nSubject: Essai\r\n\r\nBonjour".encode())
    fournisseur = ImapSmtpProvider.__new__(ImapSmtpProvider)
    assert fournisseur._imap_to_dto(message).from_name == attendu


@pytest.mark.parametrize("outil", ["read_emails", "search_emails"])
async def test_le_modele_garde_l_adresse_a_qui_repondre(db_session, monkeypatch, outil):
    """Avec le nom seul, « envoie-le à Mme Rolland » répondait « je n'ai pas son adresse »."""
    fournisseur = AsyncMock()
    fournisseur.list_messages.return_value = ([_dto(), _dto(id="2", from_name=None, from_email="x@clients.test")], None)
    monkeypatch.setattr(workspace_tools, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    lu = await workspace_tools.execute_workspace_tool(outil, {"query": "Rolland"}, db_session)
    assert "Mme Rolland, c.rolland@clients.test" in lu and "x@clients.test, x@" not in lu
