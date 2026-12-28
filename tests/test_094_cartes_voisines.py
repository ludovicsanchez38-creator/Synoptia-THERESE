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
from app.services.tool_confirmations import nouveau_tour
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
            document_type=genre, contact_id=contact, **{"lines": [POSE], **options}), session)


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
    assert all("prend le suivant" in c["arguments"]["a_savoir"] for c in cartes), "les deux cartes annoncent le même numéro prévu"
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
    assert ["prend le suivant" in m["arguments"].get("a_savoir", "") for m in mails] == [False, True]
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


@pytest.mark.parametrize("genre", ["devis", "facture"])
async def test_la_meme_piece_pour_deux_personnes(client, monkeypatch, boite, genre):  # noqa: F811
    """« À Zoé et à ma comptable » : la première carte émet la pièce, la seconde envoie la pièce émise."""
    comptable = "cabinet@exemple.test"
    piece = await piece_de(await client_de(), genre)
    fil, cartes, _, _ = await demander(client, monkeypatch, f"Envoie le {genre} à Zoé, et aussi à ma comptable, {comptable}, dans un autre mail", outils(
        mail_de(piece, "Zoé"), mail_de(piece, "Claire", to=comptable, subject="Pour la comptabilité")))
    assert len(cartes) == 2
    premier = (await accord(client, fil, cartes[0])).json()["result"]
    assert (await client.get(url(fil, cartes[1]))).status_code == 200
    second = (await accord(client, fil, cartes[1])).json()["result"]
    assert "E-mail envoyé" in premier and "E-mail envoyé" in second, second
    envois = [a.args[0] for a in boite.send_message.await_args_list]
    assert {e.to[0] for e in envois} == {ZOE, comptable}
    assert envois[0].attachments[0][0] == envois[1].attachments[0][0]
    assert (await lire(piece.id)).status == "sent"
    async with get_session_context() as session:
        assert len((await session.execute(select(Invoice))).scalars().all()) == 1


async def test_une_piece_corrigee_puis_emise_ailleurs_ne_part_pas_avec_l_ancienne_carte(client, monkeypatch, boite):  # noqa: F811
    from app.models.schemas import UpdateInvoiceRequest

    piece = await piece_de(await client_de())
    fil, (carte,), _, _ = await demander(client, monkeypatch, "Envoie la facture à Zoé", outils(mail_de(piece, "Zoé")))
    async with get_session_context() as session:
        await invoices.update_invoice(piece.id, UpdateInvoiceRequest(lines=[{**POSE, "quantity": 5}]), session)
    await emettre(piece)
    assert (await client.get(url(fil, carte))).status_code == 404
    assert "Aucun mail envoyé" in (await accord(client, fil, carte)).json()["result"]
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


# --- Le mail attend le changement de sa pièce ----------------------------------------------------------


def remise_sur(piece):
    return (OUTIL, {"quoi": piece.document_type, "geste": "modifier", "cible": piece.invoice_number, "remise_pourcent": 10})


def versement_de(piece, montant=120):
    return (OUTIL, {"quoi": "paiement", "geste": "modifier", "cible": piece.invoice_number, "montant": montant, "date": date.today().isoformat()})


@pytest.mark.parametrize("ordre", ["correction puis mail", "mail puis correction", "mail au tour suivant", "correction au tour suivant"])
@pytest.mark.parametrize("genre", ["devis", "facture"])
async def test_corriger_et_envoyer_ne_montre_jamais_l_ancien_prix(client, monkeypatch, boite, genre, ordre):  # noqa: F811
    piece = await piece_de(await client_de(), genre)
    corriger, envoyer = remise_sur(piece), mail_de(piece, "Zoé")
    flux = {"correction puis mail": [outils(corriger, envoyer)], "mail puis correction": [outils(envoyer, corriger)],
            "mail au tour suivant": [outils(corriger), outils(envoyer)], "correction au tour suivant": [outils(envoyer), outils(corriger)]}[ordre]
    fil, cartes, _, _ = await demander(client, monkeypatch, f"Mets 10 % de remise sur le {genre} de Zoé et envoie-le-lui", *flux)
    carte, = cartes
    assert carte["tool_name"] == OUTIL and "proposé après ce changement" in carte["arguments"]["a_savoir"]
    assert "_mails_apres_changement" not in str(carte)
    reprise = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert [c["arguments"] for c in reprise] == [carte["arguments"]]
    boite.send_message.assert_not_called()
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    assert "198,00" in mail["arguments"]["_piece_ecran"]["montant"]
    assert "198,00" in texte_du_pdf((await client.get(url(fil, mail))).content)
    boite.send_message.assert_not_called()
    assert "198,00" in (await accord(client, fil, mail)).json()["result"]
    boite.send_message.assert_awaited_once()
    assert "198,00" in texte_du_pdf(boite.send_message.await_args.args[0].attachments[0][1])
    emise = await lire(piece.id)
    assert (emise.status, emise.total_ttc) == ("sent", 198)


async def test_un_non_a_la_correction_ne_propose_pas_le_mail(client, monkeypatch, boite):  # noqa: F811
    piece = await piece_de(await client_de(), "devis")
    fil, (carte,), _, _ = await demander(client, monkeypatch, "Mets 10 % sur le devis de Zoé et envoie-le", outils(remise_sur(piece), mail_de(piece, "Zoé")))
    assert not (await accord(client, fil, carte, False)).json().get("confirmations")
    assert not (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert (await lire(piece.id)).total_ttc == 220
    boite.send_message.assert_not_called()


async def test_l_ancien_prix_ecrit_dans_le_mail_revient_au_modele(client, monkeypatch, boite):  # noqa: F811
    piece = await piece_de(await client_de(), "devis")
    faux = mail_de(piece, "Zoé", body="Bonjour Zoé,\n\nVotre devis de 220,00 € TTC est joint.\n\nAda Fictive")
    juste = mail_de(piece, "Zoé", body="Bonjour Zoé,\n\nVotre devis de 198,00 € TTC est joint.\n\nAda Fictive")
    fil, (carte,), _, appels = await demander(
        client, monkeypatch, "Mets 10 % de remise sur le devis de Zoé et envoie-le-lui", outils(remise_sur(piece), faux), outils(juste))
    assert "198,00" in appels[1]["messages"][-1]["content"] and "seul montant" in appels[1]["messages"][-1]["content"]
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    assert "198,00" in mail["arguments"]["body"]
    assert "E-mail envoyé" in (await accord(client, fil, mail)).json()["result"]


@pytest.mark.parametrize("avec_la_facture", [False, True], ids=["mail simple", "avec la facture"])
@pytest.mark.parametrize("mail_d_abord", [False, True], ids=["versement d’abord", "mail d’abord"])
async def test_noter_un_versement_et_reclamer_le_reste(client, monkeypatch, boite, avec_la_facture, mail_d_abord):  # noqa: F811
    piece = await emettre(await piece_de(await client_de()))
    relance = {"to": "client" if avec_la_facture else ZOE, "subject": f"Facture {piece.invoice_number}", "relance_facture": piece.invoice_number,
               "body": f"Bonjour Zoé,\n\nMerci pour votre versement. Il reste 100,00 € à régler sur la facture {piece.invoice_number}.\n\nAda Fictive"}
    if avec_la_facture:
        relance["piece_facturation"] = piece.invoice_number
    gestes = [versement_de(piece), ("send_email", relance)]
    fil, (carte,), _, _ = await demander(client, monkeypatch, f"Zoé m'a versé 120 € aujourd'hui sur {piece.invoice_number}, note-le et relance-la pour le reste",
                                         outils(*(gestes[::-1] if mail_d_abord else gestes)))
    assert carte["tool_name"] == OUTIL and "100,00" in carte["arguments"]["apres"]
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    assert "100,00" in mail["arguments"]["body"] and ("_piece_ecran" in mail["arguments"]) is avec_la_facture
    assert "E-mail envoyé" in (await accord(client, fil, mail)).json()["result"]
    boite.send_message.assert_awaited_once()
    assert (await lire(piece.id)).reste_du == 100


async def test_l_ancien_reste_n_a_jamais_sa_carte(client, monkeypatch, boite):  # noqa: F811
    piece = await emettre(await piece_de(await client_de()))
    relance = ("send_email", {"to": ZOE, "subject": "Votre facture", "relance_facture": piece.invoice_number,
                              "body": "Bonjour Zoé,\n\nIl reste 220,00 € à régler.\n\nAda Fictive"})
    fil, (carte,), _, appels = await demander(client, monkeypatch, "Zoé m'a versé 120 € aujourd'hui, note-le et relance-la pour le reste",
                                              outils(versement_de(piece), relance))
    assert "restera 100,00" in " ".join(appels[-1]["messages"][-1]["content"].split())
    assert not (await accord(client, fil, carte)).json().get("confirmations")
    boite.send_message.assert_not_called()


async def test_un_mail_sans_rapport_garde_sa_carte_tout_de_suite(client, monkeypatch, boite):  # noqa: F811
    piece = await piece_de(await client_de(), "devis")
    fil, cartes, _, _ = await demander(client, monkeypatch, "Mets 10 % sur le devis de Zoé et dis-lui que je passe jeudi", outils(
        remise_sur(piece), ("send_email", {"to": ZOE, "subject": "Jeudi", "body": "Bonjour Zoé,\n\nJe passe jeudi.\n\nAda Fictive"})))
    assert sorted(c["tool_name"] for c in cartes) == sorted([OUTIL, "send_email"])
    for carte in cartes:
        assert (await accord(client, fil, carte)).json()["status"] == "executed"
    boite.send_message.assert_awaited_once()
    assert (await lire(piece.id)).total_ttc == 198


async def test_deux_versements_de_la_meme_facture_ne_font_qu_une_carte(client, monkeypatch, boite):  # noqa: F811
    piece = await emettre(await piece_de(await client_de()))
    _, cartes, _, appels = await demander(client, monkeypatch, "Zoé m'a versé 120 € aujourd'hui", outils(versement_de(piece), versement_de(piece)))
    assert len(cartes) == 1 and "attend DÉJÀ" in str(appels[-1]["messages"])


# --- Un client sans fiche : la fiche, la pièce, puis le mail ----------------------------------------------


LUC = ("create_contact", {"first_name": "Luc", "last_name": "Petit", "email": "luc@exemple.test", "address": "3 rue Haute, 04100 Manosque"})
DEMANDE_LUC = "Nouveau client : Luc Petit, luc@exemple.test. Fais-lui la facture de la pose, 200 € HT, et envoie-la-lui"


def pour_luc(genre="facture", **options):
    return ("create_invoice", {"document_type": genre, "lier_au_contact_en_attente": True, "lines": [POSE], **options})


@pytest.mark.parametrize("forme", ["champ", "même tour", "tour suivant", "facture au tour suivant"])
async def test_le_mail_demande_pour_un_client_neuf_arrive(client, monkeypatch, boite, forme):  # noqa: F811
    mail = ("send_email", {"to": "client", "piece_facturation": "ce_brouillon", "subject": "Votre pose", "body": "Bonjour Luc,\n\nVotre facture est jointe.\n\nAda Fictive"})
    flux = {"champ": [outils(LUC, pour_luc(preparer_envoi=True))], "même tour": [outils(LUC, pour_luc(), mail)],
            "tour suivant": [outils(LUC, pour_luc()), outils(mail)], "facture au tour suivant": [outils(LUC), outils(pour_luc(preparer_envoi=True))]}[forme]
    fil, (fiche,), texte, _ = await demander(client, monkeypatch, DEMANDE_LUC, *flux)
    assert fiche["tool_name"] == "create_contact" and "juste après ton accord sur la fiche" in texte
    facture, = (await accord(client, fil, fiche)).json()["confirmations"]
    assert "Le mail avec le PDF sera proposé" in facture["arguments"]["a_savoir"] and "_mail_apres_brouillon" not in str(facture)
    lettre, = (await accord(client, fil, facture)).json()["confirmations"]
    assert lettre["arguments"]["to"] == "luc@exemple.test"
    boite.send_message.assert_not_called()
    assert "E-mail envoyé" in (await accord(client, fil, lettre)).json()["result"]
    boite.send_message.assert_awaited_once()


async def test_un_second_brouillon_pour_un_client_neuf_se_dit(client, monkeypatch, boite):  # noqa: F811
    fil, (fiche,), texte, _ = await demander(client, monkeypatch, "Nouveau client Luc Petit : un devis pour la pose, un autre pour la dépose", outils(
        LUC, pour_luc("devis"), pour_luc("devis", lines=[{**POSE, "description": "Dépose"}])))
    assert "L’autre brouillon n’est pas préparé" in texte
    assert len((await accord(client, fil, fiche)).json()["confirmations"]) == 1


@pytest.mark.parametrize("geste", ["création", "correction"])
async def test_une_question_entre_la_carte_et_le_oui_ne_perd_pas_le_mail(client, monkeypatch, boite, geste):  # noqa: F811
    """« Elle habite toujours à Manosque ? », puis oui. La carte avait promis le mail."""
    zoe = await client_de()
    piece = await piece_de(zoe, "devis")
    appels = {"création": [("create_invoice", {"document_type": "facture", "contact_id": zoe, "preparer_envoi": True, "lines": [POSE]})],
              "correction": [remise_sur(piece), mail_de(piece, "Zoé")]}[geste]
    fil, (carte,), _, _ = await demander(client, monkeypatch, "Fais la facture de Zoé et envoie-la, ou mets 10 % sur son devis et envoie-le", outils(*appels))
    nouveau_tour(fil)
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    boite.send_message.assert_not_called()
    assert "E-mail envoyé" in (await accord(client, fil, mail)).json()["result"]
    boite.send_message.assert_awaited_once()


# --- Une carte par élément changé, et le mail à la nouvelle adresse ------------------------------------------


NEUVE = "zoe@nouvelle.test"


def fiche_de_zoe(**champs):
    return (OUTIL, {"quoi": "contact", "geste": "modifier", "cible": "Zoé Vidal", **champs})


@pytest.mark.parametrize("ordre", ["fiche puis mail", "mail puis fiche", "fiche au tour suivant"])
async def test_le_mail_au_client_suit_sa_nouvelle_adresse(client, monkeypatch, boite, ordre):  # noqa: F811
    """`to=client`, comme la consigne le demande : l'adresse du client change dans la même réponse."""
    piece = await emettre(await piece_de(await client_de()))
    noter, envoyer = fiche_de_zoe(email=NEUVE), mail_de(piece, "Zoé")
    flux = {"fiche puis mail": [outils(noter, envoyer)], "mail puis fiche": [outils(envoyer, noter)], "fiche au tour suivant": [outils(envoyer), outils(noter)]}[ordre]
    fil, (carte,), _, _ = await demander(client, monkeypatch, "Zoé a une nouvelle adresse mail, je te l'ai dite. Note-la et envoie-lui sa facture", *flux)
    assert "à la nouvelle adresse" in carte["arguments"]["a_savoir"]
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    assert mail["arguments"]["to"] == NEUVE
    assert "E-mail envoyé" in (await accord(client, fil, mail)).json()["result"]
    assert boite.send_message.await_args.args[0].to == [NEUVE]


async def test_un_autre_champ_de_la_fiche_ne_retient_pas_le_mail(client, monkeypatch, boite):  # noqa: F811
    piece = await emettre(await piece_de(await client_de()))
    fil, cartes, _, _ = await demander(client, monkeypatch, "Note le nouveau numéro de Zoé, 06 11 22 33 44, et envoie-lui sa facture", outils(
        fiche_de_zoe(phone="0611223344"), mail_de(piece, "Zoé")))
    assert [c["tool_name"] for c in cartes] == [OUTIL, "send_email"]
    for carte in cartes:
        assert (await accord(client, fil, carte)).json()["status"] == "executed"
    boite.send_message.assert_awaited_once()


@pytest.mark.parametrize("ensemble", [True, False], ids=["même tour", "deux tours"])
async def test_deux_changements_de_la_meme_fiche_font_une_carte(client, monkeypatch, boite, ensemble):  # noqa: F811
    """Le second était refusé (« ce changement attend déjà ») alors que sa valeur n'était sur aucune carte."""
    zoe = await client_de()
    un, deux = fiche_de_zoe(phone="0611223344"), fiche_de_zoe(email=NEUVE)
    fil, (carte,), _, _ = await demander(client, monkeypatch, f"Zoé a changé de numéro, 06 11 22 33 44, et d'adresse, {NEUVE}",
                                         *([outils(un, deux)] if ensemble else [outils(un), outils(deux)]))
    assert NEUVE in carte["arguments"]["apres"] and "0611223344" in carte["arguments"]["apres"]
    assert (await accord(client, fil, carte)).json()["status"] == "executed"
    async with get_session_context() as session:
        fiche = await session.get(Contact, zoe)
        assert (fiche.phone, fiche.email) == ("0611223344", NEUVE)


async def test_deux_valeurs_contraires_gardent_la_premiere_et_le_disent(client, monkeypatch, boite):  # noqa: F811
    await client_de()
    _, (carte,), _, appels = await demander(client, monkeypatch, "Zoé : 06 11 22 33 44 ou 06 99 88 77 66", outils(
        fiche_de_zoe(phone="0611223344"), fiche_de_zoe(phone="0699887766")))
    assert "0611223344" in carte["arguments"]["apres"] and "autre correction" in carte["arguments"]["a_savoir"]
    assert "Deux valeurs différentes pour phone" in appels[-1]["messages"][-1]["content"]


async def test_le_meme_changement_redit_ne_fait_qu_une_carte(client, monkeypatch, boite):  # noqa: F811
    await client_de()
    _, (carte,), _, appels = await demander(client, monkeypatch, "Le numéro de Zoé est 06 11 22 33 44", outils(
        fiche_de_zoe(phone="0611223344")), outils(fiche_de_zoe(phone="0611223344")))
    assert "a_savoir" not in carte["arguments"] and "attend DÉJÀ" in appels[-1]["messages"][-1]["content"]


async def test_une_correction_de_plus_garde_le_mail_qui_attendait(client, monkeypatch, boite):  # noqa: F811
    """« Mets 10 %, envoie-le-lui, et valable jusqu'au… » : la carte réunie remplaçait la première, et le mail avec."""
    piece = await piece_de(await client_de(), "devis")
    loin = date.today() + timedelta(days=50)
    fil, (carte,), _, _ = await demander(client, monkeypatch, f"Mets 10 % sur le devis de Zoé, envoie-le-lui, valable jusqu'au {loin:%d/%m/%Y}", outils(
        remise_sur(piece), mail_de(piece, "Zoé")), outils((OUTIL, {
            "quoi": "devis", "geste": "modifier", "cible": piece.invoice_number, "due_date": loin.isoformat()})))
    assert "198,00" in carte["arguments"]["apres"] and f"{loin:%d/%m/%Y}" in carte["arguments"]["apres"]
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    assert "E-mail envoyé" in (await accord(client, fil, mail)).json()["result"]
    papier = texte_du_pdf(boite.send_message.await_args.args[0].attachments[0][1])
    assert "198,00" in papier and f"{loin:%d/%m/%Y}" in papier


async def test_une_fiche_completee_garde_le_mail_qui_attendait(client, monkeypatch, boite):  # noqa: F811
    piece = await emettre(await piece_de(await client_de()))
    fil, (carte,), _, _ = await demander(client, monkeypatch, "Zoé a une nouvelle adresse, je te l'ai dite, envoie-lui sa facture ; son numéro : 06 11 22 33 44", outils(
        fiche_de_zoe(email=NEUVE), mail_de(piece, "Zoé")), outils(fiche_de_zoe(phone="0611223344")))
    assert NEUVE in carte["arguments"]["apres"] and "0611223344" in carte["arguments"]["apres"]
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    assert mail["arguments"]["to"] == NEUVE
