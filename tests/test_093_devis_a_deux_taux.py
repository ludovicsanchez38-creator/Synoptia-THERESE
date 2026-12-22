"""0.93, Plateau (passe 4) : un devis court à deux taux de TVA tient sur une page."""
from pathlib import Path

import pypdf
import pytest
from app.services.invoice_pdf import InvoicePDFGenerator

EMETTEUR = {"name": "Ada Fictive", "company": "Jardins Inventés", "address": "1 rue des Essais, 04000 Digne", "legal_form": "SAS",
            "share_capital": "8000", "siret": "73282932000074", "tva_intra": "FR44732829320", "regime_tva": "normal"}


def _devis(tmp_path: Path, lignes: int) -> pypdf.PdfReader:
    detail = [{"description": f"Prestation {r}", "quantity": 10, "unit_price_ht": 32.0, "tva_rate": 10.0 if r % 2 else 20.0,
               "total_ht": 320.0, "total_ttc": 352.0 if r % 2 else 384.0} for r in range(lignes)]
    chemin = InvoicePDFGenerator(output_dir=str(tmp_path)).generate_invoice_pdf(
        invoice_data={"invoice_number": f"DEV-{lignes}", "document_type": "devis", "currency": "EUR", "issue_date": "2026-12-22", "due_date": "2027-01-21",
                      "status": "draft", "tva_applicable": True, "validite_jours": 30, "subtotal_ht": 320.0 * lignes, "total_tax": 48.0 * lignes,
                      "total_ttc": 368.0 * lignes, "notes": "", "lines": detail},
        contact_data={"name": "Bob Inventé", "company": "", "address": "3 allée des Essais, 04100 Manosque", "email": "", "phone": ""}, user_profile=EMETTEUR)
    return pypdf.PdfReader(chemin)


def test_deux_lignes_a_deux_taux_tiennent_sur_une_page(tmp_path):
    lu = _devis(tmp_path, 2)
    assert len(lu.pages) == 1 and "Mentions légales" in lu.pages[0].extract_text()


@pytest.mark.parametrize("lignes", [8, 30])
def test_un_devis_long_garde_ses_blancs(tmp_path, lignes):
    lu = _devis(tmp_path, lignes)
    assert len(lu.pages) >= 2 and "Mentions légales" in lu.pages[-1].extract_text()
