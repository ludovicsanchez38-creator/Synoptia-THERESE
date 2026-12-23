"""0.93 (Plateau, passe 10) : « chaque pièce me coûte 3 % de plus, et dis-moi ma marge » : la réponse l'oubliait. Vu à la mesure, corrigé après. Données inventées."""
import json
from pathlib import Path

from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook


def _catalogue(chemin: Path) -> Path:
    w = Workbook()
    f = w.active
    for ligne in (["Pièce", "Coût", "Prix HT", "Marge", "Marge %"], ["Bol", 4.10, 8.5, "=C2-B2", "=D2/C2"], ["Mug", 5.20, 11, "=C3-B3", "=D3/C3"], ["Vase", 18, 48, "=C4-B4", "=D4/C4"]):
        f.append(ligne)
    for r in (2, 3, 4):
        f.cell(r, 5).number_format = "0.0%"
        for c in (2, 3, 4):
            f.cell(r, c).number_format = '#,##0.00" €"'
    w.save(chemin)
    return chemin


def test_un_taux_ecrit_fois_cent_n_est_pas_un_autre_resultat(tmp_path):
    """« 50,35 % et non 5040 % » s'affichait sous un fichier juste, et la réponse ne disait plus aucune marge."""
    texte = "| Pièce | Coût | Prix HT | Marge | Marge % |\n| --- | --- | --- | --- | --- |\n" + "\n".join(
        f"| {nom} | =ROUND({cout}*1.03,2) | {prix} | =ROUND(C{r}-B{r},2) | =ROUND(D{r}/C{r}*100,1) |" for r, (nom, cout, prix) in enumerate((("Bol", 4.10, 8.5), ("Mug", 5.20, 11), ("Vase", 18, 48)), 2))
    bilan = retoucher("xlsx", _catalogue(tmp_path / "c.xlsx"), texte, tmp_path / "s.xlsx", message="chaque pièce me coûte 3 % de plus, et dis-moi ma marge")
    assert not bilan.ecarts and "Bol : Coût 4,22 €, Marge 4,28 €, Marge % 50,35 %" in bilan.recalcules[0]
    assert load_workbook(tmp_path / "s.xlsx").active["D2"].value == "=C2-B2" and len(bilan.recalcules) == 3
    sans = retoucher("xlsx", tmp_path / "c.xlsx", extract_text(tmp_path / "c.xlsx"), tmp_path / "t.xlsx", message="relis-le")
    assert not sans.recalcules, json.dumps(sans.recalcules)
