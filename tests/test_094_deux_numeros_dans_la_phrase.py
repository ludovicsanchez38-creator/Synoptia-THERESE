"""0.94, relecture croisée du 28/12. « Envoie les factures FACT-…-001 et FACT-…-002 à Zoé » : chacune a sa carte.

Le numéro de l'une refusait l'autre, deux fois de suite, avec « Cette pièce ne correspond pas à la demande ». Sans les
numéros, la même demande passait. Personnes et adresses inventées."""

import pytest

from tests.test_092_relance_annoncee_sans_outil import flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_cartes_voisines import POSE, ZOE, client_de, demander, mail_de, piece_de
from tests.test_094_mail_a_deux_personnes import tout_accepter
from tests.test_094_pdf_au_mail import accord, boite, emettre, lire  # noqa: F401
from tests.test_094_relance_de_deux_factures import deux_factures, versement


def pieces_parties(boite):  # noqa: F811
    return [(appel.args[0].to[0], appel.args[0].attachments[0][0]) for appel in boite.send_message.await_args_list]


@pytest.mark.parametrize("ensemble", [True, False], ids=["une réponse", "un appel après l’autre"])
async def test_deux_factures_par_leur_numero(client, monkeypatch, boite, ensemble):  # noqa: F811
    pose, depose = await deux_factures()
    appels = [mail_de(pose, "Zoé"), mail_de(depose, "Zoé", subject="Votre seconde facture")]
    fil, cartes, _, _ = await demander(client, monkeypatch, f"Envoie les factures {pose.invoice_number} et {depose.invoice_number} à Zoé Vidal",
                                       *([outils(*appels)] if ensemble else [outils(a) for a in appels]))
    assert cartes and cartes[0]["tool_name"] == "send_email"
    await tout_accepter(client, fil, cartes)
    # L'un après l'autre, la boucle s'arrête à la première carte : c'est ailleurs, et la personne lit qu'une action attend.
    assert pieces_parties(boite) == [(ZOE, f"{p.invoice_number}.pdf") for p in (pose, depose)][:len(cartes)]
    assert len(cartes) == 2 or not ensemble


async def test_verser_sur_l_une_et_relancer_pour_l_autre(client, monkeypatch, boite):  # noqa: F811
    pose, depose = await deux_factures()
    fil, cartes, _, _ = await demander(
        client, monkeypatch, f"Zoé Vidal m'a versé 120 € sur {pose.invoice_number}, note-le, et relance-la pour {depose.invoice_number}",
        outils(versement(pose, 120), mail_de(depose, "Zoé", subject="Rappel de votre facture", body=(
            "Bonjour Zoé,\n\nSauf erreur, votre facture de 550,00 € reste à régler.\n\nAda Fictive"))))
    assert [c["tool_name"] for c in cartes] == [OUTIL, "send_email"]
    recus = await tout_accepter(client, fil, cartes)
    assert pieces_parties(boite) == [(ZOE, f"{depose.invoice_number}.pdf")], recus


@pytest.mark.parametrize("joindre", ["la pièce", "le texte"])
async def test_le_numero_demande_reste_le_seul_permis(client, monkeypatch, boite, joindre):  # noqa: F811
    """« Relance-la pour FACT-…-001 » : ni la pièce jointe, ni le mail ne peuvent en désigner une autre."""
    pose, depose = await deux_factures()
    mail = mail_de(depose, "Zoé") if joindre == "la pièce" else ("send_email", {
        "to": ZOE, "subject": "Rappel de votre facture", "body": f"Bonjour Zoé,\n\nIl reste 550,00 € sur {depose.invoice_number}.\n\nAda Fictive"})
    _, cartes, _, _ = await demander(client, monkeypatch, f"Relance Zoé Vidal pour {pose.invoice_number}", outils(mail), flux_texte("Laquelle ?"))
    assert not cartes


async def test_le_devis_nomme_n_ouvre_pas_la_facture_d_un_autre(client, monkeypatch, boite):  # noqa: F811
    zoe = await client_de()
    devis, facture = await piece_de(zoe, "devis"), await piece_de(zoe, lines=[{**POSE, "description": "Peinture"}])
    _, cartes, _, _ = await demander(client, monkeypatch, f"Envoie la facture du devis {devis.invoice_number} à Zoé Vidal", outils(
        mail_de(facture, "Zoé")), flux_texte("Laquelle ?"))
    assert not cartes and (await lire(facture.id)).status == "draft"
