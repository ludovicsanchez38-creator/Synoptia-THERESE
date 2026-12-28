"""À qui part vraiment un mail : adresses collées, copies, refus du serveur, adresse de réponse, copie lente.

Relecture du 28/12/2026. « Écris à Karim Benali <karim@…> » avait sa carte, refusée au clic. Une adresse
refusée par le serveur s'annonçait « envoyée ». La réponse à une demande du site partait au robot du site.
"""

import asyncio
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock

import aiosmtplib
import pytest
from app.services import adresses_du_mail
from app.services import workspace_tools as wt
from app.services.email import imap_smtp_provider
from app.services.email.base_provider import EmailMessageDTO

from tests import test_094_pdf_au_mail as pdf
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils

boite = pdf.boite
CORPS = "Bonjour, je passe mardi à 9 h.\n\nBonne journée,\nZoé"


async def carte_du_mail(client, monkeypatch, demande, **champs):
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("send_email", {"subject": "Mardi", "body": CORPS, **champs})), flux_texte("Vérifie la carte.")])
    retours = [m["content"] for a in appels[1:] for m in a["messages"] if m.get("role") == "tool"]
    return cartes.get("send_email"), retours


async def accepter(client, carte):
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation"]["confirmation_id"], "approved": True, "conversation_id": carte["conversation_id"],
        "accord_adresses_visibles": True})
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["result"]


@pytest.mark.parametrize(("colle", "attendues"), [
    ("karim@exemple.test", ["karim@exemple.test"]), (" Karim@Exemple.test. ", ["Karim@Exemple.test"]),
    ("Karim Benali <karim@exemple.test>", ["karim@exemple.test"]), ("Benali, Karim <karim@exemple.test>", ["karim@exemple.test"]),
    ('"Benali, Karim" <karim@exemple.test>; Léa Roy <lea@exemple.test>', ["karim@exemple.test", "lea@exemple.test"]),
    (["Karim <karim@exemple.test>", "lea@exemple.test"], ["karim@exemple.test", "lea@exemple.test"]),
    ("karim@exemple.test et lea@exemple.test", ["karim@exemple.test", "lea@exemple.test"]),
    ("karim@exemple.test, KARIM@exemple.test", ["karim@exemple.test"]), ("mailto:karim@exemple.test", ["karim@exemple.test"]),
    ("s.o'connor+devis@mon-site.exemple.test", ["s.o'connor+devis@mon-site.exemple.test"]), ("'karim@exemple.test'", ["karim@exemple.test"]),
    ("Seán O'Connor <s.o'connor@exemple.test>", ["s.o'connor@exemple.test"]), ("« karim@exemple.test »", ["karim@exemple.test"]),
])
def test_ce_qu_un_logiciel_de_courrier_copie(colle, attendues):
    assert adresses_du_mail.lire(colle) == (attendues, None)


def test_une_adresse_ne_se_coupe_jamais_en_silence():
    """Toute adresse que la fiche d'un contact accepte ressort entière. Tirées au hasard, graine 94."""
    import random

    from app.models.schemas import adresse_unique_valide

    tirage = random.Random(94)
    permis = "abcdefghijklmnopqrstuvwxyzABCXYZ0123456789.!#$%&'*+/=?^_`{|}~-éàüñ"
    essayees = 0
    for _ in range(5000):
        locale = "".join(tirage.choice(permis) for _ in range(tirage.randrange(1, 14)))
        adresse = f"{locale}@{tirage.choice(['exemple.test', 'mon-site.co.test', 'écurie.test'])}"
        if not adresse_unique_valide(adresse) or locale[0] in "'" or locale.endswith("'"):
            continue
        essayees += 1
        assert adresses_du_mail.lire(adresse) == ([adresse], None)
        assert adresses_du_mail.lire(f"Nom, Prénom <{adresse}>; autre@exemple.test") == ([adresse, "autre@exemple.test"], None)
    assert essayees > 4000


@pytest.mark.parametrize("colle", ["Paul", "Paul, karim@exemple.test", "paul@exemple", ["karim@exemple.test", "Paul"], "a@exemple.test\nBcc: b@exemple.test"])
def test_un_nom_sans_adresse_se_dit(colle):
    assert adresses_du_mail.lire(colle)[1]


@pytest.mark.parametrize("champs", [
    {"to": "Karim Benali <karim@exemple.test>"}, {"to": "Benali, Karim <karim@exemple.test>"}, {"to": ["Karim Benali <karim@exemple.test>"]},
    {"to": "karim@exemple.test", "cc": "Paul Roy <paul@exemple.test>; lea@exemple.test"}, {"to": "karim@exemple.test", "cc": ["paul@exemple.test", "lea@exemple.test"]},
    {"to": "karim@exemple.test", "cc": "karim@exemple.test, paul@exemple.test, lea@exemple.test"},
])
async def test_la_carte_affichee_part_a_ces_adresses(client, boite, monkeypatch, champs):
    carte, _ = await carte_du_mail(client, monkeypatch, "Écris à Karim que je passe mardi", **champs)
    vue = carte["confirmation"]["arguments"]
    assert vue["to"] == "karim@exemple.test"
    recu = await accepter(client, carte)
    envoi = boite.send_message.await_args.args[0]
    assert envoi.to == ["karim@exemple.test"]
    if "cc" in champs:
        assert vue["cc"] == "paul@exemple.test, lea@exemple.test"
        assert envoi.cc == ["paul@exemple.test", "lea@exemple.test"] and "copie à paul@exemple.test" in recu


@pytest.mark.parametrize("champs", [
    {"to": "Paul"}, {"to": ""}, {}, {"to": "karim@exemple.test", "cc": "Paul"}, {"to": "karim@exemple.test, Paul"},
])
async def test_pas_de_carte_vouee_au_refus(client, boite, monkeypatch, champs):
    carte, retours = await carte_du_mail(client, monkeypatch, "Écris à Paul que je passe mardi", **champs)
    assert carte is None and "adresse" in retours[0] and "Aucune carte" in retours[0]


HIER, DEMAIN = date.today() - timedelta(days=1), date.today() + timedelta(days=1)


@pytest.mark.parametrize(("champs", "motif"), [
    ({"subject": ""}, "l’objet"), ({"subject": None}, "l’objet"), ({"body": "  "}, "le texte"),
    ({"prevenir_sans_reponse_le": HIER.isoformat()}, "à partir de demain"), ({"prevenir_sans_reponse_le": "vendredi"}, "AAAA-MM-JJ"),
])
async def test_un_mail_incomplet_se_complete_avant_la_carte(client, boite, monkeypatch, champs, motif):
    carte, retours = await carte_du_mail(client, monkeypatch, "Écris à Karim", to="karim@exemple.test", **champs)
    assert carte is None and motif in retours[0] and "Aucune carte" in retours[0]


@pytest.mark.parametrize(("voulue", "rangee"), [(DEMAIN.strftime("%d/%m/%Y"), DEMAIN.isoformat()), (DEMAIN.isoformat(), DEMAIN.isoformat()), ("", None)])
async def test_la_date_de_surveillance_se_range(client, boite, monkeypatch, voulue, rangee):
    carte, _ = await carte_du_mail(client, monkeypatch, "Écris à Karim, préviens-moi sans réponse demain", to="karim@exemple.test", prevenir_sans_reponse_le=voulue)
    assert carte["confirmation"]["arguments"].get("prevenir_sans_reponse_le") == rangee


@pytest.fixture
def smtp(monkeypatch):
    """Le vrai envoi SMTP devant un serveur simulé, qui refuse un domaine inconnu."""
    vraie = imap_smtp_provider.ImapSmtpProvider(email_address="atelier@exemple.test", password="fictif", imap_host="localhost", smtp_host="localhost")
    partis = []

    async def envoi(_msg, *, recipients, **_):
        partis.append(recipients)
        return {a: aiosmtplib.SMTPResponse(550, "5.1.2 Domaine inconnu") for a in recipients if a.endswith("inconnu")}, "2.0.0 OK"

    monkeypatch.setattr(aiosmtplib, "send", envoi)
    monkeypatch.setattr(vraie, "resolve_folder_for_label", AsyncMock(return_value=None))
    monkeypatch.setattr(vraie, "lire_en_tetes_suivi", AsyncMock(return_value=([], [], None)))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(vraie, None)))
    vraie.partis = partis
    return vraie


@pytest.mark.parametrize("champs", [
    {"to": "karim@exemple.test, paul@exemple.inconnu"}, {"to": "karim@exemple.test", "cc": "paul@exemple.inconnu"},
])
async def test_une_adresse_refusee_ne_se_dit_pas_envoyee(client, boite, smtp, monkeypatch, champs):
    carte, _ = await carte_du_mail(client, monkeypatch, "Écris à Karim et à Paul", **champs)
    recu = await accepter(client, carte)
    assert smtp.partis == [["karim@exemple.test", "paul@exemple.inconnu"]]
    servis, _, refuses = recu.partition("mais le serveur a refusé")
    assert "karim@exemple.test" in servis and "inconnu" not in servis
    assert "paul@exemple.inconnu" in refuses and "rien reçu" in refuses and "ne renvoie pas" in refuses


async def test_la_facture_refusee_au_client_n_est_pas_marquee_envoyee(client, boite, smtp, monkeypatch):
    """Le client est refusé, la copie passe : la date d'envoi de la facture ne se pose pas."""
    from app.services import pdf_au_mail

    noter = AsyncMock()
    monkeypatch.setattr(pdf_au_mail, "noter_recu", noter)
    piece = await pdf.creer(adresse="zoe@exemple.inconnu")
    carte, _ = await carte_du_mail(client, monkeypatch, "Envoie la facture à Zoé, copie à compta@exemple.test", to="client",
                                   piece_facturation=piece.invoice_number, cc="compta@exemple.test")
    recu = await accepter(client, carte)
    assert "refusé zoe@exemple.inconnu" in recu
    noter.assert_not_awaited()


async def test_une_copie_lente_a_se_ranger_n_est_pas_un_echec(client, boite, smtp, monkeypatch):
    """Le serveur a pris le mail ; « Envoyés » ne répond pas. L'ancien message accusait la configuration, et le mail repartait."""
    monkeypatch.setattr(imap_smtp_provider, "DELAI_DU_RANGEMENT_S", 0.05)
    monkeypatch.setattr(smtp, "resolve_folder_for_label", lambda _nom: asyncio.sleep(5))
    carte, _ = await carte_du_mail(client, monkeypatch, "Écris à Karim", to="karim@exemple.test")
    recu = await accepter(client, carte)
    assert recu.startswith("E-mail envoyé à karim@exemple.test") and "Erreur" not in recu


async def test_un_envoi_sans_confirmation_ne_se_dit_pas_en_echec(client, boite, monkeypatch):
    monkeypatch.setattr(wt, "DELAI_D_ENVOI_S", 0.05)

    async def muet(_requete):
        await asyncio.sleep(5)

    boite.send_message.side_effect = muet
    carte, _ = await carte_du_mail(client, monkeypatch, "Écris à Karim", to="karim@exemple.test")
    recu = await accepter(client, carte)
    assert "peut-être parti" in recu and "configuration" not in recu


SITE, CLIENTE = "formulaire@monsite.test", "claire.vidal@clients.test"


def demande_du_site(**options):
    return EmailMessageDTO(**{
        "id": "7", "subject": "Nouvelle demande depuis votre site", "from_email": SITE, "from_name": "Formulaire de contact",
        "reply_to_emails": [CLIENTE], "to_emails": ["atelier@exemple.test"], "date": datetime.now(UTC) - timedelta(hours=3),
        "message_id": "<7@monsite.test>", "body_plain": "Nom : Claire Vidal\nMessage : un devis pour deux fenêtres ?", **options})


async def repondre(client, monkeypatch, boite, a, recu):
    boite.list_messages = AsyncMock(return_value=([recu], None))
    boite.get_message = AsyncMock(return_value=recu)
    boite.lire_en_tetes_suivi = AsyncMock(return_value=([recu], [], False))
    mail = outils(("send_email", {"to": a, "subject": "Re: Nouvelle demande depuis votre site", "body": "Bonjour Madame, je peux passer jeudi."}))
    appels, cartes, _ = await _jouer(client, monkeypatch, "Réponds à la demande arrivée par mon site", [
        outils(("read_emails", {"max_results": 5})), mail, flux_texte("Vérifie la carte.")])
    lecture = next(m["content"] for m in appels[1]["messages"] if m.get("role") == "tool")
    return lecture, cartes["send_email"]


async def test_la_demande_du_site_se_repond_a_la_cliente(client, boite, monkeypatch):
    lecture, carte = await repondre(client, monkeypatch, boite, CLIENTE, demande_du_site())
    assert f"demande de répondre à {CLIENTE}" in lecture
    assert not carte["confirmation"]["arguments"].get("a_savoir")
    await accepter(client, carte)
    envoi = boite.send_message.await_args.args[0]
    assert envoi.to == [CLIENTE] and envoi.in_reply_to == "<7@monsite.test>", "dans le fil de sa demande"


async def test_une_carte_vers_le_robot_du_site_le_dit(client, boite, monkeypatch):
    _, carte = await repondre(client, monkeypatch, boite, SITE, demande_du_site())
    assert CLIENTE in carte["confirmation"]["arguments"]["a_savoir"]


async def test_un_message_ordinaire_ne_gagne_aucune_mention(client, boite, monkeypatch):
    recu = demande_du_site(from_email=CLIENTE, from_name="Claire Vidal", reply_to_emails=[CLIENTE.upper()])
    lecture, carte = await repondre(client, monkeypatch, boite, CLIENTE, recu)
    assert "demande de répondre" not in lecture and not carte["confirmation"]["arguments"].get("a_savoir")


@pytest.mark.parametrize("ailleurs", ["atelier@exemple.test", "contact@mon-atelier.test", "no-reply@monsite.test", "ne_pas_repondre@monsite.test"])
async def test_jamais_a_soi_meme_ni_a_un_robot(client, boite, monkeypatch, ailleurs):
    """« De : Clara, Répondre à : atelier@… » : la carte, juste, disait à l'artisan de s'écrire à lui-même."""
    monkeypatch.setattr(adresses_du_mail, "MIENNES", ContextVar("essai", default=frozenset({"contact@mon-atelier.test"})))
    recu = demande_du_site(from_email=CLIENTE, from_name="Claire Vidal", reply_to_emails=[ailleurs])
    lecture, carte = await repondre(client, monkeypatch, boite, CLIENTE, recu)
    assert "demande de répondre" not in lecture and not carte["confirmation"]["arguments"].get("a_savoir")


async def test_ses_boites_se_lisent_dans_ses_comptes(client):
    from app.models.database import get_session_context
    from app.models.entities import EmailAccount
    from app.services.encryption import encrypt_value

    async with get_session_context() as session:
        session.add_all([EmailAccount(id=i, email=e, provider="imap", imap_host="imap.exemple.test", imap_password=encrypt_value("essai"))
                         for i, e in (("a", "Atelier@exemple.test"), ("b", "contact@exemple.test"))])
        await session.commit()
        await wt._get_email_provider(session, "a")
    assert adresses_du_mail.MIENNES.get() == {"atelier@exemple.test", "contact@exemple.test"}


async def test_l_ecran_mail_recoit_aussi_les_refus(client, boite, smtp, monkeypatch):
    """Le même envoi depuis la Rédaction : la réponse nomme l'adresse refusée, l'écran la montre."""
    from app.routers import email

    monkeypatch.setattr(email, "get_email_provider", lambda **_: smtp)
    monkeypatch.setattr(email, "decrypt_value", lambda valeur: valeur)
    for a, attendu in (["karim@exemple.test", "paul@exemple.inconnu"], ["paul@exemple.inconnu"]), (["karim@exemple.test"], None):
        reponse = await client.post("/api/email/messages?account_id=atelier", json={"to": a, "subject": "Mardi", "body": CORPS})
        assert reponse.status_code == 200, reponse.text
        assert reponse.json().get("refusees") == attendu


@pytest.mark.parametrize("vides", [
    {"cc": None}, {"cc": ""}, {"cc": []}, {"piece_facturation": ""}, {"piece_facturation": None}, {"portee_clients": None},
    {"cc": None, "piece_facturation": None, "portee_clients": "", "prevenir_sans_reponse_le": None},
])
async def test_un_champ_facultatif_vide_ne_perd_pas_la_carte(client, monkeypatch, boite, vides):
    """Certains modèles remplissent tous les champs, avec du vide là où il n'y a rien : le mail juste était refusé."""
    carte, retours = await carte_du_mail(client, monkeypatch, "Écris à karim@exemple.test que je passe mardi à 9 h", to="karim@exemple.test", **vides)
    assert carte, retours
    assert "E-mail envoyé" in await accepter(client, carte)
    envoi = boite.send_message.await_args.args[0]
    assert (envoi.to, envoi.cc, envoi.attachments) == (["karim@exemple.test"], [], [])
