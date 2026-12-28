"""0.94, relecture du 28/12. Une carte affichée s'exécute, dans l'ordre où la personne clique.

« Envoie les deux factures » : la seconde était refusée, la première ayant pris son numéro prévu. « Mets 10 % et
envoie-le » : le client recevait l'ancien prix. « Il m'a versé 120 €, relance-le pour le reste » : la bonne somme était
refusée au modèle. Une réponse coupée par la limite du jour perdait la carte du devis. Personnes et adresses inventées."""

from datetime import date, datetime, timedelta
from io import BytesIO

import app.routers.chat as chat
import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, Invoice
from app.models.schemas import CreateInvoiceRequest
from app.routers import invoices
from pypdf import PdfReader
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils, ranger
from tests.test_094_pdf_au_mail import accord, boite, emettre, lire, url  # noqa: F401
from tests.test_chat_tool_confirmation import _parse_chunks

ZOE, PAUL = "zoe@exemple.test", "paul@exemple.test"
POSE = {"description": "Pose", "quantity": 2, "unit_price_ht": 100, "tva_rate": 10}


async def client_de(prenom="Zoé", nom="Vidal", mail=ZOE):
    (identifiant,) = await ranger(Contact(first_name=prenom, last_name=nom, address="2 rue des Essais", email=mail))
    return identifiant


async def piece_de(contact, genre="facture", **options):
    async with get_session_context() as session:
        return await invoices.create_invoice(CreateInvoiceRequest(
            document_type=genre, contact_id=contact, lines=[POSE], **options), session)


async def demander(client, monkeypatch, phrase, *flux):
    """La demande entière, avec les cartes dans l'ordre où l'écran les reçoit."""
    vus = []
    envoyer = client.post

    async def noter(chemin, **options):
        reponse = await envoyer(chemin, **options)
        if chemin == "/api/chat/send":
            vus.append(reponse.text)
        return reponse

    with monkeypatch.context() as m:
        m.setattr(client, "post", noter)
        appels, _, texte = await _jouer(client, m, phrase, [*flux, flux_texte("Vérifie les cartes.")])
    evenements = _parse_chunks(vus[-1].splitlines())
    fil = next(e["conversation_id"] for e in evenements if e.get("conversation_id"))
    return fil, [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"], texte, appels


def texte_du_pdf(contenu):
    return " ".join(PdfReader(BytesIO(contenu)).pages[0].extract_text().split())


def mail_de(piece, nom, **options):
    return ("send_email", {"to": "client", "piece_facturation": piece.invoice_number, "subject": "Votre document",
                           "body": f"Bonjour {nom},\n\nVotre document est en pièce jointe.\n\nAda Fictive", **options})


# --- Le numéro se fixe au clic -----------------------------------------------------------------------


@pytest.mark.parametrize("inverse", [False, True], ids=["dans l’ordre", "à rebours"])
async def test_deux_factures_a_envoyer_partent_toutes_les_deux(client, monkeypatch, boite, inverse):  # noqa: F811
    un, deux = await piece_de(await client_de()), await piece_de(await client_de("Paul", "Martin", PAUL))
    fil, cartes, _, _ = await demander(client, monkeypatch, "Envoie les deux factures en brouillon, à Zoé et à Paul", outils(
        mail_de(un, "Zoé"), mail_de(deux, "Paul")))
    assert [c["tool_name"] for c in cartes] == ["send_email"] * 2
    if inverse:
        cartes.reverse()
    recus = [(await accord(client, fil, cartes[0])).json()["result"]]
    apercu = texte_du_pdf((await client.get(url(fil, cartes[1]))).content)
    recus.append((await accord(client, fil, cartes[1])).json()["result"])
    annee = date.today().year
    for rang, recu in enumerate(recus, 1):
        assert f"FACT-{annee}-00{rang}.pdf" in recu and "220,00" in recu, recu
    assert f"FACT-{annee}-002" in apercu, "l'aperçu montre le numéro qui partira"
    envois = [a.args[0] for a in boite.send_message.await_args_list]
    assert len(envois) == 2 and {e.to[0] for e in envois} == {ZOE, PAUL}
    for rang, envoi in enumerate(envois, 1):
        nom, contenu, _ = envoi.attachments[0]
        assert nom == f"FACT-{annee}-00{rang}.pdf" and nom[:-4] in texte_du_pdf(contenu)
    assert {(await lire(p.id)).status for p in (un, deux)} == {"sent"}
    assert {(await lire(p.id)).invoice_number for p in (un, deux)} == {f"FACT-{annee}-001", f"FACT-{annee}-002"}


async def test_deux_factures_creees_puis_envoyees(client, monkeypatch, boite):  # noqa: F811
    zoe, paul = await client_de(), await client_de("Paul", "Martin", PAUL)

    def creer(qui):
        return ("create_invoice", {"document_type": "facture", "contact_id": qui, "preparer_envoi": True, "lines": [POSE]})
    fil, cartes, _, _ = await demander(client, monkeypatch, "Fais la facture de Zoé et celle de Paul, et envoie-les", outils(creer(zoe), creer(paul)))
    mails = []
    for carte in cartes:
        mails += (await accord(client, fil, carte)).json()["confirmations"]
    for mail in mails:
        assert "E-mail envoyé" in (await accord(client, fil, mail)).json()["result"]
    assert len(mails) == boite.send_message.await_count == 2


async def test_la_carte_de_la_veille_part_avec_la_date_du_jour(client, monkeypatch, boite):  # noqa: F811
    piece = await piece_de(await client_de())
    hier = datetime.combine(date.today() - timedelta(days=1), datetime.min.time())
    if hier.year != date.today().year:
        pytest.skip("Le premier numéro de l'année se choisit : voir l'essai suivant.")
    with monkeypatch.context() as m:
        m.setattr(invoices, "_date_demission", lambda instant=None: hier)
        fil, (carte,), _, _ = await demander(client, monkeypatch, "Envoie la facture à Zoé", outils(mail_de(piece, "Zoé")))
    assert "E-mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    assert date.today().strftime("%d/%m/%Y") in texte_du_pdf(boite.send_message.await_args.args[0].attachments[0][1])


async def test_le_premier_numero_de_l_annee_ne_se_prend_pas_sans_la_personne(client, monkeypatch, boite):  # noqa: F811
    piece = await piece_de(await client_de())
    fil, (carte,), _, _ = await demander(client, monkeypatch, "Envoie la facture à Zoé", outils(mail_de(piece, "Zoé")))
    suivante = f"FACT-{date.today().year + 1}-001"

    async def numero(*_a, **_k):
        return suivante
    monkeypatch.setattr(invoices, "_generate_invoice_number", numero)
    assert "Aucun mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    assert (await lire(piece.id)).status == "draft"
    boite.send_message.assert_not_called()


async def test_un_mail_qui_cite_le_numero_pris_ne_part_pas(client, monkeypatch, boite):  # noqa: F811
    piece = await piece_de(await client_de())
    prevu = f"FACT-{date.today().year}-001"
    fil, (carte,), _, _ = await demander(client, monkeypatch, "Envoie la facture à Zoé", outils(mail_de(piece, "Zoé", subject=f"Facture {prevu}")))
    await emettre(await piece_de(await client_de("Paul", "Martin", PAUL)))
    rendu = (await accord(client, fil, carte)).json()["result"]
    assert "cite un numéro" in rendu and "Aucun mail envoyé" in rendu
    assert (await lire(piece.id)).status == "draft"
    boite.send_message.assert_not_called()


# --- L'adresse que la personne vient de donner ---------------------------------------------------------


async def test_nouvelle_adresse_notee_puis_facture_envoyee(client, monkeypatch, boite):  # noqa: F811
    piece = await emettre(await piece_de(await client_de()))
    neuve = "zoe@nouvelle.test"
    fil, cartes, _, _ = await demander(client, monkeypatch, f"Zoé a changé d'adresse : {neuve}. Note-le et envoie-lui sa facture", outils(
        (OUTIL, {"quoi": "contact", "geste": "modifier", "cible": "Zoé Vidal", "email": neuve}), mail_de(piece, "Zoé", to=neuve)))
    assert [c["tool_name"] for c in cartes] == [OUTIL, "send_email"]
    assert "mise à jour" in (await accord(client, fil, cartes[0])).json()["result"]
    assert "E-mail envoyé" in (await accord(client, fil, cartes[1])).json()["result"]
    assert boite.send_message.await_args.args[0].to == [neuve]


# --- Une carte dite préparée se montre à toutes les sorties ----------------------------------------------


@pytest.mark.parametrize("quoi", ["devis", "remise"])
async def test_la_limite_du_jour_ne_perd_pas_la_carte_prete(client, monkeypatch, boite, quoi):  # noqa: F811
    zoe = await client_de()
    piece = await piece_de(zoe, "devis")
    action = {"devis": ("create_invoice", {"document_type": "devis", "contact_id": zoe, "lines": [{**POSE, "description": "Dépose"}]}),
              "remise": (OUTIL, {"quoi": "devis", "geste": "modifier", "cible": piece.invoice_number, "remise_pourcent": 10})}[quoi]
    vrai, controles = chat._controle_du_prompt, []

    def controler(*a, **k):
        controles.append(1)
        return vrai(*a, **k) if len(controles) == 1 else {"allowed": False, "errors": ["La limite du jour est atteinte."]}
    monkeypatch.setattr(chat, "_controle_du_prompt", controler)
    fil, (carte,), _, _ = await demander(client, monkeypatch, "Le devis de la dépose, 100 € HT, ou 10 % de remise sur celui de Zoé", outils(action))
    assert carte["tool_name"] == action[0]
    assert (await accord(client, fil, carte)).json()["status"] == "executed"
    async with get_session_context() as session:
        pieces = (await session.execute(select(Invoice))).scalars().all()
    assert len(pieces) == (2 if quoi == "devis" else 1) and (quoi == "devis" or pieces[0].total_ttc == 198)
