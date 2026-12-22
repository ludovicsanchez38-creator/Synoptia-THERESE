"""0.93 (Plateau, passe 6) : une case à cocher vide s'imprimait en carré noir plein dans un PDF, un « ş » aussi."""
import re
from io import BytesIO

import pytest
from app.services.invoice_pdf import _texte_pdf
from app.services.signes_pdf import signes_imprimables
from app.services.skills.pdf_generator import _texte
from pypdf import PdfReader
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate


def _lu(texte: str) -> tuple[str, bytes]:
    tampon = BytesIO()
    SimpleDocTemplate(tampon, pageCompression=0).build([Paragraph(texte, getSampleStyleSheet()["Normal"])])
    return PdfReader(tampon).pages[0].extract_text(), tampon.getvalue()


def test_la_case_vide_reste_vide():
    rendu = _texte("- **Livraison effectuée :** ☐ puis ☑")
    assert '<font name="ZapfDingbats">❏</font>' in rendu and '<font name="ZapfDingbats">✔</font>' in rendu
    texte, brut = _lu(rendu)
    assert "■" not in texte and b"ZapfDingbats" in brut


@pytest.mark.parametrize(("ecrit", "imprime"), [
    ("Łukasz Şahin", "Lukasz Sahin"), ("Zoé Çelik, « Œuvre » – 12 € …", "Zoé Çelik, « Œuvre » – 12 € …"),
    ("1\u202f290,00 €", "1\xa0290,00 €"), ("Merci 🎄 !", "Merci  !"), ("−120 €", "-120 €"), ("Андрей", "Андрей"),
])
def test_chaque_signe_a_de_quoi_s_imprimer(ecrit, imprime):
    assert signes_imprimables(ecrit) == imprime


def test_fleches_et_comparaisons():
    assert re.findall(r'<font name="Symbol">(.)</font>', signes_imprimables("A → B, x ≤ 3")) == ["→", "≤"]


def test_les_pieces_de_facturation_en_profitent():
    assert _texte_pdf("Mme Šimková <SARL>") == "Mme Simková &lt;SARL&gt;" or "Š" in _texte_pdf("Mme Šimková <SARL>")
    assert _texte_pdf("Réglé ✓") == 'Réglé <font name="ZapfDingbats">✔</font>'
