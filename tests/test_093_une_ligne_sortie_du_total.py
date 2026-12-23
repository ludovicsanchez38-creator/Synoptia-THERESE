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


def test_un_libelle_de_total_garde_sa_place(tmp_path):
    """Le modèle écrit « | | | Total HT | 528,00 € | » : le libellé s'imprimait en tête de ligne et devant le montant."""
    corps = "| Mug | 48 | 11,00 € | 528,00 € |\n| | | Total HT | 528,00 € |\n| | | TVA 20 % | 105,60 € |\n| | | Total TTC | 633,60 € |"
    retoucher("docx", _bon(tmp_path / "b.docx"), _rangs(corps), tmp_path / "s.docx", message="le même pour l'agence : 48 mugs", comprise={"reprise": "autre_destinataire"})
    rangs = [[c.text for c in r.cells] for r in Document(str(tmp_path / "s.docx")).tables[0].rows]
    assert rangs[2:] == [["Total HT", "", "", "528,00 €"], ["TVA 20 %", "", "", "105,60 €"], ["Total TTC", "", "", "633,60 €"]] and rangs[1][0] == "Mug"


def test_un_article_reste_et_l_oubli_du_modele_ne_passe_pas(tmp_path):
    """Un article du premier tableau est toujours là : celui que le modèle a sauté reste aussi, et la réponse le dit."""
    d = Document(str(_bon(tmp_path / "b.docx")))
    ligne = d.tables[0].add_row()
    for case, texte in zip(ligne.cells, ["Emballage", "1", "20,00 €", "20,00 €"], strict=True):
        case.text = texte
    d.tables[0].rows[1]._tr.addnext(ligne._tr)
    d.tables[0].rows[3].cells[3].text = "1 040,00 €"
    d.save(tmp_path / "b.docx")
    corps = "| Emballage | 1 | 20,00 € | 20,00 € |\n| Mug | 48 | 11,00 € | 528,00 € |\n| Total HT | | | 548,00 € |"
    bilan = retoucher("docx", tmp_path / "b.docx", _rangs(corps), tmp_path / "s.docx", message="ajoute 48 mugs à 11 € ht", comprise={"reprise": "corriger"})
    assert "Bol, grès bleu" in extract_text(tmp_path / "s.docx") and any("Bol" in x for x in bilan.gardes)
