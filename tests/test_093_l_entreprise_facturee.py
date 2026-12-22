"""0.93 (Plateau, passe 8) : l'export pour la comptable nommait la personne, jamais le restaurant facturé. Données inventées."""
from datetime import datetime
from types import SimpleNamespace

from app.services import releve_facturation as releve


def _piece(numero, nom, societe, ht=100.0):
    jour = datetime(2026, 11, 3)
    return SimpleNamespace(
        id=numero, invoice_number=numero, client_name=nom, client_company=societe, document_type="facture", status="sent", issue_date=jour, due_date=jour,
        payment_date=None, subtotal_ht=ht, total_tax=ht * 0.2, total_ttc=ht * 1.2, currency="EUR",
        tva_applicable=True, lines=[SimpleNamespace(tva_rate=20, total_ht=ht, total_ttc=ht * 1.2)])


def test_l_entreprise_se_dit_avec_la_personne():
    assert releve.nom_du_client(_piece("F1", "Sylvie Lorin", "La Table du Port"), None) == "La Table du Port (Sylvie Lorin)"
    assert releve.nom_du_client(_piece("F2", "Paul Bertin", None), None) == "Paul Bertin"
    assert releve.nom_du_client(_piece("F3", "Mairie de Volonne", "Mairie de Volonne"), None) == "Mairie de Volonne"


def test_l_export_porte_une_colonne_entreprise():
    pieces = [_piece("FACT-1", "Sylvie Lorin", "La Table du Port"), _piece("FACT-2", "Paul Bertin", None)]
    lignes = releve.tableau(pieces, {p.id: releve.nom_du_client(p, None) for p in pieces}).splitlines()
    assert lignes[0].endswith("| Entreprise |") and lignes[2].endswith("| La Table du Port |") and "| Sylvie Lorin | 100.00 |" in lignes[2]
    assert len({ligne.count("|") for ligne in lignes}) == 1
    assert "Entreprise" not in releve.tableau(pieces[1:], {"FACT-2": "Paul Bertin"})
