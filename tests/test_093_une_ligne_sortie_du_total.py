"""0.93 (Plateau, passe 10) : « refaire pour l'agence : 48 mugs » gardait les 120 bols du premier client. Vu à la mesure, corrigé après. Données inventées."""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from docx import Document

BON = [["Pièce", "Quantité", "Prix HT", "Total HT"], ["Bol, grès bleu", "120", "8,50 €", "1 020,00 €"], ["Total HT", "", "", "1 020,00 €"], ["TVA 20 %", "", "", "204,00 €"], ["Total TTC", "", "", "1 224,00 €"]]


def _bon(chemin: Path) -> Path:
    d = Document()
    d.add_paragraph("Bon de livraison")
    d.add_paragraph("Destinataire : La Boutique Inventée")
    t = d.add_table(rows=0, cols=4)
    for ligne in BON:
        for case, texte in zip(t.add_row().cells, ligne, strict=True):
            case.text = texte
    d.save(chemin)
    return chemin


def _rangs(corps: str) -> str:
    return "Bon de livraison\n\nDestinataire : Agence Fictive\n\n| Pièce | Quantité | Prix HT | Total HT |\n| --- | --- | --- | --- |\n" + corps


@pytest.mark.parametrize(("corps", "garde"), [
    ("| Mug | 48 | 11,00 € | 528,00 € |\n| Total HT | | | 528,00 € |\n| TVA 20 % | | | 105,60 € |\n| Total TTC | | | 633,60 € |", False),
    # Le total n'a pas bougé : la ligne oubliée par le modèle compte encore, elle reste.
    ("| Mug | 48 | 11,00 € | 528,00 € |\n| Total HT | | | 1 020,00 € |\n| TVA 20 % | | | 204,00 € |\n| Total TTC | | | 1 224,00 € |", True)])
def test_une_ligne_que_le_total_ne_compte_plus_s_en_va(tmp_path, corps, garde):
    """« Refaire pour l'agence : 48 mugs » gardait les 120 bols du premier client, au-dessus d'un total de 528 €."""
    bilan = retoucher("docx", _bon(tmp_path / "b.docx"), _rangs(corps), tmp_path / "s.docx", message="refaire pour l'agence : 48 mugs à 11 € ht", comprise={"reprise": "corriger"})
    assert ("Bol, grès bleu" in extract_text(tmp_path / "s.docx")) is garde and bool(bilan.gardes) is garde
