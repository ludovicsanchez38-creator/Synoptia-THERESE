"""0.93, Plateau (passe 5) : « un Excel du CA par mois » affichait « ### » à la place des deux totaux. Ils viennent de
« ">="&A4 » et de « EDATE(A4,1) », que THÉRÈSE ne savait pas calculer : la colonne restait à sa largeur minimale."""
from datetime import datetime

import openpyxl
import pytest
from app.services.skills.apercu_classeur import valeur_affichee
from app.services.skills.formules_tableur import valeurs_des_formules
from app.services.skills.habillage_classeur import _largeurs

from tests.test_093_classeur_habille import _classeur

LIGNES = [("01/10/2026", 3335), ("15/10/2026", 3000), ("31/10/2026", 5000), ("01/11/2026", 700)]
DEMANDE = """## CA par mois
| Mois | Factures | CA HT (€) |
| --- | --- | --- |
| 01/10/2026 | =COUNTIFS('Détail'!$A$2:$A$5,">="&A2,'Détail'!$A$2:$A$5,"<"&EDATE(A2,1)) | =SUMIFS('Détail'!$B$2:$B$5,'Détail'!$A$2:$A$5,">="&A2,'Détail'!$A$2:$A$5,"<"&EDATE(A2,1)) |
| 01/11/2026 | =COUNTIFS('Détail'!$A$2:$A$5,">="&A3,'Détail'!$A$2:$A$5,"<"&EDATE(A3,1)) | =SUMIFS('Détail'!$B$2:$B$5,'Détail'!$A$2:$A$5,">="&A3,'Détail'!$A$2:$A$5,"<"&EDATE(A3,1)) |
| Total | =SUM(B2:B3) | =SUM(C2:C3) |

## Détail
| Date | HT (€) |
| --- | --- |
""" + "\n".join(f"| {jour} | {montant} |" for jour, montant in LIGNES)


@pytest.mark.parametrize("formule,attendu", [
    ('=COUNTIFS(B1:B3,">="&A1)', 3.0), ('=COUNTIFS(B1:B3,"<"&EDATE(A1,1))', 2.0), ('=SUMIFS(C1:C3,B1:B3,">"&EOMONTH(A1,0))', 40.0),
    ("=EDATE(A2,1)", 46081.0), ("=EOMONTH(A1,-1)", 46295.0), ('=">="&A1', ">=46296")])
def test_les_dates_se_calculent_comme_dans_un_tableur(formule, attendu):
    classeur = openpyxl.Workbook()
    feuille = classeur.active
    feuille["A1"], feuille["A2"] = datetime(2026, 10, 1), datetime(2026, 1, 31)
    for rang, (jour, montant) in enumerate([(datetime(2026, 10, 1), 10), (datetime(2026, 10, 31), 20), (datetime(2026, 11, 1), 40)], 1):
        feuille.cell(rang, 2, jour)
        feuille.cell(rang, 3, montant)
    feuille["D1"] = formule
    assert valeurs_des_formules(classeur)[(feuille.title, 1, 4)] == attendu


def test_une_date_calculee_se_lit_en_date():
    assert valeur_affichee(46296.0, "dd/mm/yyyy") == "01/10/2026" and valeur_affichee(12.0, "General") == "12"


async def test_le_total_tient_dans_sa_colonne(tmp_path):
    feuille = (await _classeur(tmp_path, DEMANDE))[1].worksheets[0]
    total = next(ligne for ligne in feuille.iter_rows() if ligne[0].value == "Total")
    assert feuille.column_dimensions[total[2].column_letter].width >= len("12 035,00 €") + 2


def test_un_resultat_inconnu_garde_la_place_d_un_montant():
    classeur = openpyxl.Workbook()
    classeur.active.append(["CA"])
    assert _largeurs(classeur.active, [2], [1], {(2, 1): "1 234 567,00 €"})[1] >= 16
