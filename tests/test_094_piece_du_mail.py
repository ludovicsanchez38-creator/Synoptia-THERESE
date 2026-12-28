"""j-factures-017. La référence du devis peut désigner la pièce demandée ou l’origine de la facture."""

import pytest

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_mail_acompte import ADRESSE, pieces
from tests.test_094_pdf_au_mail import accord, boite, lire  # noqa: F401


@pytest.mark.parametrize("texte,attendu", [
    ("Envoie le devis {devis} à Côme.", "devis"),
    ("Envoie à Côme l’acompte sur le devis {devis}.", "facture"),
    ("Il me faut l’avance du devis {devis} par mail pour Côme.", "facture"),
    ("Côme demande son acompte sur son devis {devis}. Envoie-le-lui.", "facture"),
    ("La facture est déjà partie, envoie à Côme le devis {devis}.", "devis"),
    ("Côme voudrait le devis {devis}, la facture attendra.", "devis"),
    ("Envoie le devis {devis} à Côme qui a payé sa facture.", "devis"),
    ("Côme voudrait relire {devis}. Fais-le suivre par courriel.", "devis"),
    ("Le devis {devis}, tu peux le transmettre à Côme ?", "devis"),
    ("J’ai retrouvé la facture. Pour Côme, joins le devis {devis} au mail.", "devis"),
    ("Envoie la facture d’acompte du devis {devis} à Côme.", "facture"),
    ("À propos de {devis}, Côme attend encore la facture pour son premier versement.", "facture"),
    ("La facture établie sur le devis {devis} doit partir chez Côme.", "facture"),
    ("Peux-tu lui faire suivre la facture pour les 40 % du devis {devis} ?", "facture"),
])
@pytest.mark.parametrize("propose", ["facture", "devis"])
async def test_le_numero_du_devis_ne_rend_pas_les_deux_pieces_interchangeables(
    client, boite, monkeypatch, texte, attendu, propose,  # noqa: F811
):
    devis, _, avance = await pieces(client, brouillon=True)
    piece = devis if propose == "devis" else avance
    mail = {"to": "client", "subject": "Votre document", "body": "Bonjour, voici la pièce demandée.",
            "piece_facturation": piece.invoice_number}
    _, cartes, _ = await _jouer(client, monkeypatch, texte.format(devis=devis.invoice_number), [
        outils(("send_email", mail)), flux_texte("Vérifie la pièce.")])
    if attendu == propose:
        assert set(cartes) == {"send_email"}
        confirmation = cartes["send_email"]["confirmation"]
        args = confirmation["arguments"]
        assert args["to"] == ADRESSE and args["_piece_ecran"]["genre"] == attendu
        assert (await accord(client, cartes["send_email"]["conversation_id"], confirmation, False)).json()["status"] == "cancelled"
    else:
        assert not cartes
    assert (await lire(avance.id)).status == (await lire(devis.id)).status == "draft"
    boite.send_message.assert_not_called()
