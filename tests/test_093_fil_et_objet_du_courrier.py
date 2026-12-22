"""0.93 (Plateau, passe 2) : « Attends, ajoute que le nouveau total sera de 4 635 euros ».

La carte refaite complétait l'objet (« Re : Buffet du 12 juin – confirmation pour
95 personnes ») et la réponse repartait hors du fil. L'objet d'un mail reçu perdait
aussi une espace quand son expéditeur l'avait replié. Boîte et adresses inventées.
"""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services.email.base_provider import EmailMessageDTO
from app.services.email.imap_smtp_provider import ImapSmtpProvider
from app.services.workspace_tools import _message_auquel_repondre
from imap_tools import MailMessage

CLIENTE = "claire@clients.test"


def _boite(*recus):
    messages = [EmailMessageDTO(id=i, subject=objet, from_email=de, to_emails=["moi@exemple.test"], message_id=f"<{i}@clients.test>",
                                date=datetime.now(UTC) - timedelta(hours=heures)) for i, objet, de, heures in recus]
    boite = MagicMock()
    boite.lire_en_tetes_suivi = AsyncMock(return_value=(messages, [], False))
    return boite


@pytest.mark.parametrize("objet", [
    "Re : Buffet du 12 juin – confirmation pour 95 personnes", "Re: buffet du 12 juin", "RE : Votre buffet du 12 juin : c'est d'accord",
])
async def test_un_objet_complete_reste_dans_le_fil(objet):
    boite = _boite(("bon", "Re: buffet du 12 juin", CLIENTE, 20), ("facture", "Facture du mois", CLIENTE, 1),
                   ("autre", "Buffet du 12 juin", "x@clients.test", 1))
    origine = await _message_auquel_repondre(boite, CLIENTE, objet)
    assert origine is not None and origine[0] == "<bon@clients.test>"


async def test_l_objet_exact_passe_avant_un_message_plus_recent():
    boite = _boite(("exact", "Buffet du 12 juin", CLIENTE, 50), ("proche", "Buffet du 12 juin, le vin", CLIENTE, 1))
    origine = await _message_auquel_repondre(boite, CLIENTE, "Re: Buffet du 12 juin")
    assert origine is not None and origine[0] == "<exact@clients.test>"


@pytest.mark.parametrize("objet", ["Re : Buffet", "Re : Votre devis du 3 mars", "Buffet du 12 juin – confirmation"])
async def test_un_mot_commun_ne_suffit_pas(objet):
    boite = _boite(("bon", "Buffet du 12 juin", CLIENTE, 1), ("devis", "Devis", CLIENTE, 1))
    assert await _message_auquel_repondre(boite, CLIENTE, objet) is None


@pytest.mark.parametrize(("entete", "attendu"), [
    (b"Cantine scolaire : =?utf-8?q?pi=C3=A8ces_=C3=A0?=\r\n fournir", "Cantine scolaire : pièces à fournir"),
    (b"=?utf-8?q?R=C3=A9union?=\r\n =?utf-8?q?_de_chantier?=", "Réunion de chantier"),
    (b"Un objet simple mais long\r\n sur deux lignes", "Un objet simple mais long sur deux lignes"),
    (b"=?utf-8?q?Pi=C3=A8ces?= du dossier", "Pièces du dossier"),
])
def test_un_objet_replie_garde_ses_espaces(entete, attendu):
    message = MailMessage([(b"1 (UID 1 RFC822 {1}", b"Subject: " + entete + b"\r\nFrom: a@clients.test\r\n\r\nBonjour"), b")"])
    boite = ImapSmtpProvider(email_address="moi@exemple.test", password="fictif", imap_host="localhost", smtp_host="localhost")
    assert boite._imap_to_dto(message).subject == attendu
