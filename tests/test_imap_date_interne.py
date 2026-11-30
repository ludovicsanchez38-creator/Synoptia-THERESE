"""La date du serveur IMAP dépanne les anciens messages sans en-tête Date."""

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from app.models import database
from app.models.entities import EmailAccount, EmailMessage
from app.services.email.imap_smtp_provider import ImapSmtpProvider
from imap_tools import MailBox


@pytest.fixture
def serveur_imap(monkeypatch):
    # Le doublon remplace la connexion, tandis qu'imap-tools décode les FETCH.
    serveur = MagicMock()
    serveur._simple_command.return_value = "OK", [b"LOGIN completed"]
    serveur.select.return_value = "OK", [b"5"]
    serveur.logout.return_value = "BYE", [b"LOGOUT completed"]
    messages = {
        "1": (b"", b" 4-Mar-2014 12:30:00 +0530"),
        "2": (b"Date: Tue, 10 May 2016 11:00:00 +0200\r\n", b"17-May-2016 12:30:00 -0700"),
        "3": (b"Date:\r\n", b"31-Feb-2013 06:45:00 +0000"),
        "4": (b"Date:    \r\n", b"13-Jun-2012 08:00:00 -0330"),
        "5": (b"", None),
    }

    def uid(commande, *args):
        if commande == "SEARCH":
            critere = args[-1]
            trouve = b"1 2 3 4 5" if critere == b"ALL" else critere.removeprefix(b"(UID ").removesuffix(b")")
            return "OK", [trouve]
        assert commande == "fetch"
        identifiants, champs = args
        reponses = []
        section = "HEADER" if "BODY.PEEK[HEADER]" in champs else ""
        for identifiant in sorted(identifiants.split(",")):
            entete, date_interne = messages[identifiant]
            contenu = b"From: archives@example.invalid\r\nSubject: Archives\r\n" + entete + b"\r\n"
            if not section:
                contenu += b"Corps du message"
            debut = f"{identifiant} (UID {identifiant} FLAGS () BODY[{section}] {{{len(contenu)}}}".encode()
            fin = b")"
            if "INTERNALDATE" in champs and date_interne is not None:
                # Tester les deux positions possibles autour du littéral BODY.
                attribut = b' INTERNALDATE "' + date_interne + b'"'
                if identifiant == "1":
                    fin = attribut + fin
                else:
                    debut = debut.replace(b" BODY", attribut + b" BODY", 1)
            reponses.extend([(debut, contenu), fin])
        return "OK", reponses

    serveur.uid.side_effect = uid
    monkeypatch.setattr(MailBox, "_get_mailbox_client", lambda self: serveur)
    return serveur


@pytest.mark.asyncio
async def test_liste_entetes_demande_la_date_interne_dans_le_meme_fetch(serveur_imap):
    fournisseur = ImapSmtpProvider("lecteur@example.invalid", "fictif", "imap.example.invalid")
    messages, suite = await fournisseur.list_messages(max_results=5)

    assert suite is None
    assert [(message.id, message.date) for message in messages] == [
        ("5", datetime(1900, 1, 1)),
        ("4", datetime(2012, 6, 13, 11, 30, tzinfo=UTC)),
        ("3", datetime(1900, 1, 1)),
        ("2", datetime(2016, 5, 10, 9, tzinfo=UTC)),
        ("1", datetime(2014, 3, 4, 7, tzinfo=UTC)),
    ]
    fetches = [appel.args[2] for appel in serveur_imap.uid.call_args_list if appel.args[0] == "fetch"]
    assert len(fetches) == 1
    assert "BODY.PEEK[HEADER]" in fetches[0]
    assert "INTERNALDATE" in fetches[0]
    assert all(not message.is_read and not message.body_plain for message in messages)


@pytest.mark.asyncio
@pytest.mark.parametrize("serveur_disponible", [True, False])
async def test_le_detail_actualise_un_ancien_cache_et_garde_le_corps_hors_ligne(
    client, serveur_imap, monkeypatch, serveur_disponible, record_property,
):
    ancien = datetime(1900, 1, 1)
    async with database.AsyncSessionLocal() as session:
        session.add(EmailAccount(id="archives", email="lecteur@example.invalid", provider="imap", imap_host="imap.example.invalid"))
        session.add(EmailMessage(
            id="1", thread_id="1", account_id="archives", from_email="archives@example.invalid",
            to_emails="[]", reply_to_emails="[]", labels="[]", date=ancien, internal_date=ancien,
            body_plain="Copie locale", priority="high",
        ))
        await session.commit()
    monkeypatch.setattr("app.routers.email.decrypt_value", lambda _: "fictif")
    if not serveur_disponible:
        serveur_imap.uid.side_effect = OSError("serveur indisponible")

    premier = await client.get("/api/email/messages/1", params={"account_id": "archives"})
    assert premier.status_code == 200
    record_property("date_affichee", premier.json()["date"])
    if not serveur_disponible:
        assert premier.json()["body_plain"] == "Copie locale"
        assert serveur_imap.uid.called
        return

    second = await client.get("/api/email/messages/1", params={"account_id": "archives"})
    assert second.status_code == 200
    for lecture in (premier, second):
        assert datetime.fromisoformat(lecture.json()["date"]) == datetime(2014, 3, 4, 7, tzinfo=UTC)
        assert lecture.json()["body_plain"] == "Corps du message"
    assert second.json()["priority"] == "high"
    fetches = [appel.args[2] for appel in serveur_imap.uid.call_args_list if appel.args[0] == "fetch"]
    assert len(fetches) == 1
    assert "BODY.PEEK[]" in fetches[0]
    assert "INTERNALDATE" in fetches[0]
