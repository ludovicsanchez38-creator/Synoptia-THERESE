"""j-factures-002. Le PDF de la carte est le seul qui puisse quitter le poste."""

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, EmailAccount, Invoice
from app.models.schemas import CreateInvoiceRequest, UpdateInvoiceRequest
from app.routers import invoices
from app.services import workspace_tools as wt
from app.services.tool_capabilities import capacites_outils
from app.services.tool_selection import domaines_demandes
from app.services.user_profile import UserProfile
from pypdf import PdfReader

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_corriger_brouillon import BOIS, POSE, lire

MOI = "atelier@exemple.test"
CLIENT = "zoe@exemple.test"
MESSAGE = {"to": "client", "subject": "Pose et fournitures", "body": "Bonjour, voici votre document en pièce jointe."}


@pytest.fixture
async def boite(client, monkeypatch, tmp_path):
    await ranger(EmailAccount(id="atelier", email=MOI, provider="imap", imap_host="i.test",
                              imap_password="fictif", smtp_host="s.test"))
    boite = SimpleNamespace(send_message=AsyncMock(return_value="recu-fictif"),
                            lire_en_tetes_suivi=AsyncMock(return_value=([], [], None)))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(boite, None)))
    monkeypatch.setattr(wt, "_constater_l_envoi", AsyncMock(return_value=". Copie retrouvée"))
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    monkeypatch.setattr(invoices, "get_cached_profile", lambda: UserProfile(
        name="Ada Fictive", legal_form="EI", address="1 rue des Essais", siret="73282932000074"))
    return boite


async def creer(genre="facture", adresse=CLIENT):
    (fiche,) = await ranger(Contact(first_name="Zoé", last_name="Vidal", address="2 rue des Essais", email=adresse))
    async with get_session_context() as session:
        return await invoices.create_invoice(CreateInvoiceRequest(
            document_type=genre, contact_id=fiche, lines=[POSE, BOIS]), session)


async def proposer(client, monkeypatch, piece, **options):
    mail = {**MESSAGE, "piece_facturation": piece.invoice_number, **options}
    demande = "Envoie-lui le devis" if piece.document_type == "devis" else "Envoie la facture à Zoé"
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("send_email", mail)), flux_texte("Vérifie le mail et le PDF.")])
    assert set(cartes) == {"send_email"}
    fil, carte = cartes["send_email"]["conversation_id"], cartes["send_email"]["confirmation"]
    assert carte["arguments"]["to"] == CLIENT
    assert "PROV-" not in str(carte) and "_pdf_confirme" not in str(carte)
    assert all("%PDF" not in str(appel) and "_pdf_confirme" not in str(appel) for appel in appels)
    retour = await client.get(f"/api/chat/conversations/{fil}/confirmations")
    assert [c["arguments"] for c in retour.json()["confirmations"]] == [carte["arguments"]]
    return fil, carte


def url(fil, carte):
    return f"/api/chat/conversations/{fil}/confirmations/{carte['confirmation_id']}/pdf"


async def accord(client, fil, carte, oui=True):
    return await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "approved": oui, "conversation_id": fil})


def test_la_demande_garde_les_deux_outils_et_le_guidage():
    assert {"courrier", "factures"} <= domaines_demandes([SimpleNamespace(role="user", content="Envoie-lui le devis")])
    assert "piece_facturation" in wt.SEND_EMAIL_TOOL["function"]["parameters"]["properties"]
    assert "piece_facturation" in capacites_outils(["search_invoices", "send_email"])


@pytest.mark.parametrize("genre", ["devis", "facture"])
async def test_unique_carte_du_pdf_a_l_envoi(client, boite, monkeypatch, tmp_path, genre):
    piece = await creer(genre)
    fil, carte = await proposer(client, monkeypatch, piece)
    args = carte["arguments"]
    assert args["_confirmation_destination"]["account"] == MOI
    assert args["subject"] == MESSAGE["subject"] and "Bonjour" in args["body"]
    vue = args["_piece_ecran"]
    assert vue["emission"] is True and "Vidal" in vue["client"] and "460,00" in vue["montant"]
    assert (await client.get(url("autre", carte))).status_code == 404
    apercu = await client.get(url(fil, carte))
    assert apercu.headers["content-type"] == "application/pdf"
    texte = " ".join(PdfReader(BytesIO(apercu.content)).pages[0].extract_text().split())
    assert all(s in texte for s in ("Vidal", "460,00", "Pose", "Bois", vue["nom"][:-4]))
    assert "brouillon" not in texte.lower() and "PROV-" not in texte
    assert (await lire(piece.id)).status == "draft" and not list(tmp_path.glob("*.pdf"))
    boite.send_message.assert_not_called()

    async def transport(requete):
        assert (await lire(piece.id)).status == "sent"
        return "recu-fictif"

    boite.send_message.side_effect = transport
    reponse = await accord(client, fil, carte)
    assert reponse.status_code == 200 and vue["nom"] in reponse.json()["result"]
    boite.send_message.assert_awaited_once()
    mail = boite.send_message.await_args.args[0]
    assert mail.to == [CLIENT] and mail.body == args["body"]
    assert mail.attachments == [(vue["nom"], apercu.content, "application/pdf")]
    emise = await lire(piece.id)
    assert emise.status == "sent" and vue["nom"] == emise.invoice_number + ".pdf"
    if genre == "facture":
        assert (tmp_path / vue["nom"]).read_bytes() == apercu.content
    assert (await client.get(url(fil, carte))).status_code == 404
    assert (await accord(client, fil, carte)).status_code == 404
    boite.send_message.assert_awaited_once()


async def test_annuler_ne_prend_aucun_numero(client, boite, monkeypatch, tmp_path):
    piece = await creer()
    fil, carte = await proposer(client, monkeypatch, piece)
    assert (await accord(client, fil, carte, False)).json()["status"] == "cancelled"
    assert (await lire(piece.id)).invoice_number == piece.invoice_number
    assert not list(tmp_path.glob("*.pdf"))
    boite.send_message.assert_not_called()


async def test_aucun_mail_nu_si_le_modele_oublie_la_piece(client, boite, monkeypatch):
    _, cartes, _ = await _jouer(client, monkeypatch, "Envoie-lui le devis", [
        outils(("send_email", {**MESSAGE, "to": CLIENT})), flux_texte("Quel devis ?")])
    assert not cartes
    boite.send_message.assert_not_called()


async def emettre(piece):
    async with get_session_context() as session:
        return await invoices.update_invoice(piece.id, UpdateInvoiceRequest(status="sent"), session)


@pytest.mark.parametrize("changement", ["montant", "numero", "profil", "client", "compte", "fichier"])
async def test_tout_changement_avant_le_clic_arrete_les_deux_gestes(client, boite, monkeypatch, tmp_path, changement):
    piece = await creer()
    fil, carte = await proposer(client, monkeypatch, piece)
    if changement == "numero":
        autre = await emettre(await creer())
        assert carte["arguments"]["_piece_ecran"]["nom"] == autre.invoice_number + ".pdf"
    elif changement == "profil":
        monkeypatch.setattr(invoices, "get_cached_profile", lambda: UserProfile(
            name="Autre Société", legal_form="EI", address="1 place Neuve", siret="73282932000074"))
    elif changement == "fichier":
        (tmp_path / carte["arguments"]["_piece_ecran"]["nom"]).write_bytes(b"fichier inconnu")
    else:
        async with get_session_context() as session:
            if changement == "montant":
                await invoices.update_invoice(piece.id, UpdateInvoiceRequest(lines=[BOIS]), session)
            else:
                fiche = (await session.get(Contact, piece.contact_id) if changement == "client" else
                         await session.get(EmailAccount, "atelier"))
                fiche.email = "autre@exemple.test"
    rendu = (await accord(client, fil, carte)).json()["result"]
    assert "Aucun mail envoyé" in rendu and "Pièce émise" not in rendu
    assert (await lire(piece.id)).status == "draft"
    assert (await lire(piece.id)).invoice_number == piece.invoice_number
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("incident", ["refus", "sans_accuse", "delai"])
async def test_un_echec_de_transport_ne_defait_pas_l_emission(client, boite, monkeypatch, incident):
    piece = await creer()
    fil, carte = await proposer(client, monkeypatch, piece)
    if incident == "refus":
        boite.send_message.side_effect = RuntimeError("authentication")
    elif incident == "delai":
        boite.send_message.side_effect = TimeoutError()
    else:
        boite.send_message.return_value = None
    retour = (await accord(client, fil, carte)).json()["result"]
    emise = await lire(piece.id)
    assert emise.status == "sent" and emise.invoice_number in retour and "émise" in retour
    assert emise.sent_at is None and emise.envoi_non_confirme
    assert "E-mail envoyé" not in retour
    assert "vérifie" in retour.lower()
    boite.send_message.assert_awaited_once()


async def test_un_renvoi_garde_le_numero_et_l_archive_meme_si_le_profil_change(client, boite, monkeypatch, tmp_path):
    piece = await emettre(await creer())
    async with get_session_context() as session:
        await invoices.generate_invoice_pdf(piece.id, session)
    original = (tmp_path / (piece.invoice_number + ".pdf")).read_bytes()
    monkeypatch.setattr(invoices, "get_cached_profile", lambda: UserProfile(name="Nouveau nom"))
    fil, carte = await proposer(client, monkeypatch, piece)
    assert carte["arguments"]["_piece_ecran"]["emission"] is False
    assert (await client.get(url(fil, carte))).content == original
    assert "E-mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    assert boite.send_message.await_args.args[0].attachments[0][1] == original
    assert (await lire(piece.id)).invoice_number == piece.invoice_number


async def test_une_archive_remplacee_avant_le_clic_ne_part_pas(client, boite, monkeypatch, tmp_path):
    piece = await emettre(await creer())
    async with get_session_context() as session:
        await invoices.generate_invoice_pdf(piece.id, session)
    fil, carte = await proposer(client, monkeypatch, piece)
    (tmp_path / (piece.invoice_number + ".pdf")).write_bytes(b"document remplace")
    assert "Aucun mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("arguments", [
    {"piece_facturation": "../facture.pdf"}, {"attachments": ["document.pdf"]},
    {"_pdf_confirme": {"nom": "devis.pdf"}}, {"piece_facturation": "DEV-2026-0"},
    {"piece_facturation": "ce_brouillon"},
])
async def test_le_modele_ne_peut_pas_imposer_un_fichier(client, boite, monkeypatch, arguments):
    await creer("devis")
    _, cartes, _ = await _jouer(client, monkeypatch, "Envoie-lui le devis", [
        outils(("send_email", {**MESSAGE, "to": CLIENT, **arguments})), flux_texte("Quelle référence ?")])
    assert not cartes
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("canal", ["imap", "gmail", "outlook"])
async def test_le_pdf_de_la_carte_arrive_a_l_identique_au_transport(client, boite, monkeypatch, canal):
    import base64
    from email import message_from_bytes

    from app.services.email.gmail_provider import GmailProvider
    from app.services.email.imap_smtp_provider import ImapSmtpProvider
    from app.services.email.microsoft_provider import MicrosoftEmailProvider

    piece = await creer()
    fil, carte = await proposer(client, monkeypatch, piece)
    nom = carte["arguments"]["_piece_ecran"]["nom"]
    pdf = (await client.get(url(fil, carte))).content
    if canal == "imap":
        fournisseur = ImapSmtpProvider(MOI, "fictif", "i.test", smtp_host="s.test")
        fournisseur.resolve_folder_for_label = AsyncMock(return_value=None)
        smtp = AsyncMock()
        monkeypatch.setattr("aiosmtplib.send", smtp)
    elif canal == "gmail":
        fournisseur = GmailProvider("fictif")
        requete = AsyncMock(return_value={"id": "message"})
        fournisseur._service._request = requete
    else:
        fournisseur = MicrosoftEmailProvider("fictif", "atelier")
        graph = SimpleNamespace(objet=AsyncMock(side_effect=[{"id": "lettre"}, {"id": "piece"}]), requete=AsyncMock())
        fournisseur._graph = graph
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    assert "E-mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    if canal == "outlook":
        creation, depot = graph.objet.await_args_list
        assert creation.kwargs["corps"]["toRecipients"][0]["emailAddress"]["address"] == CLIENT
        assert depot.args == ("POST", "/me/messages/lettre/attachments")
        contenu = depot.kwargs["corps"]
        assert (contenu["name"], contenu["contentType"]) == (nom, "application/pdf")
        assert base64.b64decode(contenu["contentBytes"]) == pdf
        graph.requete.assert_awaited_once_with("POST", "/me/messages/lettre/send", envoi=True)
    else:
        if canal == "gmail":
            assert requete.await_args.args == ("POST", "users/me/messages/send")
            message = message_from_bytes(base64.urlsafe_b64decode(requete.await_args.kwargs["json_data"]["raw"]))
        else:
            assert smtp.await_args.kwargs["recipients"] == [CLIENT]
            message = smtp.await_args.args[0]
        assert message["To"] == CLIENT
        jointes = [(p.get_filename(), p.get_content_type(), p.get_payload(decode=True)) for p in message.walk() if p.get_filename()]
        assert jointes == [(nom, "application/pdf", pdf)]


@pytest.mark.parametrize(("demande", "options"), [
    ("Envoie le devis à Zoé", {}),
    ("Envoie la facture à secretariat@exemple.test", {}),
    ("Envoie la facture", {"body": "Votre facture de 99 € TTC"}),
    ("Envoie la facture FACT-2030-987", {}),
    ("Envoie la facture", {"subject": "Nos tarifs\nCc: client@exemple.test"}),
    ("Envoie la facture", {"cc": "client@exemple.test\nBcc: autre@exemple.test"}),
    ("Envoie la facture", {"to": "un-autre-client@exemple.test"}),
    ("Envoie la facture", {"body": "Votre facture FACT-2030-998"}),
    ("Envoie la facture", {"subject": "  "}),
    ("Envoie la facture", {"body": ""}),
])
async def test_aucun_accord_sur_le_mauvais_document_ou_un_mail_invalide(client, boite, monkeypatch, demande, options):
    piece = await creer()
    mail = {**MESSAGE, "piece_facturation": piece.invoice_number, **options}
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("send_email", mail)), flux_texte("Vérifie la référence et l’adresse.")])
    assert not cartes
    assert (await lire(piece.id)).status == "draft"
    boite.send_message.assert_not_called()


async def test_le_pdf_ne_depasse_pas_le_dossier_meme_a_la_reouverture(client, boite, monkeypatch):
    from app.models.entities import Conversation, Project

    piece = await creer()
    autre = await creer("devis")
    fil, carte = await proposer(client, monkeypatch, piece)
    (projet,) = await ranger(Project(name="Autre chantier", contact_id=autre.contact_id))
    async with get_session_context() as session:
        conversation = await session.get(Conversation, fil)
        conversation.project_id = projet
        conversation.memory_scope = "project"
    assert (await client.get(url(fil, carte))).status_code == 404
    assert "Aucun mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    assert (await lire(piece.id)).status == "draft"
    boite.send_message.assert_not_called()


async def test_l_oubli_de_la_reference_se_rattrape_sans_deuxieme_carte(client, boite, monkeypatch):
    piece = await creer("devis")
    mail = {**MESSAGE, "piece_facturation": piece.invoice_number}
    _, cartes, _ = await _jouer(client, monkeypatch, "Envoie-lui le devis", [
        outils(("send_email", {"to": CLIENT, "subject": "Devis", "body": "Bonjour Zoé", "joindre_pdf": "devis"})),
        outils(("send_email", mail), ("send_email", mail.copy())), flux_texte("Confirme le mail.")])
    assert set(cartes) == {"send_email"}
    fil = cartes["send_email"]["conversation_id"]
    reprise = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert len(reprise) == 1
    assert reprise[0]["arguments"]["_piece_ecran"]["nom"] == piece.invoice_number + ".pdf"
    boite.send_message.assert_not_called()


async def test_preparer_un_simple_rappel_ne_joint_et_n_emet_rien(client, boite, monkeypatch):
    piece = await creer()
    _, cartes, _ = await _jouer(client, monkeypatch, "Envoie un rappel pour la facture à Zoé", [
        outils(("send_email", {"to": CLIENT, "subject": "Rappel", "body": "Bonjour Zoé"})), flux_texte("Vérifie.")])
    assert "_piece_ecran" not in cartes["send_email"]["confirmation"]["arguments"]
    assert (await lire(piece.id)).status == "draft"
    boite.send_message.assert_not_called()


async def test_la_piece_du_fil_apres_remise_ne_prend_pas_un_autre_devis(client, boite, monkeypatch):
    from app.services import changements
    from app.services.pdf_au_mail import preparer
    from app.services.tool_confirmations import register_pending

    from tests.test_093_changer_depuis_la_conversation import confirmer
    from tests.test_094_corriger_brouillon import remise

    autre = await creer("devis")
    creation = {"contact_id": autre.contact_id, "document_type": "devis", "lines": [POSE]}
    _, cartes, _ = await _jouer(client, monkeypatch, "Prépare le devis de pose, 2 h à 100 € HT, TVA 10 %", [
        outils(("create_invoice", creation)), flux_texte("Vérifie ton devis.")])
    fil = cartes["create_invoice"]["conversation_id"]
    assert "créé" in (await accord(client, fil, cartes["create_invoice"]["confirmation"])).json()["result"]
    async with get_session_context() as session:
        corriger = await changements.preparer({**remise(autre), "cible": "ce_brouillon"}, session, fil)
    assert (await confirmer(corriger))["success"]
    async with get_session_context() as session:
        mail = {**MESSAGE, "piece_facturation": "ce_brouillon", "_compte_ecran": "atelier",
                "_confirmation_destination": await wt.get_email_confirmation_destination(session, "atelier")}
        await preparer(mail, session, fil, "Envoie-lui le devis")
    carte = {"confirmation_id": register_pending("send_email", mail, fil)}
    assert "198,00" in mail["_piece_ecran"]["montant"]
    assert "E-mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    nom, contenu, _ = boite.send_message.await_args.args[0].attachments[0]
    assert nom != autre.invoice_number + ".pdf"
    assert "198,00" in PdfReader(BytesIO(contenu)).pages[0].extract_text()
    assert (await lire(autre.id)).status == "draft"


async def test_texte_du_pdf_sans_lecteur_integre(client, boite, monkeypatch):
    piece = await creer()
    fil, carte = await proposer(client, monkeypatch, piece)
    lecture = await client.get(url(fil, carte) + "?texte=true")
    assert lecture.headers["content-type"].startswith("text/plain")
    assert all(mot in lecture.text for mot in ("Zoé", "460,00", "Pose", "Bois"))
    assert lecture.headers["cache-control"] == "no-store"
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("genre", ["facture", "devis"])
async def test_seul_le_recu_date_le_premier_envoi_meme_apres_reprise(client, boite, monkeypatch, genre):
    from app.services import releve_facturation

    piece = await creer(genre)
    fil, carte = await proposer(client, monkeypatch, piece)
    avant = (await client.get(url(fil, carte))).content
    texte = PdfReader(BytesIO(avant)).pages[0].extract_text()
    assert "Émis" in texte and "Envoyé" not in texte
    boite.send_message.side_effect = TimeoutError()
    await accord(client, fil, carte)
    en_attente = await lire(piece.id)
    assert en_attente.sent_at is None and en_attente.envoi_non_confirme
    async with get_session_context() as session:
        facture = await session.get(Invoice, piece.id)
        await session.refresh(facture, ["lines"])
        ligne = releve_facturation.en_une_ligne(facture, None, detail=False)
    assert "envoi non confirmé" in ligne and "envoyé" not in ligne
    boite.send_message.side_effect = None
    fil, carte = await proposer(client, monkeypatch, en_attente)
    assert not carte["arguments"]["_piece_ecran"]["emission"]
    if genre == "facture":
        assert (await client.get(url(fil, carte))).content == avant
    assert "E-mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    acceptee = await lire(piece.id)
    assert acceptee.invoice_number == en_attente.invoice_number
    assert acceptee.sent_at and not acceptee.envoi_non_confirme
    fil, carte = await proposer(client, monkeypatch, acceptee)
    boite.send_message.side_effect = TimeoutError()
    await accord(client, fil, carte)
    conservee = await lire(piece.id)
    assert conservee.sent_at == acceptee.sent_at and not conservee.envoi_non_confirme


def test_la_migration_ne_change_pas_les_dates_connues(tmp_path):
    import sqlite3
    from contextlib import closing

    from app.models.database import ensure_invoice_legacy_columns

    base = tmp_path / "ancienne.db"
    with closing(sqlite3.connect(base)) as conn:
        conn.execute("CREATE TABLE invoices (id TEXT PRIMARY KEY, sent_at TIMESTAMP)")
        conn.execute("INSERT INTO invoices VALUES ('ancien', '2026-03-21')")
        conn.commit()
        assert "envoi_non_confirme" in ensure_invoice_legacy_columns(base)
        assert ensure_invoice_legacy_columns(base) == []
        assert conn.execute("SELECT sent_at, envoi_non_confirme FROM invoices").fetchall() == [("2026-03-21", 0)]


@pytest.mark.parametrize("demande,corps,options,attendue", [
    ("Peux-tu envoyer à Zoé la facture ?", "Bonjour Zoé", {"joindre_pdf": "facture"}, False),
    ("Écris à Zoé pour demander les plans.", "Merci de me les envoyer en pièce jointe.", {}, True),
    ("Envoie le devis", "Voici le détail.", {"joindre_pdf": "devis"}, False),
])
async def test_demander_une_piece_au_client_ou_lui_en_envoyer_une(client, boite, monkeypatch, demande, corps, options, attendue):
    # Le modèle indique le type demandé, mais oublie toujours la référence piece_facturation.
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("send_email", {"to": CLIENT, "subject": "Pose", "body": corps, **options})), flux_texte("Vérifie.")])
    assert ("send_email" in cartes) is attendue
    boite.send_message.assert_not_called()


async def test_montants_incoherents_ou_copie_invalide_aucune_carte(client, boite, monkeypatch):
    piece = await creer()
    mail = {**MESSAGE, "piece_facturation": piece.invoice_number}
    _, cartes, _ = await _jouer(client, monkeypatch, "Envoie la facture", [
        outils(("send_email", {**mail, "cc": "nom sans adresse"})), flux_texte("Vérifie la copie.")])
    assert not cartes
    async with get_session_context() as session:
        facture = await session.get(Invoice, piece.id)
        facture.total_ttc += 1
        await session.commit()
    _, cartes, _ = await _jouer(client, monkeypatch, "Envoie la facture", [
        outils(("send_email", mail)), flux_texte("Vérifie le montant.")])
    assert not cartes
    boite.send_message.assert_not_called()


async def test_le_recu_ne_devient_pas_un_refus_en_cas_de_panne_locale(client, boite, monkeypatch):
    from app.services import pdf_au_mail

    piece = await creer()
    fil, carte = await proposer(client, monkeypatch, piece)
    monkeypatch.setattr(pdf_au_mail, "noter_recu", AsyncMock(side_effect=RuntimeError("panne locale")))
    retour = (await accord(client, fil, carte)).json()["result"]
    assert "E-mail envoyé" in retour and "ne renvoie pas" in retour
    assert (await lire(piece.id)).envoi_non_confirme
    boite.send_message.assert_awaited_once()


def test_migration_de_la_093_identique_avec_alembic_et_au_demarrage(tmp_path):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine

    fichier = Path(__file__).parents[1] / "src/backend/alembic/versions/c094envoipdf.py"
    spec = importlib.util.spec_from_file_location("c094envoipdf", fichier)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    moteur = create_engine(f"sqlite:///{tmp_path / 'base.db'}")
    try:
        with moteur.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            conn.exec_driver_sql("CREATE TABLE invoices (id TEXT PRIMARY KEY, sent_at TIMESTAMP)")
            conn.exec_driver_sql("INSERT INTO invoices VALUES ('ancien', '2026-03-21')")
            migration.upgrade()
            migration.upgrade()
            assert conn.exec_driver_sql("SELECT sent_at, envoi_non_confirme FROM invoices").all() == [("2026-03-21", 0)]
            migration.downgrade()
            assert conn.exec_driver_sql("SELECT * FROM invoices").all() == [("ancien", "2026-03-21")]
            migration.upgrade()
            assert conn.exec_driver_sql("SELECT envoi_non_confirme FROM invoices").scalar() == 0
    finally:
        moteur.dispose()


@pytest.mark.parametrize("demande", [
    "Transmets-lui ce devis", "Expédie la facture", "Joins le devis à mon message", "Envoie-lui le devis",
])
def test_la_piece_garde_le_courrier_et_la_facturation(demande):
    assert {"courrier", "factures"} <= domaines_demandes([SimpleNamespace(role="user", content=demande)])


async def test_un_rendu_invalide_ne_pose_pas_de_carte(client, boite, monkeypatch):
    from app.services.invoice_pdf import InvoicePDFGenerator

    piece = await creer()
    monkeypatch.setattr(InvoicePDFGenerator, "composer_pdf", lambda *args: b"page introuvable")
    _, cartes, _ = await _jouer(client, monkeypatch, "Envoie la facture", [
        outils(("send_email", {**MESSAGE, "piece_facturation": piece.invoice_number})), flux_texte("Vérifie le PDF.")])
    assert not cartes
    assert (await lire(piece.id)).status == "draft"
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("genre", ["facture", "devis"])
async def test_le_suivi_du_client_ne_presume_pas_la_reception(client, boite, monkeypatch, genre):
    import json

    from app.services.memory_tools import execute_read_contact

    piece = await creer(genre)
    fil, carte = await proposer(client, monkeypatch, piece)
    boite.send_message.side_effect = TimeoutError()
    await accord(client, fil, carte)
    async with get_session_context() as session:
        fiche = json.loads(await execute_read_contact({"query": "Vidal"}, session, scope="global"))
    etat = fiche["contacts"][0]["realisations"]["devis_et_factures"][0]["statut"]
    assert "envoi non confirmé" in etat and "envoyé" not in etat
