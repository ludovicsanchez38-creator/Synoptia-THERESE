"""0.94, relecture croisée du 28/12. « Relance Zoé pour ses deux factures impayées », dans la conversation.

La réponse finissait en erreur et perdait toutes ses cartes : la fin du tour lisait une facture là où il y en avait deux.
« Elle m'a versé 120 €, note-le et relance-la pour les deux » était refusé au modèle. Une carte en défaut n'emporte plus
les autres. Personnes et adresses inventées."""

from datetime import date

import app.routers.chat as chat
import pytest
from app.services import mail_apres_brouillon, relances_factures

from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_cartes_voisines import PAUL, POSE, ZOE, client_de, demander, mail_de, piece_de
from tests.test_094_mail_a_deux_personnes import tout_accepter
from tests.test_094_pdf_au_mail import accord, boite, emettre, lire  # noqa: F401


async def deux_factures(zoe=None):
    """La pose à 220 €, la dépose à 550 €."""
    zoe = zoe or await client_de()
    return [await emettre(await piece_de(zoe, lines=lignes)) for lignes in ([POSE], [{**POSE, "description": "Dépose", "quantity": 5}])]


def relance(corps):
    return "send_email", {"to": ZOE, "subject": "Rappel de vos factures", "body": f"Bonjour Zoé,\n\n{corps}\n\nAda Fictive"}


def versement(piece, montant):
    return OUTIL, {"quoi": "paiement", "geste": "modifier", "cible": piece.invoice_number, "montant": montant, "date": date.today().isoformat()}


@pytest.mark.parametrize("forme", ["chaque reste", "le total", "sans montant"])
async def test_relancer_deux_factures_garde_toutes_les_cartes(client, monkeypatch, boite, forme):  # noqa: F811
    pose, depose = await deux_factures()
    paul = await client_de("Paul", "Martin", PAUL)
    corps = {"chaque reste": f"Il reste 220,00 € sur {pose.invoice_number} et 550,00 € sur {depose.invoice_number}.",
             "le total": f"Vos factures {pose.invoice_number} et {depose.invoice_number} restent à régler, soit 770,00 €.",
             "sans montant": f"Vos factures {pose.invoice_number} et {depose.invoice_number} restent à régler."}[forme]
    fil, cartes, _, _ = await demander(client, monkeypatch, "Fais un devis à Paul Martin, la pose, et relance Zoé Vidal pour ses deux factures", outils(
        ("create_invoice", {"document_type": "devis", "contact_id": paul, "lines": [POSE]}), relance(corps)))
    assert [c["tool_name"] for c in cartes] == ["create_invoice", "send_email"]
    recus = await tout_accepter(client, fil, cartes)
    assert boite.send_message.await_count == 1, recus


async def test_noter_un_versement_puis_relancer_pour_les_deux(client, monkeypatch, boite):  # noqa: F811
    pose, depose = await deux_factures()
    ancien = relance(f"Il reste 220,00 € sur {pose.invoice_number} et 550,00 € sur {depose.invoice_number}.")
    juste = relance(f"Il reste 100,00 € sur {pose.invoice_number} et 550,00 € sur {depose.invoice_number}.")
    fil, cartes, _, appels = await demander(client, monkeypatch, "Zoé Vidal m'a versé 120 € pour la pose, note-le et relance-la pour le reste de ses deux factures",
                                            outils(versement(pose, 120), ancien), outils(juste))
    assert "100,00\xa0€ sur" in str(appels[1]) or "100,00 € sur" in str(appels[1]).replace("\\xa0", " "), "le modèle lit les deux restes"
    assert [c["tool_name"] for c in cartes] == [OUTIL], "le mail attend le versement"
    recus = await tout_accepter(client, fil, cartes)
    assert boite.send_message.await_count == 1 and "100,00" in boite.send_message.await_args.args[0].body, recus


async def test_une_facture_soldee_ne_retient_pas_la_relance_de_l_autre(client, monkeypatch, boite):  # noqa: F811
    pose, depose = await deux_factures()
    fil, cartes, _, _ = await demander(client, monkeypatch, "Zoé Vidal m'a réglé la pose, 220 €, note-le et relance-la pour la dépose", outils(
        versement(pose, 220), relance(f"Il reste 550,00 € sur votre facture {depose.invoice_number}.")))
    assert [c["tool_name"] for c in cartes] == [OUTIL, "send_email"]
    await tout_accepter(client, fil, cartes)
    assert boite.send_message.await_count == 1 and (await lire(pose.id)).status == "paid"


async def test_une_remise_sur_son_devis_ne_retient_pas_la_relance_de_sa_facture(client, monkeypatch, boite):  # noqa: F811
    zoe = await client_de()
    devis, facture = await piece_de(zoe, "devis"), await emettre(await piece_de(zoe))
    fil, cartes, _, _ = await demander(client, monkeypatch, "Mets 10 % de remise sur le devis de Zoé Vidal et relance-la pour sa facture impayée", outils(
        (OUTIL, {"quoi": "devis", "geste": "modifier", "cible": devis.invoice_number, "remise_pourcent": 10}), relance("Il reste 220,00 € à régler sur votre facture.")))
    assert [c["tool_name"] for c in cartes] == [OUTIL, "send_email"], facture.invoice_number
    await tout_accepter(client, fil, cartes)
    assert boite.send_message.await_count == 1


async def test_sans_numero_le_modele_choisit_avant_la_carte(client, monkeypatch, boite):  # noqa: F811
    """Deux factures ouvertes, un mail sans numéro : après le oui, il était trop tard pour demander laquelle."""
    pose, depose = await deux_factures()
    fil, cartes, _, appels = await demander(client, monkeypatch, "Zoé Vidal m'a versé 120 € pour la pose, note-le et relance-la pour le reste", outils(
        versement(pose, 120), relance("Il reste 100,00 € à régler sur votre facture.")), outils(relance(f"Il reste 100,00 € sur votre facture {pose.invoice_number}.")))
    assert f"doit aussi {depose.invoice_number}" in str(appels[1])
    recus = await tout_accepter(client, fil, cartes)
    assert boite.send_message.await_count == 1, recus


@pytest.mark.parametrize("panne", ["la pièce du mail", "la carte du mail"])
async def test_une_carte_en_defaut_n_emporte_pas_les_autres(client, monkeypatch, boite, panne):  # noqa: F811
    piece = await piece_de(await client_de())
    paul = await client_de("Paul", "Martin", PAUL)

    def casser(*_, **__):
        raise RuntimeError("panne d'essai")
    if panne == "la pièce du mail":
        monkeypatch.setattr(mail_apres_brouillon, "_attendre_un_changement", casser)
    else:
        vraie = chat._carte_du_flux
        monkeypatch.setattr(chat, "_carte_du_flux", lambda nom, *a, **k: casser() if nom == "send_email" else vraie(nom, *a, **k))
    _, cartes, texte, _ = await demander(client, monkeypatch, "Fais un devis à Paul Martin, la pose, et envoie sa facture à Zoé", outils(
        ("create_invoice", {"document_type": "devis", "contact_id": paul, "lines": [POSE]}), mail_de(piece, "Zoé")))
    assert "create_invoice" in [c["tool_name"] for c in cartes]
    if panne == "la carte du mail":
        assert "Une carte n’a pas pu s’afficher" in texte
    else:
        assert [c["tool_name"] for c in cartes] == ["create_invoice", "send_email"]


def test_les_sommes_justes_d_une_relance():
    def dit(corps, restes):
        return relances_factures.sommes_justes({"subject": "Rappel", "body": corps}, restes, {"EUR"})
    assert dit("Il reste 100,00 € et 550,00 €, soit 650,00 €.", [10000, 55000]) and dit("Il reste 650 €.", [10000, 55000]) and dit("Rappel.", [10000])
    assert not dit("Il reste 100,00 €.", [10000, 55000]) and not dit("Il reste 220,00 €.", [10000]) and not dit("Il reste 100 CHF.", [10000])
