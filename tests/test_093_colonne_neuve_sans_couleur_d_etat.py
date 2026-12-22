"""0.93 (Plateau, passe 7) : « ajoute la marge » dans un stock dont la dernière colonne dit « Rupture » en rouge et « En stock » en vert.
La marge prenait ces couleurs, ligne à ligne : 21,26 € en rouge, sans raison. Données inventées."""
import openpyxl
from app.services.retouche.geste import retoucher
from openpyxl.styles import PatternFill

ETATS = ("C6E0B4", "FFE699", "F8CBAD", "C6E0B4")


def _stock(tmp_path):
    w = openpyxl.Workbook()
    f = w.active
    f.append(["Pièce", "Achat", "Vente", "État"])
    for rang, (nom, achat, vente, etat) in enumerate((("Kit", 10, 16, "En stock"), ("Batterie", 20, 32, "À commander"), ("Pneu", 30, 42, "Rupture"), ("Filtre", 4, 9, "En stock")), 2):
        f.append([nom, achat, vente, etat])
        for c in range(1, 4):
            if rang % 2:
                f.cell(rang, c).fill = PatternFill("solid", fgColor="FBE5D6")
        f.cell(rang, 4).fill = PatternFill("solid", fgColor=ETATS[rang - 2])
    w.save(tmp_path / "stock.xlsx")
    return tmp_path / "stock.xlsx"


def test_la_colonne_neuve_garde_les_bandes_et_pas_les_etats(tmp_path):
    contenu = ("| Pièce | Achat | Vente | État | Marge |\n| --- | --- | --- | --- | --- |\n| Kit | 10 | 16 | En stock | =C2-B2 |\n"
               "| Batterie | 20 | 32 | À commander | =C3-B3 |\n| Pneu | 30 | 42 | Rupture | =C4-B4 |\n| Filtre | 4 | 9 | En stock | =C5-B5 |")
    retoucher("xlsx", _stock(tmp_path), contenu, tmp_path / "s.xlsx", message="ajoute une colonne marge")
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [f.cell(r, 5).value for r in range(1, 6)] == ["Marge", "=C2-B2", "=C3-B3", "=C4-B4", "=C5-B5"]
    assert [f.cell(r, 5).fill.fgColor.rgb if f.cell(r, 5).fill.fill_type else "" for r in range(2, 6)] == ["", "00FBE5D6", "", "00FBE5D6"]
    assert [f.cell(r, 4).fill.fgColor.rgb for r in range(2, 6)] == ["00" + x for x in ETATS]
