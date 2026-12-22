"""0.93 (Plateau, passe 6) : l'Excel des factures d'une cliente affichait cinq fois 10,96 € et 16,43 € de TVA, total 71,21 €
(ses factures font 71,23 €), et le SIRET de l'entreprise « 90 214 768 500 017 »."""
import openpyxl
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import lire_nombre, valeurs_des_formules
from app.services.skills.tva_au_centime import tva_au_centime
from app.services.skills.xlsx_generator import XlsxSkill
from app.services.tool_capabilities import capacites_outils

FACTURES = """| Date | Numéro | Total HT | TVA 5,5 % | Total TTC |
| --- | --- | --- | --- | --- |
| 02/07/2026 | FACT-2026-002 | 199,20 € | =C2*0.055 | =C2+D2 |
| 02/08/2026 | FACT-2026-008 | 199,20 € | =C3*0.055 | =C3+D3 |
| 02/12/2026 | FACT-2026-032 | 298,80 € | =C4*0.055 | =C4+D4 |
| Total |  | =SUM(C2:C4) | =SUM(D2:D4) | =SUM(E2:E4) |"""


async def test_le_total_de_tva_fait_la_somme_de_ce_qu_on_lit(tmp_path):
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Factures", content=FACTURES))
    classeur = openpyxl.load_workbook(resultat.file_path)
    feuille, valeurs = classeur.worksheets[0], valeurs_des_formules(classeur)
    tva = [valeurs[c.parent.title, c.row, c.column] for r in feuille.iter_rows() for c in r if isinstance(c.value, str) and c.value.startswith("=ROUND(")]
    assert tva == [10.96, 10.96, 16.43]
    total = next(r for r in feuille.iter_rows() if r[0].value == "Total")
    assert round(valeurs[feuille.title, total[3].row, 4], 4) == 38.35 and round(valeurs[feuille.title, total[4].row, 5], 4) == 735.55


@pytest.mark.parametrize(("titre", "formule", "attendu"), [
    ("TVA", "=B2*0.2", "=B2*0.2"), ("TVA", "=B3*0.055", "=ROUND(B3*0.055,2)"), ("TVA 5,5 %", "=B3*5.5%", "=ROUND(B3*5.5%,2)"),
    ("Taux de TVA", "=B3*0.055", "=B3*0.055"), ("Perte", "=B3*0.055", "=B3*0.055"),
])
def test_seule_une_tva_qui_deborde_du_centime_s_arrondit(titre, formule, attendu):
    w = openpyxl.Workbook()
    for case, valeur in (("A1", "HT"), ("B1", "HT"), ("C1", titre), ("B2", 100), ("B3", 199.2), ("C3", formule)):
        w.active[case] = valeur
    tva_au_centime(w)
    assert w.active["C3"].value == attendu


@pytest.mark.parametrize(("ecrit", "nombre"), [("90214768500017", False), ("123456789", False), ("12345678", True), ("1 250 000 000", True), ("250000000,50", True)])
def test_un_numero_ecrit_d_un_trait_reste_un_texte(ecrit, nombre):
    assert (lire_nombre(ecrit) is not None) is nombre


def test_ce_qu_il_me_doit():
    assert "les factures non payées seulement" in capacites_outils(["search_invoices"])
