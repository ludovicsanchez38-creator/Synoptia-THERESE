"""T02 : la recherche de sujet du chat jusqu'au serveur IMAP local."""

import asyncio
import os
import re
from email import policy
from email.message import EmailMessage

import pytest
from app.models.entities import EmailAccount
from app.services import encryption
from app.services.email.imap_smtp_provider import ImapSmtpProvider
from app.services.workspace_tools import execute_workspace_tool
from imap_tools import MailBoxUnencrypted

_COURRIERS = {
    1: ("Écluse \N{EM DASH} visite du Moulin d’Essai", "Horaires de visite", False),
    2: ("Invitation fictive", "Le moulin est ouvert", False),
    3: ("Ancien Moulin", "Dossier traité", True),
}


async def _repondre_imap(lecteur, ecrivain, recherches):
    ecrivain.write(b"* OK Boite de test\r\n")
    try:
        while ligne := await lecteur.readline():
            tag, _, commande = ligne.decode("ascii").strip().partition(" ")
            verbe, _, suite = commande.partition(" ")
            reponse = b""
            if verbe == "CAPABILITY":
                reponse = b"* CAPABILITY IMAP4rev1\r\n"
            elif verbe == "SELECT":
                reponse = b"* 3 EXISTS\r\n"
            elif verbe == "UID" and suite.startswith("SEARCH "):
                recherches.append(suite)
                champs = re.findall(r'\b(SUBJECT|BODY) "((?:[^"\\]|\\.)*)"', suite)
                trouves = [
                    str(uid) for uid, (sujet, corps, lu) in _COURRIERS.items()
                    if ("UNSEEN" not in suite or not lu)
                    and (not champs or any(
                        terme.casefold() in (sujet if champ == "SUBJECT" else corps).casefold()
                        for champ, terme in champs
                    ))
                ]
                reponse = (" ".join(["* SEARCH", *trouves]) + "\r\n").encode("ascii")
            elif verbe == "UID" and suite.startswith("FETCH "):
                _, ids, champs = suite.split(" ", 2)
                assert "BODY.PEEK[HEADER]" in champs
                for uid in sorted(map(int, ids.split(","))):
                    sujet, _, lu = _COURRIERS[uid]
                    courrier = EmailMessage(policy=policy.SMTP)
                    courrier["Subject"] = sujet
                    entetes = courrier.as_bytes()
                    flags = r"\Seen" if lu else ""
                    reponse += (
                        f"* {uid} FETCH (UID {uid} FLAGS ({flags}) BODY[HEADER] "
                        f"{{{len(entetes)}}}\r\n"
                    ).encode("ascii") + entetes + b")\r\n"
            elif verbe == "LOGOUT":
                reponse = b"* BYE Fin de l'essai\r\n"
            else:
                assert verbe == "LOGIN"
            ecrivain.write(reponse + f"{tag} OK {verbe}\r\n".encode("ascii"))
            await ecrivain.drain()
            if verbe == "LOGOUT":
                break
    finally:
        ecrivain.close()
        await ecrivain.wait_closed()


@pytest.mark.parametrize(
    ("requete", "non_lus", "criteres", "attendus"),
    [
        (None, False, 'ALL', (1, 2, 3)),
        ("moulin", False, '((OR BODY "moulin" SUBJECT "moulin"))', (1, 2, 3)),
        ("subject:moulin", False, '(SUBJECT "moulin")', (1, 3)),
        ("SUBJECT: MOULIN", True, '(UNSEEN SUBJECT "MOULIN")', (1,)),
        ('subject:"du Moulin"', False, '(SUBJECT "du Moulin")', (1,)),
        ("subject:absent", False, '(SUBJECT "absent")', ()),
    ],
)
async def test_read_emails_recherche_dans_le_sujet(
    db_session, monkeypatch, record_property, requete, non_lus, criteres, attendus,
):
    recherches = []
    serveur = await asyncio.start_server(
        lambda lecteur, ecrivain: _repondre_imap(lecteur, ecrivain, recherches),
        "127.0.0.1", int(os.environ.get("THERESE_TEST_PORT_IMAP_T02", "0")),
    )
    async with serveur:
        port = serveur.sockets[0].getsockname()[1]
        db_session.add(EmailAccount(
            id="boite-t02", email="boite@example.test", provider="imap",
            imap_host="127.0.0.1", imap_port=port, imap_password="fictif",
        ))
        await db_session.commit()
        monkeypatch.setattr(encryption, "decrypt_value", lambda valeur: valeur)
        # Le banc écoute uniquement en boucle locale. Il n'exerce pas TLS.
        monkeypatch.setattr(
            ImapSmtpProvider, "_create_mailbox",
            lambda self, timeout: MailBoxUnencrypted("127.0.0.1", port, timeout=5),
        )
        resultat = await execute_workspace_tool(
            "read_emails", {"query": requete, "unread_only": non_lus}, db_session,
        )

    trouves = tuple(uid for uid, (sujet, _, _) in _COURRIERS.items() if sujet in resultat)
    record_property("search", recherches[-1] if recherches else "absent")
    record_property("messages_fictifs_trouves", ",".join(map(str, trouves)))
    assert trouves == attendus, resultat
    assert recherches == [f"SEARCH CHARSET US-ASCII {criteres}"]
    if not attendus:
        assert resultat == "Aucun email trouve."
