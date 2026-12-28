"""j-factures-013. Devis au forfait TTC puis remise, sans dates supposées."""

import pytest
from app.models.entities import Contact
from app.services.tool_capabilities import capacites_outils

from tests.test_092_relance_annoncee_sans_outil import _jouer, _noms_offerts, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils, ranger
from tests.test_093_devis_converti_par_la_conversation import _demander
from tests.test_094_corriger_brouillon import lire, pdf
from tests.test_094_pdf_au_mail import accord, boite  # noqa: F401

B12 = "Kévin Auber veut le tandem toute une semaine, je lui ai annoncé 210 € tout compris. Prépare-lui son devis"


def test_le_dernier_mail_ne_sert_qu_aux_donnees_necessaires():
    guide = capacites_outils(["create_invoice", "read_emails"])
    assert "tout compris" in guide and "unit_price_ttc" in guide
    assert "sans demander les dates" in guide
    assert "une quantité, une date ou une adresse" not in guide
    assert "Lis d'abord le dernier mail de ce client" in guide


@pytest.mark.parametrize("demande", [
    B12,
    "Pour la semaine en tandem de Kévin Auber, ce sera 210 € en tout, TVA comprise. Fais le devis.",
    "Devis Auber, tandem sept jours, forfait 210 euros TTC.",
    "Le tandem est pour Kévin Auber, chiffre-lui la semaine à 210 euros toutes taxes comprises sur un devis.",
])
async def test_le_prix_convenu_suffit_et_la_remise_reste_sur_le_devis(client, monkeypatch, boite, demande):  # noqa: F811
    (contact,) = await ranger(Contact(first_name="Kévin", last_name="Auber", address="12 rue du Port"))
    ligne = dict(description="Tandem, une semaine", quantity=1, unit_price_ttc=210, tva_rate=20)
    appels, carte, _ = await _demander(client, monkeypatch, demande, {
        "document_type": "devis", "lines": [ligne], "contact_id": contact})
    assert "create_invoice" in _noms_offerts(appels[0])
    outil = next(o["function"] for o in appels[0]["tools"] if o["function"]["name"] == "create_invoice")
    assert "tout compris" in str(outil)
    assert "sans demander les dates" in str(appels[0]["messages"])
    proposition = carte["confirmation"]
    args = proposition["arguments"]
    assert args["lines"] == [dict(description=ligne["description"], quantity=1, unit_price_ht=175, tva_rate=20)]
    assert not args.get("service_date") and not args.get("due_date")
    assert (await accord(client, carte["conversation_id"], proposition)).status_code == 200
    piece, = (await client.get("/api/invoices")).json()
    assert piece["total_ttc"] == 210 and not piece["service_date"]
    assert "210,00" in await pdf(piece["id"])
    correction = dict(quoi="devis", geste="modifier", cible=piece["invoice_number"], remise_pourcent=10)
    _, cartes, _ = await _jouer(client, monkeypatch, "Fais-lui 10 % de remise", [
        outils((OUTIL, correction)), flux_texte("Vérifie la remise.")])
    prop = cartes[OUTIL]
    assert "189,00" in prop["confirmation"]["arguments"]["apres"]
    assert (await accord(client, prop["conversation_id"], prop["confirmation"])).status_code == 200
    assert len((await client.get("/api/invoices")).json()) == 1
    assert (await lire(piece["id"])).total_ttc == 189 and "189,00" in await pdf(piece["id"])
    boite.send_message.assert_not_called()
