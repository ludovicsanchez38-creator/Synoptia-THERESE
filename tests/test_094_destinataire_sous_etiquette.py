"""Une étiquette et le destinataire dessous, dans des cases isolées au-dessus du tableau."""

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook


@pytest.mark.parametrize(("etiquette", "document", "message"), [
    ("Client", "Prêt de matériel", "Le même prêt pour Rémi Jouvet."),
    ("Destinataire", "Contrat de gravure", "Mets ce contrat au nom de Rémi Jouvet."),
    ("Locataire", "Bail", "Fais une copie du bail pour Rémi Jouvet."),
])
def test_le_nom_sous_son_etiquette(tmp_path, etiquette, document, message):
    w = Workbook()
    f = w.active
    f.append([document])
    f.append([etiquette])
    f.append(["Élise Touron"])
    f.merge_cells("A3:B3")
    f.append([])
    f.append(["Poste", "Quantité", "Montant"])
    f.append(["Option", 1, 49])
    src, dst = tmp_path / "document.xlsx", tmp_path / "copie.xlsx"
    w.save(src)
    nouveau = extract_text(src).replace("Élise Touron", "Rémi Jouvet")
    bilan = retoucher("xlsx", src, nouveau, dst, message=message, comprise={"reprise": "autre_destinataire"})
    assert extract_text(dst) == nouveau
    assert len(bilan.modifies) == 1
    assert load_workbook(dst).active["A3"].value == "Rémi Jouvet"
