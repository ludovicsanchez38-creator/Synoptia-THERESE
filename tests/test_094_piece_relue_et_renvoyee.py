"""0.94, relecture croisée du 28/12. La carte d'une pièce porte sur ce que la personne a vu, jamais sur l'état d'un fichier.

« Envoie la facture de Zoé, à elle et à ma comptable » : le premier envoi archivait le PDF, puis le second oui répondait
« la pièce a changé », dès que la facture était émise. Ouvrir la facture pour la relire avant de dire oui faisait pareil.
Personnes et adresses inventées."""

from datetime import datetime

import pytest
from app.models.database import get_session_context
from app.routers import invoices
from app.services.user_profile import UserProfile

from tests.argent_094 import horloge
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_cartes_voisines import (
    POSE,
    ZOE,
    client_de,
    demander,
    mail_de,
    piece_de,
    texte_du_pdf,
)
from tests.test_094_pdf_au_mail import accord, boite, emettre, lire, url  # noqa: F401

COMPTABLE = "compta@exemple.test"
API = "/api/invoices"
VIES = ["en brouillon", "émise à l’écran", "PDF déjà ouvert", "en retard", "en partie payée", "payée", "avec un avoir",
        "devis en brouillon", "devis envoyé"]


async def vivre(client, monkeypatch, vie):
    """La pièce de Zoé, dans l'état où une personne la trouve un jour ordinaire."""
    horloge.installer(monkeypatch)
    horloge.regler(2026, 12, 1, 10)
    zoe = await client_de()
    piece = await piece_de(zoe, "devis" if vie.startswith("devis") else "facture")
    if not vie.endswith("en brouillon"):
        piece = await emettre(piece)
    if vie not in ("en brouillon", "émise à l’écran") and piece.document_type == "facture":
        await ouvrir(client, piece)
    if vie == "en retard":
        horloge.avancer(jours=40)
    if vie in ("en partie payée", "payée"):
        await payer(client, piece, 100 if vie == "en partie payée" else 220)
    if vie == "avec un avoir":
        retour = await client.post(API, json={
            "contact_id": zoe, "document_type": "avoir", "converted_from_id": piece.id, "facture_origine": piece.id,
            "lines": [{**POSE, "quantity": 1, "unit_price_ht": 20}]})
        assert retour.status_code == 200, retour.text
        assert (await client.put(f"{API}/{retour.json()['id']}", json={"status": "sent"})).status_code == 200
    return piece


async def ouvrir(client, piece):
    assert (await client.get(f"{API}/{piece.id}/pdf")).status_code == 200


async def payer(client, piece, montant):
    retour = await client.patch(f"{API}/{piece.id}/mark-paid", json={
        "payment_date": "2026-12-01", "montant": montant, "reste_attendu": 220})
    assert retour.status_code == 200, retour.text


async def cartes_de(client, monkeypatch, piece, *autres):
    quoi = "le devis" if piece.document_type == "devis" else "la facture"
    phrase = f"Envoie {quoi} à Zoé Vidal" + "".join(f" et à ma comptable, {a}" for a in autres)
    fil, cartes, _, _ = await demander(client, monkeypatch, phrase, outils(
        mail_de(piece, "Zoé"), *(mail_de(piece, "à vous", to=a) for a in autres)))
    assert [c["arguments"]["to"] for c in cartes] == [ZOE, *autres]
    return fil, cartes


async def oui(client, fil, carte):
    return (await accord(client, fil, carte)).json()["result"]


async def doit_partir(client, fil, carte):
    recu = await oui(client, fil, carte)
    assert "E-mail envoyé" in recu, recu


def pdf_partis(boite):  # noqa: F811
    return [appel.args[0].attachments[0][1] for appel in boite.send_message.await_args_list]


@pytest.mark.parametrize(("autres", "ouverte_au_rang"), [((), None), ((), 0), ((COMPTABLE,), None), ((COMPTABLE,), 0), ((COMPTABLE,), 1)],
                         ids=["à elle", "à elle, relue avant", "aux deux", "aux deux, relue avant", "aux deux, relue entre les deux oui"])
@pytest.mark.parametrize("vie", VIES)
async def test_toute_piece_part_a_chacun_meme_relue(client, monkeypatch, boite, vie, autres, ouverte_au_rang):  # noqa: F811
    piece = await vivre(client, monkeypatch, vie)
    fil, cartes = await cartes_de(client, monkeypatch, piece, *autres)
    vu = [texte_du_pdf((await client.get(url(fil, c))).content) for c in cartes]
    for rang, carte in enumerate(cartes):
        if rang == ouverte_au_rang:
            await ouvrir(client, piece)
        await doit_partir(client, fil, carte)
    partis = pdf_partis(boite)
    assert [appel.args[0].to[0] for appel in boite.send_message.await_args_list] == [ZOE, *autres]
    if piece.document_type == "facture":
        assert len(set(partis)) == 1, "chacun reçoit la même facture, celle de l'archive"
        assert texte_du_pdf(partis[0]) == vu[0], "elle dit ce que la carte montrait"
    assert "220,00" in texte_du_pdf(partis[-1]) and (await lire(piece.id)).status != "draft"


@pytest.mark.parametrize("genre", ["facture", "devis"])
async def test_apres_un_envoi_sans_reponse_la_piece_repart_a_deux_personnes(client, monkeypatch, boite, genre):  # noqa: F811
    """L'accusé du premier renvoi arrive entre les deux oui : la seconde carte n'a rien montré d'autre."""
    piece = await piece_de(await client_de(), genre)
    fil, cartes = await cartes_de(client, monkeypatch, piece)
    boite.send_message.side_effect = TimeoutError()
    await oui(client, fil, cartes[0])
    assert (await lire(piece.id)).envoi_non_confirme
    boite.send_message.side_effect = None
    boite.send_message.reset_mock()
    fil, cartes = await cartes_de(client, monkeypatch, await lire(piece.id), COMPTABLE)
    for carte in cartes:
        await doit_partir(client, fil, carte)
    assert boite.send_message.await_count == 2


@pytest.mark.parametrize(("options", "echeance"), [
    ({}, "10/01/2027"), ({"due_date": "2026-12-24"}, "24/12/2026"),
    ({"legal_mentions": "Date d'échéance : 09/01/2027.\nEscompte : néant."}, "10/01/2027"),
], ids=["délai de 30 jours", "date demandée", "date écrite dans les mentions"])
async def test_deux_cartes_d_hier_soir_partent_ce_matin(client, monkeypatch, boite, options, echeance):  # noqa: F811
    horloge.installer(monkeypatch)
    horloge.regler(2026, 12, 10, 20)
    piece = await piece_de(await client_de(), **options)
    fil, cartes = await cartes_de(client, monkeypatch, piece, COMPTABLE)
    horloge.regler(2026, 12, 11, 8)
    for carte in cartes:
        await doit_partir(client, fil, carte)
    un, deux = pdf_partis(boite)
    assert un == deux and "11/12/2026" in texte_du_pdf(un) and echeance in texte_du_pdf(un)


@pytest.mark.parametrize("ouverte", [False, True], ids=["jamais ouverte", "PDF archivé"])
async def test_la_relance_du_soir_de_l_echeance_part_le_lendemain(client, monkeypatch, boite, ouverte):  # noqa: F811
    horloge.installer(monkeypatch)
    horloge.regler(2026, 12, 1, 10)
    piece = await emettre(await piece_de(await client_de(), due_date="2026-12-20"))
    if ouverte:
        await ouvrir(client, piece)
    horloge.regler(2026, 12, 20, 21)
    fil, cartes = await cartes_de(client, monkeypatch, piece, COMPTABLE)
    horloge.regler(2026, 12, 21, 8)
    for carte in cartes:
        await doit_partir(client, fil, carte)
    un, deux = pdf_partis(boite)
    assert un == deux and "En retard" in texte_du_pdf(un), "le papier dit l'état du jour où il part"


@pytest.mark.parametrize("genre", ["facture", "devis"])
async def test_reenregistrer_la_piece_sans_rien_y_changer_garde_la_carte(client, monkeypatch, boite, genre):  # noqa: F811
    piece = await piece_de(await client_de(), genre)
    fil, (carte,) = await cartes_de(client, monkeypatch, piece)
    retour = await client.put(f"{API}/{piece.id}", json={
        "lines": [POSE], "issue_date": piece.issue_date[:10], "due_date": piece.due_date[:10], "notes": ""})
    assert retour.status_code == 200, retour.text
    await doit_partir(client, fil, carte)


# --- Ce que la personne a vu a changé : la carte s'arrête, rien ne part ---------------------------------


@pytest.mark.parametrize("change", ["échéance", "échéance, puis émise à l’écran", "devis : date"])
async def test_une_date_corrigee_apres_la_carte_en_demande_une_neuve(client, monkeypatch, boite, change):  # noqa: F811
    horloge.installer(monkeypatch)
    horloge.regler(2026, 12, 10, 10)
    devis = change.startswith("devis")
    piece = await piece_de(await client_de(), "devis" if devis else "facture")
    fil, (carte,) = await cartes_de(client, monkeypatch, piece)
    correction = {"issue_date": "2026-12-12"} if devis else {"due_date": "2026-12-20"}
    assert (await client.put(f"{API}/{piece.id}", json=correction)).status_code == 200
    if change.endswith("à l’écran"):
        await emettre(piece)
    assert (await client.get(url(fil, carte))).status_code == 404, "l'aperçu ne montre pas une pièce que le oui refuserait"
    assert "Aucun mail envoyé" in await oui(client, fil, carte)
    boite.send_message.assert_not_called()
    assert (await lire(piece.id)).status == ("sent" if change.endswith("à l’écran") else "draft")


@pytest.mark.parametrize("change", ["versement", "profil"])
async def test_une_facture_emise_qui_ne_dit_plus_la_meme_chose_ne_part_pas(client, monkeypatch, boite, change):  # noqa: F811
    piece = await vivre(client, monkeypatch, "émise à l’écran")
    fil, (carte,) = await cartes_de(client, monkeypatch, piece)
    if change == "versement":
        await payer(client, piece, 100)
    else:
        monkeypatch.setattr(invoices, "get_cached_profile", lambda: UserProfile(
            name="Autre Société", legal_form="EI", address="1 place Neuve", siret="73282932000074"))
    assert "Aucun mail envoyé" in await oui(client, fil, carte)
    boite.send_message.assert_not_called()


async def test_un_autre_jour_de_paiement_ne_se_lit_pas_sur_la_facture(client, monkeypatch, boite):  # noqa: F811
    piece = await vivre(client, monkeypatch, "payée")
    fil, (carte,) = await cartes_de(client, monkeypatch, piece)
    async with get_session_context() as session:
        (await session.get(invoices.Invoice, piece.id)).payment_date = datetime(2026, 11, 30)
    await doit_partir(client, fil, carte)
