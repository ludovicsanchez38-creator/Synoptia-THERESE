"""0.93 : Orange, La Poste et SFR se branchent avec l'adresse et le mot de passe.

La Poste : son aide donne « prenom.nom » pour identifiant sur une page et
l'adresse entière sur une autre. THÉRÈSE essaie l'adresse, puis le nom seul,
garde celui qui passe et s'en sert ensuite pour lire comme pour envoyer.
Orange : un refus dit où regarder. Serveurs doublés, aucun réseau."""

from types import SimpleNamespace

import aiosmtplib
import pytest
from app.models.entities import EmailAccount
from app.routers.email import _provider_imap
from app.services.email import imap_smtp_provider as module
from app.services.email.base_provider import SendEmailRequest
from app.services.email.imap_smtp_provider import ImapSmtpProvider
from imap_tools.errors import MailboxLoginError
from sqlmodel import select

pytestmark = pytest.mark.imap_reel


@pytest.fixture
def serveurs(monkeypatch):
    """Deux serveurs qui n'acceptent que les identifiants de `connus`."""
    etat = SimpleNamespace(connus=set(), essais=[], panne=None)

    class Boite:
        def login(self, identifiant, _mot_de_passe, initial_folder=None):
            etat.essais.append(("imap", identifiant))
            if etat.panne:
                raise etat.panne
            if identifiant not in etat.connus:
                raise MailboxLoginError(("NO", [b"[AUTHENTICATIONFAILED] Authentication failed"]), "OK")
            return self

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    class Envoi:
        def __init__(self, **_):
            pass

        async def connect(self):
            return None

        async def login(self, identifiant, _mot_de_passe):
            etat.essais.append(("smtp", identifiant))
            if identifiant not in etat.connus:
                raise aiosmtplib.SMTPAuthenticationError(535, "5.7.8 refuse")

        async def quit(self):
            return None

    monkeypatch.setattr(ImapSmtpProvider, "_create_mailbox", lambda _self, timeout=0: Boite())
    monkeypatch.setattr(module.aiosmtplib, "SMTP", Envoi)
    return etat


def corps(adresse: str, serveur: str) -> dict:
    return {"email": adresse, "password": "secret-fictif", "imap_host": f"imap.{serveur}", "imap_port": 993,
            "smtp_host": f"smtp.{serveur}", "smtp_port": 465, "smtp_use_tls": False}


async def _comptes(session) -> list[EmailAccount]:
    return list((await session.execute(select(EmailAccount))).scalars().all())


async def test_la_poste_accepte_le_nom_seul_et_s_en_souvient(client, db_session, serveurs, monkeypatch):
    serveurs.connus = {"camille.durand"}
    reponse = await client.post("/api/email/auth/imap-setup", json=corps("camille.durand@laposte.net", "laposte.net"))
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["email"] == "camille.durand@laposte.net", "l'adresse montrée reste entière"
    assert serveurs.essais[:2] == [("imap", "camille.durand@laposte.net"), ("smtp", "camille.durand@laposte.net")]
    compte, = await _comptes(db_session)
    assert compte.imap_username == "camille.durand"

    monkeypatch.setattr("app.routers.email.decrypt_value", lambda _valeur: "secret-fictif")
    serveurs.essais.clear()
    _provider_imap(compte)._connect_mailbox()
    assert serveurs.essais == [("imap", "camille.durand")], "la lecture reprend l'identifiant retenu"


async def test_la_poste_garde_l_adresse_quand_elle_suffit(client, db_session, serveurs):
    serveurs.connus = {"camille@laposte.net"}
    reponse = await client.post("/api/email/auth/imap-setup", json=corps("camille@laposte.net", "laposte.net"))
    assert reponse.status_code == 200, reponse.text
    assert {identifiant for _, identifiant in serveurs.essais} == {"camille@laposte.net"}
    assert (await _comptes(db_session))[0].imap_username == "camille@laposte.net"


async def test_l_envoi_reprend_aussi_l_identifiant_retenu(serveurs, monkeypatch):
    envois = []

    async def envoyer(_message, **options):
        envois.append(options["username"])

    monkeypatch.setattr(module.aiosmtplib, "send", envoyer)
    fournisseur = ImapSmtpProvider("camille@laposte.net", "secret-fictif", "imap.laposte.net", identifiant="camille")
    serveurs.connus = {"camille"}
    await fournisseur.send_message(SendEmailRequest(to=["a@exemple.fr"], subject="Essai", body="Bonjour"))
    assert envois == ["camille"]


@pytest.mark.parametrize(("adresse", "serveur", "dit"), [
    ("camille@laposte.net", "laposte.net", False), ("atelier@orange.fr", "orange.fr", True),
    ("atelier@wanadoo.fr", "orange.fr", True), ("atelier@sfr.fr", "sfr.fr", False),
])
async def test_un_refus_reste_un_refus_et_orange_dit_ou_regarder(client, db_session, serveurs, adresse, serveur, dit):
    reponse = await client.post("/api/email/auth/test-connection", json=corps(adresse, serveur))
    verdict = reponse.json()
    assert set(verdict) == {"success", "imap_ok", "smtp_ok", "message"} and not verdict["success"]
    assert "identifiants refusés" in verdict["message"]
    assert ("Protocoles POP ou IMAP" in verdict["message"]) is dit
    essayes = [identifiant for service, identifiant in serveurs.essais if service == "imap"]
    assert essayes == ([adresse, "camille"] if serveur == "laposte.net" else [adresse])
    refus = await client.post("/api/email/auth/imap-setup", json=corps(adresse, serveur))
    assert refus.status_code == 400 and await _comptes(db_session) == []


async def test_une_panne_de_reseau_n_essaie_pas_un_autre_identifiant(client, serveurs):
    serveurs.panne = ConnectionRefusedError("Connection refused")
    serveurs.connus = {"camille@laposte.net"}
    verdict = (await client.post("/api/email/auth/test-connection", json=corps("camille@laposte.net", "laposte.net"))).json()
    assert "connexion refusée" in verdict["message"]
    assert {identifiant for _, identifiant in serveurs.essais} == {"camille@laposte.net"}
