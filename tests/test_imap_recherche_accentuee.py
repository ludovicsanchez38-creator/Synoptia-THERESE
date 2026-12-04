"""T01 : faire passer read_emails par imap-tools et le vrai protocole IMAP."""

import socket
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from email.header import Header
from imaplib import IMAP4_SSL
from unittest.mock import AsyncMock

import pytest
from app.services import workspace_tools
from app.services.email.imap_smtp_provider import ImapSmtpProvider
from app.services.error_handler import ErreurPourEcran

SUJET = "Étude de la rivière"
ENTETE = (
    f"From: archives@example.invalid\r\nSubject: {Header(SUJET, 'utf-8').encode()}\r\n"
    "Date: Fri, 4 Dec 2026 10:00:00 +0100\r\n\r\n"
).encode("ascii")


def _dialogue_imap(connexion, commandes, refus):
    with connexion.makefile("rb") as flux:
        connexion.sendall(b"* OK Boite fictive\r\n")
        for ligne in flux:
            etiquette, commande = ligne.rstrip(b"\r\n").split(b" ", 1)
            if commande == b"CAPABILITY":
                connexion.sendall(b"* CAPABILITY IMAP4rev1\r\n")
            elif commande.startswith((b"LOGIN ", b"SELECT ")):
                pass
            elif commande.startswith(b"UID SEARCH "):
                commandes.append(commande)
                if refus and b"CHARSET UTF-8" in commande:
                    connexion.sendall(etiquette + b" " + refus + b" [BADCHARSET (US-ASCII)] refus fictif\r\n")
                    continue
                _, charset, criteres = commande.split(b" ", 4)[2:]
                texte = criteres.decode(charset.decode("ascii"))
                correspond = texte == "ALL" or any(
                    f'SUBJECT "{terme}"' in texte for terme in ("rivière", "tude")
                )
                connexion.sendall(b"* SEARCH" + (b" 1" if correspond else b"") + b"\r\n")
            elif commande.startswith(b"UID FETCH "):
                commandes.append(commande)
                assert commande.startswith(b"UID FETCH 1 (BODY.PEEK[HEADER]")
                taille = str(len(ENTETE)).encode("ascii")
                connexion.sendall(b"* 1 FETCH (UID 1 FLAGS () BODY[HEADER] {" + taille + b"}\r\n" + ENTETE + b")\r\n")
            elif commande == b"LOGOUT":
                connexion.sendall(b"* BYE Fin\r\n" + etiquette + b" OK LOGOUT\r\n")
                return
            else:
                raise AssertionError(f"Commande inattendue : {commande!r}")
            connexion.sendall(etiquette + b" OK Termine\r\n")


@contextmanager
def boite_imap_fictive(refus=None):
    """Une paire de sockets locale, sans port ni changement du TLS produit."""
    postes = []
    commandes = []

    def ouvrir(client, host="", port=993, timeout=None):
        assert host == "imap.example.invalid"
        assert not postes, "une seule connexion IMAP est attendue"
        ici, serveur = socket.socketpair()
        postes.extend((ici, serveur))
        ici.settimeout(3)
        serveur.settimeout(3)
        client.sock = ici
        client.file = ici.makefile("rb")
        travaux.append(executeur.submit(_dialogue_imap, serveur, commandes, refus))

    travaux = []
    with ThreadPoolExecutor(max_workers=1) as executeur, pytest.MonkeyPatch.context() as patch:
        patch.setattr(IMAP4_SSL, "open", ouvrir)
        try:
            yield commandes
        finally:
            for poste in postes:
                poste.close()
            for travail in travaux:
                travail.result()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("terme", "refus", "charset"),
    [("rivière", None, "UTF-8"), ("rivière", b"NO", "UTF-8"), ("rivière", b"BAD", "UTF-8"),
     ("tude", None, "US-ASCII"), (None, None, "US-ASCII")],
    ids=["accent", "refus-no", "refus-bad", "ascii", "liste"],
)
async def test_read_emails_recherche_avec_le_charset_voulu(
    db_session, monkeypatch, record_property, terme, refus, charset,
):
    fournisseur = ImapSmtpProvider("lecteur@example.invalid", "fictif", "imap.example.invalid")
    monkeypatch.setattr(workspace_tools, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    erreur = None
    with boite_imap_fictive(refus) as commandes:
        try:
            resultat = await workspace_tools.execute_workspace_tool(
                "read_emails", {"query": terme, "unread_only": terme is not None}, db_session,
            )
        except ErreurPourEcran as exc:
            erreur = exc
            resultat = str(exc)
    record_property("recherches_recues", sum(c.startswith(b"UID SEARCH ") for c in commandes))
    record_property("retour_outil", resultat)

    if refus:
        assert "Essaie un terme sans accent ou affiche les messages récents." in resultat
        assert "refus fictif" not in resultat
        assert erreur is not None
        assert len(commandes) == 1
    else:
        assert SUJET in resultat
        assert erreur is None
        assert len(commandes) == 2
    debut, critere = commandes[0].split(b" ", 4)[3:]
    assert debut.decode("ascii") == charset
    if terme:
        texte = critere.decode(charset)
        assert f'BODY "{terme}"' in texte and f'SUBJECT "{terme}"' in texte and "UNSEEN" in texte
    else:
        assert critere == b"ALL"
