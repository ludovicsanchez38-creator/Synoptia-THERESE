"""0.93 (décision de Ludo du 22/12) : le devis porte la place où le client donne son accord.

Sans elle, le client imprimait, cherchait où signer, et renvoyait un mail. Données inventées.
"""

import pytest
from app.services.invoice_pdf import InvoicePDFGenerator
from pypdf import PdfReader

ACCORD = "Bon pour accord, date et signature"
PROFIL = {"name": "Ada Fictive", "company": "Électricité Inventée", "address": "1 rue des Essais, 04000 Digne", "legal_form": "SARL",
          "share_capital": "8000", "siret": "73282932000074", "tva_intra": "FR44732829320"}


def _pages(tmp_path, *, lignes=1, **piece):
    donnees = {
        "invoice_number": "DEV-7", "document_type": "devis", "issue_date": "2026-12-22", "due_date": "2027-01-21", "status": "sent",
        "tva_applicable": True, "subtotal_ht": 100 * lignes, "total_tax": 20 * lignes, "total_ttc": 120 * lignes, "notes": "",
        "lines": [{"description": f"Prestation {r}", "quantity": 1, "unit_price_ht": 100, "tva_rate": 20, "total_ht": 100, "total_ttc": 120}
                  for r in range(lignes)], **piece}
    chemin = InvoicePDFGenerator(output_dir=str(tmp_path)).generate_invoice_pdf(donnees, {"name": "Bob"}, PROFIL)
    return [" ".join((page.extract_text() or "").split()) for page in PdfReader(chemin).pages]


@pytest.mark.parametrize("statut", ["draft", "sent", "accepted"])
def test_le_devis_se_signe_au_bas_de_sa_page(tmp_path, statut):
    pages = _pages(tmp_path, status=statut)
    assert len(pages) == 1 and pages[0].count(ACCORD) == 1
    assert "CONDITIONS" in pages[0] and "Mentions légales" in pages[0]


@pytest.mark.parametrize("genre", ["facture", "avoir"])
def test_une_facture_et_un_avoir_ne_se_signent_pas(tmp_path, genre):
    assert ACCORD not in " ".join(_pages(tmp_path, document_type=genre))


@pytest.mark.parametrize("lignes", [1, 5, 9, 14, 18, 25, 40])
def test_l_accord_reste_avec_les_conditions(tmp_path, lignes):
    """La place pour signer ne part jamais seule sur une page de plus."""
    derniere = _pages(tmp_path, lignes=lignes)[-1]
    assert ACCORD in derniere and "CONDITIONS" in derniere and "Mentions légales" in derniere


def test_des_conditions_tres_longues_ne_cassent_pas_le_devis(tmp_path):
    pages = _pages(tmp_path, payment_terms="un règlement échelonné selon l'avancement du chantier " * 80)
    texte = " ".join(pages)
    assert texte.count(ACCORD) == 1 and "Mentions légales" in texte
