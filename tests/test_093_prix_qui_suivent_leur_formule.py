"""0.93 (Plateau, passe 7), BLOQUANT : « passe les prix d'achat à +3,5 % et ajoute la marge par pièce », avec Mistral Large.

Le prix de vente du classeur se calcule (achat x coefficient) : il montait à 146,97 €, pendant que la marge, écrite `=142.00-(88.75*1.035)`,
restait à 50,14 € et que la réponse disait « les prix de vente restent inchangés ». Rien ne le signalait. Données inventées."""
import openpyxl
import pytest
from app.services.retouche.geste import recu, retoucher

DEMANDE = "ajoute une colonne marge en euros par pièce et une ligne avec la marge totale du stock, et passe tous les prix d'achat à +3,5 %"


def _contenu(total: str) -> str:
    return f"""| Pièce | Prix d'achat HT | Coefficient | Prix de vente HT | Stock | Marge (€) |
| --- | --- | --- | --- | --- | --- |
| Kit de freins | =88.75*1.035 | 1.6 | 142.00 | 4 | =142.00-(88.75*1.035) |
| Batterie | =73.75*1.035 | 1.6 | 118.00 | 2 | =118.00-(73.75*1.035) |
| Filtre | =6.90*1.035 | 2.2 | 15.18 | 18 | =15.18-(6.90*1.035) |
| Marge totale du stock |  |  |  |  | {total} |"""


@pytest.fixture
def pieces(tmp_path):
    w = openpyxl.Workbook()
    f = w.active
    for ligne in (["Pièce", "Prix d'achat HT", "Coefficient", "Prix de vente HT", "Stock"], ["Kit de freins", 88.75, 1.6, "=ROUND(B2*C2,2)", 4],
                  ["Batterie", 73.75, 1.6, "=ROUND(B3*C3,2)", 2], ["Filtre", 6.9, 2.2, "=ROUND(B4*C4,2)", 18]):
        f.append(ligne)
    w.save(tmp_path / "pieces.xlsx")
    return tmp_path / "pieces.xlsx"


@pytest.mark.parametrize("total", ["=SUM((142.00-88.75*1.035)*4,(118.00-73.75*1.035)*2,(15.18-6.90*1.035)*18)", "428.60"])
def test_la_marge_et_son_total_suivent_le_fichier(pieces, tmp_path, total):
    bilan = retoucher("xlsx", pieces, _contenu(total), tmp_path / "s.xlsx", message=DEMANDE)
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [f.cell(r, 6).value for r in (2, 3, 4, 5)] == ["=D2-B2", "=D3-B3", "=D4-B4", "=SUMPRODUCT(F2:F4,E2:E4)"]
    assert bilan.suivis[0][0] == "Prix de vente HT de Kit de freins" and len(bilan.suivis) == 3
    dit = recu("pieces.xlsx", bilan)
    assert "les formules du fichier ont suivi" in dit and "142" in dit and "146,97" in dit and "et 1 autre" in dit


def test_un_total_mis_a_jour_par_le_modele_ne_se_signale_pas(pieces, tmp_path):
    contenu = _contenu("").replace("| =88.75*1.035 | 1.6 | 142.00 |", "| 100 | 1.6 | 160.00 |").replace("=73.75*1.035", "73.75").replace("=6.90*1.035", "6.90")
    sans_marge = "\n".join("|".join(x.split("|")[:6]) + "|" for x in contenu.splitlines()[:-1])
    bilan = retoucher("xlsx", pieces, sans_marge, tmp_path / "s.xlsx", message="passe le kit de freins à 100 € à l'achat")
    assert bilan.modifies and not bilan.suivis and not bilan.ecarts


def test_un_total_sans_rapport_reste_ce_qu_il_est(pieces, tmp_path):
    retoucher("xlsx", pieces, _contenu("999"), tmp_path / "s.xlsx", message=DEMANDE + ", total 999")
    assert openpyxl.load_workbook(tmp_path / "s.xlsx").active["F5"].value == 999
