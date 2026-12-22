"""0.93 (Plateau, passe 8) : « à mes prix habituels » : 9,00 € repris d'un devis resté en brouillon, contre 9,50 € sur cinq ans de factures."""
from datetime import datetime
from types import SimpleNamespace

from app.services.releve_facturation import prix_pratiques


def _piece(numero, prix, jour, genre="facture", statut="paid", libelle="Rouge 2024, bouteille 75 cl"):
    return SimpleNamespace(id=numero, invoice_number=numero, document_type=genre, status=statut, issue_date=jour, currency="EUR",
                           lines=[SimpleNamespace(description=libelle, unit_price_ht=prix, tva_rate=20)])


BROUILLON = _piece("DEV-9", 9.0, datetime(2026, 12, 22), "devis", "draft")
ENVOYE = _piece("DEV-8", 9.2, datetime(2026, 12, 20), "devis", "sent")
FACTURES = [_piece("FACT-1", 9.0, datetime(2024, 3, 1)), _piece("FACT-2", 9.5, datetime(2026, 10, 2))]


def test_ce_qui_est_facture_passe_avant_ce_qui_est_propose():
    lignes = prix_pratiques([BROUILLON, ENVOYE, *FACTURES], {}, "rouge").splitlines()
    assert "9.50 EUR" in lignes[0] and "FACT-2" in lignes[0] and "jamais facturé" in lignes[2] and "DEV-8" in lignes[2]
    assert not any("DEV-9" in ligne for ligne in lignes)


def test_un_brouillon_sert_faute_de_mieux():
    assert "DEV-9" in prix_pratiques([BROUILLON], {}, "rouge")
