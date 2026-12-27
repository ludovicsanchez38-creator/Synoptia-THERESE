"""j-factures-004. Dans la conversation, le profil est la seule source du compte."""

from types import SimpleNamespace

import pytest
from app.routers import invoices
from app.services import brouillon_facture, changements, user_profile
from app.services.tool_capabilities import capacites_outils
from app.services.tool_selection import domaines_demandes

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, preparer
from tests.test_094_corriger_brouillon import POSE, brouillon, lire
from tests.test_094_iban import BE, FR, PAPIER, enregistrer
from tests.test_094_pdf_au_mail import MESSAGE, boite, creer  # noqa: F401


def test_la_question_sur_l_iban_dirige_vers_le_profil():
    demande = SimpleNamespace(role="user", content="Où saisir mon IBAN ?")
    assert "factures" in domaines_demandes([demande])
    aide = capacites_outils(["create_invoice"])
    assert "IBAN" in aide and "Paramètres" in aide and "Profil" in aide and "jamais sur un devis" in aide


@pytest.mark.parametrize("champs", [
    {"notes": f"Virement sur {BE}"},
    {"purchase_order": f"IBAN {PAPIER.lower()}"},
    {"lines": [{**POSE, "description": "Pose, virement FR15 2004 1010 0505 0001 3M02 606"}]},
    {"iban": BE},
    {"client_address": f"Chez Zoé, règlement au {BE}"},
    {"notes": "IBAN FR14 2004 1010 0505"},
])
def test_un_numero_dicte_par_le_modele_ne_passe_pas_dans_le_brouillon(champs):
    _, refus = brouillon_facture.preparer({"document_type": "devis", "lines": [POSE], **champs})
    assert refus and "Profil" in refus and "IBAN" in refus
    assert BE not in refus and "2004" not in refus


def test_une_reference_chantier_et_la_mention_du_mode_de_paiement_restent_possibles():
    notes = "Virement sur l’IBAN de la facture sous 30 jours. Pose de 14 fenêtres."
    arguments, refus = brouillon_facture.preparer({
        "document_type": "facture", "lines": [POSE], "notes": notes, "purchase_order": "FR2026-1234",
    })
    assert not refus and arguments["notes"] == notes


async def test_un_changement_de_libelle_ne_peut_pas_ajouter_un_second_compte(client):
    piece = await brouillon()
    with pytest.raises(changements.Refus, match="IBAN"):
        await preparer(quoi="devis", cible="Vidal", geste="modifier", ligne="Pose", description=f"Virement {BE}")
    assert (await lire(piece.id)).lines[0].description == "Pose"


async def test_une_seule_carte_apres_retrait_du_compte_invente_dans_le_mail(client, boite, monkeypatch):  # noqa: F811
    monkeypatch.setattr(invoices, "get_cached_profile", user_profile.get_cached_profile)
    await enregistrer(client, iban=FR)
    piece = await creer()
    mail = {**MESSAGE, "piece_facturation": piece.invoice_number}
    appels, cartes, _ = await _jouer(client, monkeypatch, "Envoie la facture à Zoé", [
        outils(("send_email", {**mail, "body": f"Virement sur {BE}."})),
        outils(("send_email", {**mail, "body": "L’IBAN figure sur la facture."})),
        flux_texte("Vérifie le mail et le PDF."),
    ])
    assert set(cartes) == {"send_email"}
    carte = cartes["send_email"]["confirmation"]
    assert carte["arguments"]["body"] == "L’IBAN figure sur la facture."
    assert BE not in str(carte) and FR not in str(carte)
    assert FR not in str(appels) and PAPIER not in str(appels)
    boite.send_message.assert_not_awaited()
