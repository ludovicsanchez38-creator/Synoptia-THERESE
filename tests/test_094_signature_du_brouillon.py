"""j-factures-028. Le nom sur le mail automatique vient du profil de la pièce."""

import pytest
from app.models.entities import Contact
from app.routers import invoices
from app.services import user_profile

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_iban import FR, PAPIER, enregistrer
from tests.test_094_logo_pdf import _image
from tests.test_094_mail_apres_brouillon import MAIL, preparer
from tests.test_094_pdf_au_mail import accord, boite, emettre, lire  # noqa: F401

ACOMPTE = ("Soixante-dix personnes sur un quai, du champagne, un hangar tout neuf, ce sera beau. "
           "Théodore Vigneau a signé mon devis, et je lui ai annoncé 30 % d'acompte avant de commander quoi que ce soit. "
           "Il attend la facture")
FACTURE = ("La Fanfare des Bastides a eu son goûter de Noël, il me reste à le facturer : 640 € HT de buffet avec 10 % "
           "de TVA, et 75 € HT de crémant avec 20 %. Envoie la facture par mail à Bérénice Fontan, avec mon logo et mon IBAN dessus")


async def proposer(client, monkeypatch, phrase=FACTURE, genre="facture"):
    monkeypatch.setattr(invoices, "get_cached_profile", user_profile.get_cached_profile)
    await enregistrer(client, iban=FR, logo=_image("red"), nickname="Nina")
    if genre == "acompte":
        (contact,) = await ranger(Contact(first_name="Théodore", last_name="Vigneau", address="1 place du Port",
                                          email="theodore@exemple.test"))
        retour = await client.post("/api/invoices", json={"contact_id": contact, "document_type": "devis", "lines": [
            {"description": "Buffet", "quantity": 70, "unit_price_ht": 24, "tva_rate": 10}]})
        assert retour.status_code == 200
        devis = await emettre(await lire(retour.json()["id"]))
        arguments = {"document_type": "facture", "acompte_sur": devis.invoice_number, "pourcentage_acompte": 30}
    else:
        (contact,) = await ranger(Contact(first_name="Bérénice", last_name="Fontan", address="1 place du Port",
                                          email="berenice@exemple.test"))
        arguments = {"document_type": genre, "contact_id": contact, "lines": [
            {"description": "Buffet", "quantity": 1, "unit_price_ht": 640, "tva_rate": 10},
            {"description": "Crémant", "quantity": 1, "unit_price_ht": 75, "tva_rate": 20}]}
    _, cartes, _ = await _jouer(client, monkeypatch, phrase, [
        outils(("create_invoice", {**arguments, "preparer_envoi": True})), flux_texte("Vérifie le brouillon.")])
    assert set(cartes) == {"create_invoice"}
    fil = cartes["create_invoice"]["conversation_id"]
    creation = cartes["create_invoice"]["confirmation"]
    return fil, creation


@pytest.mark.parametrize("phrase,genre", [
    (FACTURE, "facture"), (ACOMPTE, "acompte"),
    ("Bérénice Fontan attend son devis par courriel, 640 HT de buffet à 10 % et 75 HT de crémant à 20 %.", "devis"),
    ("Fais partir la facture du buffet et du crémant à Mme Fontan. Ça fait 794 € avec les deux TVA.", "facture"),
    ("Demande à Théodore Vigneau trente pour cent d’avance, adresse-lui la facture d’acompte.", "acompte"),
])
async def test_signature_de_la_carte_au_mail(client, monkeypatch, boite, phrase, genre):  # noqa: F811
    fil, creation = await proposer(client, monkeypatch, phrase, genre)
    mail, = (await accord(client, fil, creation)).json()["confirmations"]
    assert mail["arguments"]["to"] == ("theodore@exemple.test" if genre == "acompte" else "berenice@exemple.test")
    assert ("554,40" if genre == "acompte" else "794,00") in mail["arguments"]["_piece_ecran"]["montant"]
    corps = mail["arguments"]["body"]
    assert corps.endswith("Bien cordialement,\nInès Exemple") and corps.count("Inès Exemple") == 1
    assert all(v not in corps for v in ("Nina", FR, PAPIER))
    reprise, = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert reprise["arguments"] == mail["arguments"]
    boite.send_message.assert_not_called()
    assert "envoyé" in (await accord(client, fil, mail)).json()["result"]
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.body == corps and len(envoi.attachments) == 1


async def test_le_texte_fourni_garde_sa_signature(client, monkeypatch, boite):  # noqa: F811
    texte = MAIL["body"] + "\nÀ bientôt,\nL’équipe"
    _, fil, creation = await preparer(client, monkeypatch, "ensemble", mail={**MAIL, "body": texte})
    mail, = (await accord(client, fil, creation)).json()["confirmations"]
    assert mail["arguments"]["body"] == texte
    await accord(client, fil, mail, oui=False)
    boite.send_message.assert_not_called()


async def test_la_societe_du_pdf_si_le_nom_est_absent(client, monkeypatch, boite):  # noqa: F811
    fil, creation = await proposer(client, monkeypatch)
    monkeypatch.setattr(invoices, "get_cached_profile", lambda: user_profile.UserProfile(
        name="", company="Les Trois Épis", legal_form="SAS", share_capital="1000",
        address="Lyon", siret="99988877900009"))
    mail, = (await accord(client, fil, creation)).json()["confirmations"]
    assert mail["arguments"]["body"].endswith("Bien cordialement,\nLes Trois Épis")
    assert "Inès Exemple" not in mail["arguments"]["body"]
    await accord(client, fil, mail, oui=False)
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("nom", ["Inès\nAutre ligne", FR, "Inès 987 €", "DEV-2024-003"])
async def test_la_signature_ne_contourne_pas_les_verifications(client, monkeypatch, boite, nom):  # noqa: F811
    fil, creation = await proposer(client, monkeypatch)
    monkeypatch.setattr(invoices, "get_cached_profile", lambda: user_profile.UserProfile(
        name=nom, legal_form="EI", address="Lyon", siret="99988877900009"))
    reponse = (await accord(client, fil, creation)).json()
    assert reponse["status"] == "executed" and not reponse.get("confirmations")
    assert "Aucun mail préparé" in reponse["result"] and FR not in str(reponse)
    boite.send_message.assert_not_called()
