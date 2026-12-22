"""0.93, Plateau (passe 4) : un classeur jamais ouvert dans un tableur se lit avec ses résultats.

Les fichiers de THÉRÈSE portent des formules sans valeur enregistrée : joints dans une
nouvelle conversation, leurs totaux se lisaient vides. Et une colonne masquée (la marge)
arrivait au modèle comme les autres. Données inventées.
"""
import openpyxl
from app.services.file_parser import extract_text
from app.services.retouche.classeur import retoucher_classeur
from app.services.retouche.commun import permis


def _classeur(chemin):
    w = openpyxl.Workbook()
    f = w.active
    f.title = "Ventes"
    for r in (["Produit", "Quantité", "Prix", "Total", "Marge"], ["Chaise", 4, 45, "=B2*C2", "=D2/3"], ["Table", 1, 260.5, "=B3*C3", "=D3*0.4"],
              ["Total", None, None, "=SUM(D2:D3)", "=SUM(E2:E3)"], ["Erreur", None, None, "=1/0", None]):
        f.append(r)
    f["D4"].number_format = '#,##0.00" €"'
    f.column_dimensions["E"].hidden = True
    w.create_sheet("Notes")["A1"] = "interne"
    w["Notes"].sheet_state = "hidden"
    w.save(chemin)
    return chemin


def test_les_totaux_se_lisent(tmp_path):
    lu = extract_text(_classeur(tmp_path / "v.xlsx")) or ""
    assert "Chaise | 4 | 45 | 180 | 60" in lu and "Table | 1 | 260.5 | 260.5 | 104.2" in lu
    assert "Total |  |  | 440,50 € | 164.2" in lu and "#DIV/0!" in lu


def test_ce_qui_est_masque_se_dit_au_modele(tmp_path):
    lu = extract_text(_classeur(tmp_path / "v.xlsx")) or ""
    assert "[Colonnes masquées dans ce fichier : E." in lu and lu.count("[Cette feuille est masquée.") == 1
    w = openpyxl.Workbook()
    w.active["A1"] = "rien"
    w.save(tmp_path / "w.xlsx")
    assert "masqué" not in (extract_text(tmp_path / "w.xlsx") or "")


def test_il_se_retouche_aussi(tmp_path):
    source = _classeur(tmp_path / "v.xlsx")
    texte = (extract_text(source) or "")
    assert not retoucher_classeur(source, texte, tmp_path / "s.xlsx").change()
    texte = texte.replace("Chaise | 4 | 45 | 180 | 60", "Chaise | 5 | 45 | 225 | 75").replace("440,50 € | 164.2", "485,50 € | 179.2")
    bilan = retoucher_classeur(source, texte, tmp_path / "s.xlsx", permis=permis("Mets 5 chaises"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx")["Ventes"]
    assert bilan.modifies == [("Chaise : 4", "5")] and not bilan.ecarts
    assert (f["B2"].value, f["D2"].value, f["D4"].value) == (5, "=B2*C2", "=SUM(D2:D3)") and f.column_dimensions["E"].hidden
