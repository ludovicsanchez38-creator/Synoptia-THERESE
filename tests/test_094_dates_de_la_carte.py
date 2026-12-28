"""0.94, relecture croisée du 28/12. Ce que le papier dira, la carte le dit ; et le mail dit la même chose que son PDF.

Une facture dont l'échéance demandée était passée partait « due le jour même » sans que personne le lise. La carte du
soir acceptée le lendemain envoyait « à régler avant le 13 janvier » avec un PDF au 14. Personnes et adresses inventées."""

import pytest

from tests.argent_094 import horloge
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_cartes_voisines import (
    PAUL,
    client_de,
    demander,
    mail_de,
    piece_de,
    texte_du_pdf,
)
from tests.test_094_pdf_au_mail import accord, boite, emettre, lire  # noqa: F401


async def carte_du_mail(client, monkeypatch, piece, corps="Votre facture est en pièce jointe.", objet="Votre document"):
    fil, cartes, _, appels = await demander(client, monkeypatch, "Envoie sa facture à Zoé Vidal" if piece.document_type == "facture" else "Envoie son devis à Zoé Vidal", outils(
        mail_de(piece, "Zoé", subject=objet, body=f"Bonjour Zoé,\n\n{corps}\n\nAda Fictive")))
    assert len(cartes) == 1, appels[-1]
    return fil, cartes[0], appels


async def oui(client, fil, carte):
    return (await accord(client, fil, carte)).json()["result"]


def dit(carte):
    return " ".join(carte["arguments"]["_piece_ecran"]["montant"].split())


@pytest.mark.parametrize(("cas", "options", "imprimee"), [
    ("le délai", {}, "27/01/2027"), ("la date demandée", {"due_date": "2027-02-15"}, "15/02/2027"),
    ("une date passée", {"due_date": "2026-12-15"}, "28/12/2026"), ("un devis", {}, None), ("payée", {}, None),
])
async def test_la_carte_et_le_recu_disent_l_echeance_imprimee(client, monkeypatch, boite, cas, options, imprimee):  # noqa: F811
    horloge.installer(monkeypatch)
    horloge.regler(2026, 12, 1, 10)
    piece = await piece_de(await client_de(), "devis" if cas == "un devis" else "facture", **options)
    horloge.regler(2026, 12, 28, 10)
    if cas == "payée":
        piece = await emettre(piece)
        assert (await client.patch(f"/api/invoices/{piece.id}/mark-paid", json={"payment_date": "2026-12-28"})).status_code == 200
    fil, carte, appels = await carte_du_mail(client, monkeypatch, piece)
    attendu = "220,00 € TTC" + (f", échéance le {imprimee}" if imprimee else "")
    assert dit(carte) == attendu
    assert attendu in " ".join(str(appels[-1]).replace("\\xa0", " ").split()), "le modèle le lit aussi"
    assert ("L’échéance demandée, le 15/12/2026, est passée" in carte["arguments"].get("a_savoir", "")) is (cas == "une date passée")
    assert attendu in " ".join((await oui(client, fil, carte)).split())
    if imprimee:
        assert imprimee in texte_du_pdf(boite.send_message.await_args.args[0].attachments[0][1])


@pytest.mark.parametrize(("corps", "part"), [
    ("Votre facture est en pièce jointe.", True),
    ("Votre facture est jointe. Je passe le 20 janvier pour les finitions.", True),
    ("Votre facture est jointe, à régler avant le 13 janvier 2027.", False),
    ("Votre facture est jointe, échéance le 13/01.", False),
    ("Votre facture du 14 décembre est jointe.", False),
])
async def test_la_carte_du_soir_acceptee_le_lendemain(client, monkeypatch, boite, corps, part):  # noqa: F811
    horloge.installer(monkeypatch)
    horloge.regler(2026, 12, 14, 21)
    piece = await piece_de(await client_de())
    fil, carte, _ = await carte_du_mail(client, monkeypatch, piece, corps)
    assert "échéance le 13/01/2027" in dit(carte)
    horloge.regler(2026, 12, 15, 8)
    recu = await oui(client, fil, carte)
    if part:
        assert "échéance le 14/01/2027" in recu, "le reçu dit la date partie"
        return
    assert "Aucun mail envoyé" in recu and "émise le 15/12/2026, échéance le 14/01/2027" in recu
    boite.send_message.assert_not_called()
    assert (await lire(piece.id)).status == "draft", "rien n'est émis"
    fil, carte, _ = await carte_du_mail(client, monkeypatch, piece, "Votre facture est jointe, à régler avant le 14 janvier 2027.")
    assert "E-mail envoyé" in await oui(client, fil, carte)


async def test_une_echeance_demandee_citee_dans_le_mail_reste_vraie_le_lendemain(client, monkeypatch, boite):  # noqa: F811
    horloge.installer(monkeypatch)
    horloge.regler(2026, 12, 14, 21)
    piece = await piece_de(await client_de(), due_date="2026-12-20")
    fil, carte, _ = await carte_du_mail(client, monkeypatch, piece, "Votre facture est jointe, à régler avant le 20 décembre.")
    horloge.regler(2026, 12, 15, 8)
    assert "échéance le 20/12/2026" in await oui(client, fil, carte)


@pytest.mark.parametrize("objet", ["Votre facture n° 2026-001", "Votre facture n° 001", "Facture FACT-2026-001", "Facture 1"])
async def test_un_numero_ecrit_court_et_pris_par_une_autre_revient(client, monkeypatch, boite, objet):  # noqa: F811
    horloge.installer(monkeypatch)
    horloge.regler(2026, 12, 14, 10)
    piece, autre = await piece_de(await client_de()), await piece_de(await client_de("Paul", "Martin", PAUL))
    fil, carte, _ = await carte_du_mail(client, monkeypatch, piece, objet=objet)
    await emettre(autre)
    recu = await oui(client, fil, carte)
    assert "cite un numéro" in recu and "Aucun mail envoyé" in recu
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("corps", ["La facture des 2 poses est jointe.", "Votre facture est jointe, pour les travaux du lot 1."])
async def test_un_autre_chiffre_ne_retient_pas_le_mail(client, monkeypatch, boite, corps):  # noqa: F811
    piece, autre = await piece_de(await client_de()), await piece_de(await client_de("Paul", "Martin", PAUL))
    fil, carte, _ = await carte_du_mail(client, monkeypatch, piece, corps)
    await emettre(autre)
    assert "-002.pdf" in await oui(client, fil, carte)
