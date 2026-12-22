"""0.93, chasse « retouche » : le classeur d'une entreprise garde tout ce qu'Excel y a mis.

Le fichier passait par openpyxl, qui perdait en silence les zones de texte, les listes déroulantes
tirées d'une autre feuille, les barres de données, le texte à deux polices et les boutons. Les codes
postaux perdaient leur zéro, « Client | M. Fictif » au-dessus du tableau ne changeait jamais, et un
classeur à macros ne se lisait pas. Données inventées.
"""
import datetime as D
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import openpyxl
import pytest
import xlsxwriter
from app.services.file_parser import extract_text
from app.services.retouche.calcul import Calcul, EnErreur
from app.services.retouche.classeur import retoucher_classeur
from app.services.retouche.commun import permis
from openpyxl.styles import Font, PatternFill

_LISTE_2010 = (
    '<extLst><ext uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}" xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main">'
    '<x14:dataValidations count="1" xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"><x14:dataValidation type="list">'
    "<x14:formula1><xm:f>Tarif!$A$2:$A$4</xm:f></x14:formula1><xm:sqref>A6:A8</xm:sqref></x14:dataValidation></x14:dataValidations></ext></extLst>")


@pytest.fixture
def classeur(tmp_path: Path) -> Path:
    """Un devis à en-tête libre, un tarif et un stock en tableau nommé, écrits comme Excel les écrit."""
    chemin = tmp_path / "devis.xlsm"
    macro = tmp_path / "vba.bin"
    macro.write_bytes(b"macro fictive" * 40)
    w = xlsxwriter.Workbook(str(chemin))
    w.add_vba_project(str(macro))
    gras, euros, code, tel = (w.add_format(x) for x in ({"bold": True}, {"num_format": '#,##0.00 "€"'}, {"num_format": "00000"},
                                                        {"num_format": '0#" "##" "##" "##" "##'}))
    taux, heure, duree = (w.add_format({"num_format": x}) for x in ("0%", "hh:mm", "[h]:mm"))
    f, t, s = w.add_worksheet("Devis"), w.add_worksheet("Tarif"), w.add_worksheet("Stock")
    f.write_rich_string("A1", gras, "Devis type", w.add_format({"font_color": "red"}), " à relire")
    f.write_row("A2", ["Client", "M. Fictif"])
    f.write("A3", "Remise")
    f.write("B3", 0.05, taux)
    f.write_row("A5", ["Code", "Désignation", "Quantité", "Prix HT", "Total HT"], gras)
    for r, (c, q, prix, nom) in enumerate((("PI", 4, 390, "Porte"), ("VB", 6, 412, "Volet")), 5):
        f.write(r, 0, c)
        f.write_formula(r, 1, f"=VLOOKUP(A{r + 1},Tarif!$A$2:$C$4,2,FALSE)", None, nom)
        f.write(r, 2, q)
        f.write_formula(r, 3, f"=VLOOKUP(A{r + 1},Tarif!$A$2:$C$4,3,FALSE)", euros, prix)
        f.write_formula(r, 4, f"=C{r + 1}*D{r + 1}", euros, q * prix)
    f.write("D8", "Total HT", gras)
    f.write_formula("E8", "=SUM(E6:E7)", euros, 4032)
    f.write("D9", "Net HT", gras)
    f.write_formula("E9", "=E8*(1-B3)", euros, 3830.4)
    f.insert_textbox("G2", "Ne pas modifier les prix")
    f.insert_button("G8", {"macro": "Relancer", "caption": "Relancer"})
    f.conditional_format("E6:E7", {"type": "data_bar", "data_bar_2010": True})
    f.write_comment("C6", "À confirmer")
    f.print_area("A1:E9")
    f.protect("fictif")
    t.write_row("A1", ["Code", "Désignation", "Prix HT", "Téléphone", "Code postal", "Pose", "Durée"], gras)
    for r, (c, n, p, x) in enumerate((("PI", "Porte", 390, 4100), ("VB", "Volet", 412, 4300), ("FE", "Fenêtre", 470, 1000)), 1):
        t.write_row(r, 0, [c, n])
        t.write(r, 2, p, euros)
        t.write(r, 3, 492001100 + r, tel)
        t.write(r, 4, x, code)
        t.write_datetime(r, 5, D.time(8, 30), heure)
        t.write(r, 6, 80 / 24, duree)
    lignes = [["Vis", 18, 20], ["Colle", 9, 6]]
    s.add_table("A1:D4", {"name": "tblStock", "total_row": True, "data": lignes, "columns": [
        {"header": "Article", "total_string": "Total"}, {"header": "Quantité", "total_function": "sum"}, {"header": "Seuil"},
        {"header": "Manque", "formula": "=MAX(0,[@Seuil]-[@Quantité])"}]})
    for r, manque in ((1, 2), (2, 0)):
        s.write_formula(r, 3, "=MAX(0,tblStock[[#This Row],[Seuil]]-tblStock[[#This Row],[Quantité]])", None, manque)
    s.write_formula("B4", "=SUBTOTAL(109,[Quantité])", None, 27)
    c = w.add_chart({"type": "column"})
    c.add_series({"values": "=Devis!$E$6:$E$7", "categories": "=Devis!$B$6:$B$7"})
    s.insert_chart("F2", c)
    w.close()
    with ZipFile(chemin) as archive:
        pieces = {n: archive.read(n) for n in archive.namelist()}
    feuille = pieces["xl/worksheets/sheet1.xml"].decode()
    assert "<extLst>" in feuille
    pieces["xl/worksheets/sheet1.xml"] = feuille.replace("</extLst>", _LISTE_2010.removeprefix("<extLst>")).encode()
    with ZipFile(chemin, "w", ZIP_DEFLATED) as archive:
        for nom, contenu in pieces.items():
            archive.writestr(nom, contenu)
    return chemin


def _markdown(chemin: Path) -> str:
    """L'extrait lu par le modèle, en tableaux Markdown."""
    sortie = []
    for ligne in (extract_text(chemin) or "").split("\n"):
        if " | " in ligne:
            sortie.append(f"| {ligne} |")
            if not sortie[-2].startswith("|"):
                sortie.append("|" + " --- |" * (ligne.count(" | ") + 1))
        else:
            sortie.append(ligne)
    return "\n".join(sortie)


def _pieces(chemin: Path) -> dict[str, bytes]:
    with ZipFile(chemin) as archive:
        return {n: archive.read(n) for n in archive.namelist()}


def _objets(chemin: Path) -> dict[str, int]:
    pieces = _pieces(chemin)
    feuille = pieces["xl/worksheets/sheet1.xml"]
    dessin = b"".join(c for n, c in pieces.items() if n.startswith("xl/drawings/"))
    return {
        "zone de texte": dessin.count(b"Ne pas modifier les prix"), "bouton": dessin.count(b"Relancer"), "macro": len(pieces["xl/vbaProject.bin"]),
        "liste d'une autre feuille": feuille.count(b"<x14:dataValidation "), "barres 2010": feuille.count(b"<x14:cfRule "),
        "deux polices": pieces["xl/sharedStrings.xml"].count(b"<r>"), "protection": feuille.count(b"<sheetProtection "),
        "graphique": dessin.count(b"graphicFrame>"), "commentaire": sum("comments" in n for n in pieces)}


def _montre(chemin: Path) -> dict[str, object]:
    return {f"{f.title}!{c.coordinate}": c.value for f in openpyxl.load_workbook(chemin, data_only=True) for r in f.iter_rows() for c in r
            if c.value not in (None, "")}


def _recalcule(chemin: Path) -> dict[str, object]:
    w = openpyxl.load_workbook(chemin)
    calcul = Calcul(w)
    rendu = {}
    for f in w.worksheets:
        for c in (c for r in f.iter_rows() for c in r if isinstance(c.value, str) and c.value.startswith("=")):
            try:
                rendu[f"{f.title}!{c.coordinate}"] = calcul.valeur(f, c.row, c.column)
            except EnErreur as erreur:
                rendu[f"{f.title}!{c.coordinate}"] = str(erreur)
    return rendu


def test_un_classeur_a_macros_se_lit_comme_il_s_affiche(classeur):
    lu = extract_text(classeur) or ""
    assert "PI | Porte | 390,00 € | 04 92 00 11 01 | 04100 | 08:30 | 80:00" in lu


def test_relu_tel_quel_rien_ne_bouge(classeur, tmp_path):
    bilan = retoucher_classeur(classeur, _markdown(classeur), tmp_path / "s.xlsm")
    assert not bilan.change() and not bilan.gardes and not bilan.ecarts and not bilan.avis, bilan
    avant, apres = _pieces(classeur), _pieces(tmp_path / "s.xlsm")
    assert {n for n in avant if avant[n] != apres.get(n)} == set()
    assert _montre(tmp_path / "s.xlsm") == _montre(classeur) and _objets(tmp_path / "s.xlsm") == _objets(classeur)


@pytest.mark.parametrize(("demande", "avant", "apres", "case", "valeur"), [
    ("Le client est Mme Aubert", "| Client | M. Fictif", "| Client | Mme Aubert", "Devis!B2", "Mme Aubert"),
    ("Passe la remise à 10 %", "| Remise | 5 %", "| Remise | 10 %", "Devis!B3", 0.1),
    ("Mets huit volets", "| VB | Volet | 6 |", "| VB | Volet | 8 |", "Devis!C7", 8),
    ("Le volet passe à 430 €", "| VB | Volet | 412,00 € |", "| VB | Volet | 430,00 € |", "Tarif!C3", 430),
    ("Le code postal est 04210", "| 04300 |", "| 04210 |", "Tarif!E3", 4210),
    ("Son numéro est le 04 92 55 66 77", "04 92 00 11 02", "04 92 55 66 77", "Tarif!D3", 492556677),
    ("La pose commence à 9 h", "| 04100 | 08:30 |", "| 04100 | 9 h 00 |", "Tarif!F2", D.time(9)),
    ("Il reste 15 vis", "| Vis | 18 |", "| Vis | 15 |", "Stock!B2", 15),
])
def test_une_case_change_ou_qu_elle_soit(classeur, tmp_path, demande, avant, apres, case, valeur):
    texte = _markdown(classeur)
    assert avant in texte
    bilan = retoucher_classeur(classeur, texte.replace(avant, apres), tmp_path / "s.xlsm", permis=permis(demande))
    lues, origine = _montre(tmp_path / "s.xlsm"), _montre(classeur)
    assert lues[case] == valeur and len(bilan.modifies) == 1, bilan
    recalcule = _recalcule(tmp_path / "s.xlsm")
    # Les autres cases sont intactes, et chaque formule montre déjà son nouveau résultat.
    assert {k: v for k, v in lues.items() if k not in recalcule and k != case} == {k: v for k, v in origine.items() if k not in recalcule and k != case}
    assert {k: lues.get(k, "") for k in recalcule} == pytest.approx(recalcule)
    assert _objets(tmp_path / "s.xlsm") == _objets(classeur)


def test_une_ligne_de_plus_et_tout_la_suit(classeur, tmp_path):
    texte = _markdown(classeur).replace("| VB | Volet | 6 | 412,00 € | 2\u202f472,00 € |", "| VB | Volet | 6 | 412,00 € | 2 472,00 € |\n| FE | Fenêtre | 2 | 470,00 € | 940,00 € |")
    bilan = retoucher_classeur(classeur, texte, tmp_path / "s.xlsm", permis=permis("Ajoute deux fenêtres"))
    assert len(bilan.ajoutes) == 1 and _objets(tmp_path / "s.xlsm") == _objets(classeur)
    lues, pieces = _montre(tmp_path / "s.xlsm"), _pieces(tmp_path / "s.xlsm")
    assert (lues["Devis!B8"], lues["Devis!E8"], lues["Devis!E9"], lues["Devis!E10"]) == ("Fenêtre", 940, 4972, pytest.approx(4723.4))
    feuille, classeur_xml = pieces["xl/worksheets/sheet1.xml"].decode(), pieces["xl/workbook.xml"].decode()
    assert "<xm:sqref>A6:A9</xm:sqref>" in feuille and "Devis!$A$1:$E$10" in classeur_xml  # liste et zone d'impression
    graphique = next(c for n, c in pieces.items() if n.startswith("xl/charts/chart")).decode()
    assert "Devis!$E$6:$E$8" in graphique


def test_une_ligne_en_bas_du_tarif_est_trouvee_par_la_recherche(classeur, tmp_path):
    """Le tarif ajouté sous la dernière ligne restait hors de la plage de RECHERCHEV."""
    fin = next(x for x in _markdown(classeur).split("\n") if x.startswith("| FE |"))
    texte = _markdown(classeur).replace(fin, f"{fin}\n| BV | Brise-vue | 120,00 € | 04 92 00 11 09 | 04000 | 08:30 | 80:00 |")
    retoucher_classeur(classeur, texte, tmp_path / "s.xlsm", permis=permis("Ajoute le brise-vue au tarif"))
    w = openpyxl.load_workbook(tmp_path / "s.xlsm")
    assert w["Devis"]["D6"].value == "=VLOOKUP(A6,Tarif!$A$2:$C$5,3,FALSE)" and w["Tarif"]["E5"].value == 4000


def test_une_colonne_et_un_titre_dans_un_tableau_nomme(classeur, tmp_path):
    texte = _markdown(classeur).replace("| Article | Quantité | Seuil | Manque |", "| Article | Quantité | Seuil | Manque | Rayon |").replace(
        "| Vis | 18 | 20 | 2 |", "| Vis | 18 | 20 | 2 | B4 |").replace("| Colle | 9 | 6 | 0 |", "| Colle | 9 | 6 | 0 | A1 |")
    retoucher_classeur(classeur, texte, tmp_path / "s.xlsm", permis=permis("Ajoute une colonne rayon"))
    retoucher_classeur(tmp_path / "s.xlsm", _markdown(tmp_path / "s.xlsm").replace("| Seuil |", "| Stock minimum |"), tmp_path / "t.xlsm",
                       permis=permis("Renomme Seuil en Stock minimum"))
    tableau = next(c for n, c in _pieces(tmp_path / "t.xlsm").items() if n.startswith("xl/tables/")).decode()
    # Titre et nom de colonne vont ensemble : sinon Excel dit le fichier abîmé.
    assert re.findall(r'<tableColumn [^>]*name="([^"]+)"', tableau) == ["Article", "Quantité", "Stock minimum", "Manque", "Rayon"]
    assert 'ref="A1:E4"' in tableau and _montre(tmp_path / "t.xlsm")["Stock!D2"] == 2


@pytest.mark.parametrize(("valeur", "format_", "attendu"), [
    (4100, "00000", "04100"), (492003333, r"0#\ ##\ ##\ ##\ ##", "04 92 00 33 33"), (99100000000011, "000 000 000 00000", "991 000 000 00011"),
    (1250, "#,##0", None), (12, '0" jours"', None), (3.5, "00000", None), (7, "0", None), (38, "0%", None)])
def test_un_nombre_a_masque(valeur, format_, attendu):
    from app.services.retouche.affichage import masque_de_chiffres

    assert masque_de_chiffres(valeur, format_) == attendu


def test_une_duree_de_plus_d_un_jour():
    from app.services.retouche.affichage import heure_affichee

    assert heure_affichee(D.timedelta(days=3, hours=8)) == "80:00" and heure_affichee(D.time(8, 5)) == "08:05"


@pytest.fixture
def planning(tmp_path: Path) -> Path:
    w = xlsxwriter.Workbook(str(tmp_path / "planning.xlsx"))
    f, gris = w.add_worksheet("Planning"), w.add_format({"bg_color": "#BDD7EE", "align": "center"})
    jour = w.add_format({"num_format": "ddd dd"})
    f.merge_range("A1:F1", "Planning de janvier", w.add_format({"bold": True}))
    f.write("A2", "Équipe")
    for k in range(5):
        f.write_datetime(1, k + 1, D.datetime(2027, 1, 4 + k), jour)
    f.write("A3", "Ada")
    f.merge_range("B3:F3", "Congés", gris)
    f.write_row("A4", ["Bob", "Atelier", "Atelier", "Chantier", "Chantier", "Atelier"])
    f.write("A6", "Jours d'atelier")
    f.write_formula("B6", '=COUNTIF(B3:F4,"Atelier")', None, 3)
    w.close()
    return tmp_path / "planning.xlsx"


def test_une_case_sur_cinq_jours_se_lit_chaque_jour(planning, tmp_path):
    texte = _markdown(planning)
    assert "| Ada | Congés | Congés | Congés | Congés | Congés |" in texte and texte.count("Planning de janvier") == 1
    assert not retoucher_classeur(planning, texte, tmp_path / "s.xlsx").change()


def test_un_seul_jour_change_et_la_case_se_coupe_la(planning, tmp_path):
    texte = _markdown(planning).replace("Congés | Congés | Congés | Congés | Congés |", "Congés | Congés | Congés | Congés | Atelier |")
    bilan = retoucher_classeur(planning, texte, tmp_path / "s.xlsx", permis=permis("Ada est à l'atelier vendredi"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert {str(x) for x in f.merged_cells.ranges} == {"A1:F1", "B3:E3"} and (f["B3"].value, f["F3"].value) == ("Congés", "Atelier")
    assert _montre(tmp_path / "s.xlsx")["Planning!B6"] == 4 and len(bilan.modifies) == 1


def test_une_personne_de_plus_au_planning(planning, tmp_path):
    texte = _markdown(planning).replace("| Bob |", "| Zoé | Atelier | Atelier | Atelier | Atelier | Atelier |\n| Bob |")
    bilan = retoucher_classeur(planning, texte, tmp_path / "s.xlsx", permis=permis("Ajoute Zoé à l'atelier"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [f.cell(4, c).value for c in range(1, 7)] == ["Zoé", *["Atelier"] * 5] and len(bilan.ajoutes) == 1
    assert _montre(tmp_path / "s.xlsx")["Planning!B7"] == 8


def test_une_fiche_sans_en_tete(tmp_path):
    """« Nom | Valeur » sur dix lignes, sans tableau : elle partait au gabarit de THÉRÈSE."""
    w = openpyxl.Workbook()
    for x in (["Fiche chantier"], [], ["Client", "M. Fictif"], ["Adresse", "8 rue Inventée"], ["Montant HT", 1200], ["TVA", "=B5*0.2"], ["Remarque", "Accès par la cour"]):
        w.active.append(x)
    w.save(tmp_path / "fiche.xlsx")
    texte = ("| Fiche chantier | |\n| --- | --- |\n| | |\n| Client | Mme Aubert |\n| Adresse | 8 rue Inventée |\n| Téléphone | 04 92 00 00 00 |\n"
             "| Montant HT | 1 500 € |\n| TVA | 300 € |\n| Remarque | Accès par la cour |")
    bilan = retoucher_classeur(tmp_path / "fiche.xlsx", texte, tmp_path / "s.xlsx", permis=permis("C'est pour Mme Aubert, 04 92 00 00 00, 1500 €"))
    lues = _montre(tmp_path / "s.xlsx")
    assert [lues[f"Sheet!B{r}"] for r in range(3, 9)] == ["Mme Aubert", "8 rue Inventée", "04 92 00 00 00", 1500, 300, "Accès par la cour"]
    assert len(bilan.modifies) == 2 and len(bilan.ajoutes) == 1


def test_le_total_d_une_ligne_ne_prend_pas_la_ligne_ajoutee_dessous(tmp_path):
    """« Ajoute le carburant » sous les assurances : leur total annuel passait à la somme des deux lignes."""
    w = openpyxl.Workbook()
    f = w.active
    for x in (["Dépenses", "Janv.", "Févr.", "Total"], ["Loyer", 1450, 1450, "=SUM(B2:C2)"], ["Assurances", 2100, 0, "=SUM(B3:C3)"],
              ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)", "=SUM(D2:D3)"]):
        f.append(x)
    w.save(tmp_path / "budget.xlsx")
    texte = ("| Dépenses | Janv. | Févr. | Total |\n| --- | --- | --- | --- |\n| Loyer | 1450 | 1450 | 2900 |\n| Assurances | 2100 | 0 | 2100 |\n"
             "| Carburant | 600 | 600 | 1200 |\n| Total | 4150 | 2050 | 6200 |")
    bilan = retoucher_classeur(tmp_path / "budget.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Ajoute le carburant, 600 € par mois"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [f[f"D{r}"].value for r in range(2, 6)] == ["=SUM(B2:C2)", "=SUM(B3:C3)", "=SUM(B4:C4)", "=SUM(D2:D4)"]
    assert _montre(tmp_path / "s.xlsx")["Sheet!D5"] == 6200 and not bilan.ecarts


@pytest.fixture
def ordre(tmp_path: Path) -> Path:
    """Un ordre de réparation : pas d'en-tête de tableau, des étiquettes et des cases élargies partout."""
    w = xlsxwriter.Workbook(str(tmp_path / "ordre.xlsx"))
    f = w.add_worksheet("OR")
    euros, km = w.add_format({"num_format": '#,##0.00 "€"'}), w.add_format({"num_format": '#,##0" km"'})
    f.merge_range("A1:F1", "Garage fictif, ordre de réparation", w.add_format({"bold": True}))
    f.write("A3", "Client")
    f.merge_range("B3:C3", "Mme Inventée", w.add_format())
    f.write("D3", "Kilométrage")
    f.write("E3", 87450, km)
    f.merge_range("A5:C5", "Travaux", w.add_format())
    f.write_row("D5", ["Heures", "Taux", "Montant HT"])
    for r, (x, h, t) in enumerate((("Vidange", 0.8, 62), ("Plaquettes", 1.2, 62)), 5):
        f.merge_range(r, 0, r, 2, x, w.add_format())
        f.write(r, 3, h)
        f.write(r, 4, t, euros)
        f.write_formula(r, 5, f"=D{r + 1}*E{r + 1}", euros, h * t)
    f.write("E9", "Total HT")
    f.write_formula("F9", "=SUM(F6:F7)", euros, 124)
    w.close()
    return tmp_path / "ordre.xlsx"


def test_un_formulaire_se_retouche_sans_etre_refait(ordre, tmp_path):
    texte = _markdown(ordre)
    assert texte.count("Mme Inventée") == 1  # une case élargie pour faire de la place ne se répète pas
    assert not retoucher_classeur(ordre, texte, tmp_path / "s.xlsx").change()
    texte = texte.replace("Mme Inventée", "M. Blanc").replace("87450", "92 300").replace("| Vidange |  |  | 0.8 |", "| Vidange |  |  | 1 |")
    retoucher_classeur(ordre, texte, tmp_path / "s.xlsx", permis=permis("C'est pour M. Blanc, 92 300 km, la vidange a pris 1 heure"))
    lues = _montre(tmp_path / "s.xlsx")
    assert (lues["OR!B3"], lues["OR!E3"], lues["OR!D6"], lues["OR!F9"]) == ("M. Blanc", 92300, 1, pytest.approx(136.4))


@pytest.mark.parametrize(("ecrit", "demande", "attendu"), [
    ("0,85", "Relis", 0.8472), ("0,8472", "Relis", 0.8472), ("0,85", "Passe-le à 0,85", 0.85), ("1", "Une heure en tout", 1)])
def test_un_arrondi_n_est_pas_une_correction_sauf_s_il_est_demande(tmp_path, ecrit, demande, attendu):
    w = openpyxl.Workbook()
    for x in (["Travaux", "Heures"], ["Vidange", 0.8472], ["Pneus", 1.5]):
        w.active.append(x)
    w.save(tmp_path / "h.xlsx")
    retoucher_classeur(tmp_path / "h.xlsx", f"| Travaux | Heures |\n| --- | --- |\n| Vidange | {ecrit} |\n| Pneus | 1,5 |", tmp_path / "s.xlsx", permis=permis(demande))
    assert openpyxl.load_workbook(tmp_path / "s.xlsx").active["B2"].value == attendu


def test_une_ligne_de_plus_dans_un_formulaire(ordre, tmp_path):
    texte = _markdown(ordre).replace("| Plaquettes |  |  | 1.2 | 62,00 € | 74,40 € |", "| Plaquettes |  |  | 1.2 | 62 | =D7*E7 |\n| Bougies |  |  | 0.5 | 62 | =D8*E8 |")
    bilan = retoucher_classeur(ordre, texte, tmp_path / "s.xlsx", permis=permis("Ajoute les bougies, une demi-heure"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert (f["A8"].value, f["D8"].value, f["F8"].value, f["F10"].value) == ("Bougies", 0.5, "=D8*E8", "=SUM(F6:F8)")
    assert "A8:C8" in {str(x) for x in f.merged_cells.ranges} and len(bilan.ajoutes) == 1 and not bilan.modifies


def test_des_annees_en_en_tete_sous_un_titre_de_groupe(tmp_path):
    """« Réalisé | Prévu » au-dessus de « Poste | 2025 | 2026 | 2027 » : le tableau commence aux années."""
    w = openpyxl.Workbook()
    for x in (["Budget du club"], [], [None, "Réalisé", None, "Prévu"], ["Poste", 2025, 2026, 2027], ["Cotisations", 4200, 4480, 4800],
              ["Buvette", 860, 1120, 1200], ["Total", "=SUM(B5:B6)", "=SUM(C5:C6)", "=SUM(D5:D6)"]):
        w.active.append(x)
    w.active.merge_cells("B3:C3")
    w.save(tmp_path / "budget.xlsx")
    texte = ("| Budget du club | | | |\n| --- | --- | --- | --- |\n| | | | |\n| | | Réalisé | Prévu |\n| Poste | 2025 | 2026 | 2027 |\n"
             "| Cotisations | 4200 | 4480 | 4900 |\n| Buvette | 860 | 1120 | 1200 |\n| Tombola | | | 450 |\n| Total | =SUM(B5:B7) | =SUM(C5:C7) | =SUM(D5:D7) |")
    bilan = retoucher_classeur(tmp_path / "budget.xlsx", texte, tmp_path / "s.xlsx", permis=permis("4900 de cotisations, et une tombola à 450"))
    lues = _montre(tmp_path / "s.xlsx")
    assert (lues["Sheet!D5"], lues["Sheet!A7"], lues["Sheet!D7"], lues["Sheet!D8"]) == (4900, "Tombola", 450, 6550)
    assert len(bilan.modifies) == 1 and len(bilan.ajoutes) == 1 and not bilan.ecarts


def test_une_formule_de_nombres_s_ecrit_en_nombre_et_se_dit(tmp_path):
    """« Les ventes baissent de 10 % » : le modèle écrit « =19000*0.9 », et le reçu disait « aucun changement »."""
    w = openpyxl.Workbook()
    for x in (["Mois", "Ventes", "Pose", "Total"], ["Juin", 26000, 9000, "=B2+C2"], ["Juillet", 19000, 6400, "=B3+C3"]):
        w.active.append(x)
    w.save(tmp_path / "t.xlsx")
    texte = "| Mois | Ventes | Pose | Total |\n| --- | --- | --- | --- |\n| Juin | 26000 | 9000 | 35000 |\n| Juillet | =19000*0.9 | =C2*0.8 | 24300 |"
    bilan = retoucher_classeur(tmp_path / "t.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Baisse de 10 % en juillet, et la pose à 80 % de juin"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert (f["B3"].value, f["C3"].value) == (17100, "=C2*0.8")
    assert bilan.modifies == [("Juillet : 19000", "17100"), ("Juillet : 6400", "7200")]


@pytest.mark.parametrize("valeur", ["189,60", "=24*7.9", "=C5*7.9", ""])
def test_une_ligne_neuve_calcule_comme_ses_voisines(tmp_path, valeur):
    """La nouvelle référence gardait « =C5*7,9 » en dur, et « À commander » restait vide pour toujours."""
    w = openpyxl.Workbook()
    for x in (["Réf.", "Article", "Quantité", "Seuil", "Prix", "Valeur", "À commander"],
              ["V1", "Vis", 18, 20, 9.8, "=C2*E2", '=IF(C2<D2,"Oui","")'], ["C1", "Clous", 40, 20, 5, "=C3*E3", '=IF(C3<D3,"Oui","")'],
              ["T", "Tasseau", 62, 30, 11.5, "=C4*E4", '=IF(C4<D4,"Oui","")']):
        w.active.append(x)
    w.save(tmp_path / "stock.xlsx")
    texte = _markdown(tmp_path / "stock.xlsx") + f"\n| COL | Colle | 24 | 10 | 7,90 | {valeur} |  |"
    bilan = retoucher_classeur(tmp_path / "stock.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Ajoute la colle, 24 à 7,90"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert (f["F5"].value, f["G5"].value) == ("=C5*E5", '=IF(C5<D5,"Oui","")') and len(bilan.ajoutes) == 1


def test_la_couleur_d_un_planning_suit_le_mot(planning, tmp_path):
    texte = _markdown(planning).replace("Congés | Congés | Congés | Congés | Congés |", "Congés | Congés | Congés | Congés | Atelier |").replace(
        "| Bob |", "| Zoé | Congés | Atelier |  |  |  |\n| Bob |")
    retoucher_classeur(planning, texte, tmp_path / "s.xlsx", permis=permis("Ada est à l'atelier vendredi, Zoé en congés lundi puis à l'atelier"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [f[x].fill.fgColor.rgb if f[x].fill.fill_type else "" for x in ("B3", "F3", "B4", "C4", "D4")] == ["FFBDD7EE", "", "FFBDD7EE", "", ""]


@pytest.mark.parametrize("totaux", [("=SUM(E5:E6)", "=E7-E8"), ("8600", "6600")])
def test_une_annee_de_plus_dans_un_budget(tmp_path, totaux):
    """« Ajoute 2028, 3 % de plus que 2027 » : la colonne des écarts devenait 2028, avec les anciennes formules dessous."""
    w = openpyxl.Workbook()
    f = w.active
    for x in (["Budget du club"], [], [None, "Réalisé", None, "Prévu", None], ["Poste", 2025, 2026, "Écart 2026 / 2025"], ["Cotisations", 4000, 4500, "=(C5-B5)/B5"],
              ["Buvette", 860, 1000, "=(C6-B6)/B6"], ["Total", "=SUM(B5:B6)", "=SUM(C5:C6)", "=(C7-B7)/B7"], ["Assurance", 640, 1000, "=(C8-B8)/B8"],
              ["Résultat", "=B7-B8", "=C7-C8", "=(C9-B9)/B9"]):
        f.append(x)
    for r in range(5, 10):
        f[f"D{r}"].number_format = "0.0%"
    f.merge_cells("B3:C3")
    w.save(tmp_path / "budget.xlsx")
    texte = ("| Budget du club | | | | |\n| --- | --- | --- | --- | --- |\n| | | | | |\n| | Réalisé | | Prévu | |\n| Poste | 2025 | 2026 | 2028 | Écart 2026 / 2025 |\n"
             "| Cotisations | 4000 | 4500 | =C5*1.6 | 12,5 % |\n| Buvette | 860 | 1000 | 1400 | 16,3 % |\n"
             f"| Total | 4860 | 5500 | {totaux[0].replace('E', 'D')} | 13,2 % |\n| Assurance | 640 | 1000 | 2000 | 56,3 % |\n| Résultat | 4220 | 4500 | {totaux[1].replace('E', 'D')} | 6,6 % |")
    bilan = retoucher_classeur(tmp_path / "budget.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Ajoute une colonne 2028"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [f[f"D{r}"].value for r in range(4, 10)] == [2028, "=C5*1.6", 1400, "=SUM(D5:D6)", 2000, "=D7-D8"]
    assert f["E4"].value == "Écart 2026 / 2025" and f["E5"].value == "=(C5-B5)/B5" and f["E5"].number_format == "0.0%"
    assert not bilan.modifies and not bilan.ecarts and bilan.ajoutes == ["colonne « 2028 »"]


def test_le_titre_d_une_feuille_n_est_pas_le_nom_d_une_feuille_neuve(tmp_path):
    """« ## Novembre », puis « Recettes de novembre 2026 » : une seconde feuille de novembre était créée."""
    w = openpyxl.Workbook()
    w.remove(w.active)
    for mois, montant in (("Octobre", 4200), ("Novembre", 3900)):
        f = w.create_sheet(mois)
        for x in ([f"Recettes de {mois.lower()}"], [], ["Activité", "Séances", "Recettes"], ["Cours", 42, montant], ["Boutique", 16, 640], ["Total", "=SUM(B4:B5)", "=SUM(C4:C5)"]):
            f.append(x)
    w.save(tmp_path / "mois.xlsx")
    bloc = "## {m}\nRecettes de {n}\n\n| Activité | Séances | Recettes |\n| --- | --- | --- |\n| Cours | 42 | {c} |\n| Boutique | 16 | 640 |\n{s}| Total | {t} | {u} |\n\n"
    texte = bloc.format(m="Octobre", n="octobre", c=4200, s="", t=58, u=4840) + bloc.format(m="Novembre", n="novembre", c=3900, s="| Stages | 3 | 750 |\n", t=61, u=5290)
    bilan = retoucher_classeur(tmp_path / "mois.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Il manque les stages en novembre"))
    rendu = openpyxl.load_workbook(tmp_path / "s.xlsx")
    assert rendu.sheetnames == ["Octobre", "Novembre"] and rendu["Novembre"]["A6"].value == "Stages" and len(bilan.ajoutes) == 1
    assert _montre(tmp_path / "s.xlsx")["Novembre!C7"] == 5290 and not bilan.ecarts


def _trimestre(chemin, mois=("Novembre", "Décembre")):
    w = openpyxl.Workbook()
    w.remove(w.active)
    for m in mois:
        f = w.create_sheet(m)
        for x in ([f"Recettes de {m.lower()}"], [], ["Activité", "Séances", "Recettes", "Moyenne"], ["Cours", 42, 4200, "=C4/B4"],
                  ["Boutique", 16, 640, "=C5/B5"], ["Total", "=SUM(B4:B5)", "=SUM(C4:C5)"]):
            f.append(x)
        f["A1"].font = Font(size=16, bold=True)
        f["C4"].number_format = f["C5"].number_format = f["C6"].number_format = '#,##0" €"'
        f.column_dimensions["A"].width, f.row_dimensions[1].height = 31, 28
        f.merge_cells("A1:D1")
    f = w.create_sheet("Trimestre")
    for x in (["Quatrième trimestre"], [], ["Mois", "Recettes", "Part"], *([m, f"={m}!C6", f"=B{r}/B{4 + len(mois)}"] for r, m in enumerate(mois, 4)),
              ["Total", f"=SUM(B4:B{3 + len(mois)})"]):
        f.append(x)
    w.save(chemin)


@pytest.mark.parametrize("total", ["=SUM(C4:C5)", '=IF(COUNT(C4:C5)=0,"",SUM(C4:C5))'])
def test_une_feuille_de_plus_nait_comme_ses_soeurs(tmp_path, total):
    """« Ajoute Janvier, vide, et mets-la dans le récapitulatif » : la ligne de janvier lisait décembre,
    la feuille n'avait ni titre ni moyennes, et son total vide mettait le récapitulatif en erreur."""
    _trimestre(tmp_path / "t.xlsx")
    vide = "| Recettes de {m} | | | |\n| --- | --- | --- | --- |\n| | | | |\n| Activité | Séances | Recettes | Moyenne |\n"
    pleine = "| Cours | 42 | 4200 | =C4/B4 |\n| Boutique | 16 | 640 | =C5/B5 |\n| Total | =SUM(B4:B5) | =SUM(C4:C5) | |\n\n"
    texte = ("## Feuille : Novembre\n" + vide.format(m="novembre") + pleine + "## Feuille : Décembre\n" + vide.format(m="décembre") + pleine
             + "## Feuille : Janvier 2027\n" + vide.format(m="janvier 2027") + f"| Cours | | | |\n| Boutique | | | |\n| Total | =SUM(B4:B5) | {total} | |\n\n"
             "## Feuille : Trimestre\n| Quatrième trimestre | | |\n| --- | --- | --- |\n| | | |\n| Mois | Recettes | Part |\n| Novembre | =Novembre!C6 | =B4/$B$7 |\n"
             "| Décembre | =Décembre!C6 | =B5/$B$7 |\n| Janvier 2027 | ='Janvier 2027'!C6 | =IF(B6=\"\",\"\",B6/$B$7) |\n| Total | =SUM(B4:B6) | |")
    bilan = retoucher_classeur(tmp_path / "t.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Ajoute une feuille Janvier 2027 comme les autres, vide, et mets-la dans le récapitulatif"))
    w = openpyxl.load_workbook(tmp_path / "s.xlsx")
    neuve, recap = w["Janvier 2027"], w["Trimestre"]
    assert neuve["A1"].value == "Recettes de janvier 2027" and neuve["A1"].font.sz == 16 and w["Décembre"]["A1"].value == "Recettes de décembre"
    assert neuve["C6"].value == "=SUM(C4:C5)" and neuve["C4"].number_format == '#,##0" €"' and "C4/B4" in neuve["D4"].value
    assert neuve.column_dimensions["A"].width == 31 and neuve.row_dimensions[1].height == 28 and [str(x) for x in neuve.merged_cells.ranges] == ["A1:D1"]
    assert recap["A6"].value == "Janvier 2027" and recap["B6"].value == "='Janvier 2027'!C6"
    montre = _montre(tmp_path / "s.xlsx")
    assert montre["Trimestre!B6"] == 0 and montre["Trimestre!B7"] == 9680 and montre["Trimestre!C6"] == 0 and not bilan.modifies


def test_un_tri_change_l_ordre_pas_les_calculs(tmp_path):
    """« Trie du plus cher au moins cher » : le fichier gardait son ordre."""
    w = openpyxl.Workbook()
    f = w.active
    for x in (["Article", "Quantité", "Prix", "Total"], ["Vis", 10, 2, "=B2*C2"], ["Perceuse", 1, 180, "=B3*C3"], ["Peinture", 4, 35, "=B4*C4"], ["Total", None, None, "=SUM(D2:D4)"]):
        f.append(x)
    w.save(tmp_path / "stock.xlsx")
    texte = "| Article | Quantité | Prix | Total |\n| --- | --- | --- | --- |\n| Perceuse | 1 | 180 | 180 |\n| Peinture | 4 | 35 | 140 |\n| Vis | 10 | 2 | 20 |\n| Total | | | 340 |"
    bilan = retoucher_classeur(tmp_path / "stock.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Trie du plus cher au moins cher"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [[c.value for c in r] for r in f["A2:D5"]] == [["Perceuse", 1, 180, "=B2*C2"], ["Peinture", 4, 35, "=B3*C3"], ["Vis", 10, 2, "=B4*C4"], ["Total", None, None, "=SUM(D2:D4)"]]
    assert _montre(tmp_path / "s.xlsx")[f"{f.title}!D2"] == 180 and len(bilan.modifies) == 1 and not bilan.ajoutes and not bilan.gardes


def test_un_bloc_de_plus_ne_prend_pas_l_habit_du_sous_total(tmp_path):
    """« Ajoute la cuisine » après « Sous-total escalier » : ses lignes étaient en gras sur fond vert,
    et leur montant gardait le prix écrit en dur."""
    w = openpyxl.Workbook()
    f = w.active
    for x in (["Pièce", "Travaux", "Quantité", "Prix", "Montant"], ["Salon", "Murs", 42, 9.5, "=C2*D2"], [None, "Plafond", 24, 16, "=C3*D3"], [None, "Sous-total salon", None, None, "=SUM(E2:E3)"],
              [], [None, None, None, "Total HT", "=E4"]):
        f.append(x)
    for c in range(1, 6):
        f.cell(4, c).font, f.cell(4, c).fill = Font(bold=True), PatternFill("solid", fgColor="E8EFEA")
    w.save(tmp_path / "devis.xlsx")
    texte = ("| Pièce | Travaux | Quantité | Prix | Montant |\n| --- | --- | --- | --- | --- |\n| Salon | Murs | 42 | 9,5 | 399 |\n| | Plafond | 24 | 16 | 384 |\n| | Sous-total salon | | | 783 |\n"
             "| Cuisine | Murs | 18 | 9,5 | =C5*9.5 |\n| | Plafond | 10 | 16 | 160 |\n| | Sous-total cuisine | | | =SUM(E5:E6) |\n| | | | | |\n| | | | Total HT | =E4+E7 |")
    bilan = retoucher_classeur(tmp_path / "devis.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Ajoute la cuisine : murs 18 m² à 9,50 € et plafond 10 m² à 16 €"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [f[f"E{r}"].value for r in range(5, 8)] == ["=C5*D5", "=C6*D6", "=SUM(E5:E6)"] and len(bilan.ajoutes) == 3
    assert [bool(f[f"B{r}"].font.b) for r in range(2, 8)] == [False, False, True, False, False, True]
    assert [f[f"B{r}"].fill.fill_type for r in range(4, 8)] == ["solid", None, None, "solid"]
    assert _montre(tmp_path / "s.xlsx")[f"{f.title}!E9"] == 783 + 331


def test_la_meme_note_vide_garde_sa_forme_et_ses_calculs(tmp_path):
    """« La même pour janvier, vide » : tout le fichier était refait au gabarit de THÉRÈSE."""
    w = openpyxl.Workbook()
    f = w.active
    for x in (["Note de frais de décembre 2026"], ["Salarié", "Yanis Inventé", None, "Barème", 0.603], [], ["Date", "Objet", "Km", "Montant"], ["02/12", "Chantier Digne", 124, "=C5*$E$2"],
              ["03/12", "Déjeuner", None, 38.5], ["09/12", "Chantier Gap", 210, "=C7*$E$2"], ["Total", None, "=SUM(C5:C7)", "=SUM(D5:D7)"]):
        f.append(x)
    w.save(tmp_path / "note.xlsx")
    texte = ("| Note de frais de janvier 2027 | | | | |\n| --- | --- | --- | --- | --- |\n| Salarié | Yanis Inventé | | Barème | 0,603 |\n| | | | | |\n| Date | Objet | Km | Montant | |\n"
             + "| | | | | |\n" * 6 + "| Total | | =SUM(C6:C11) | =SUM(D6:D11) | |")
    bilan = retoucher_classeur(tmp_path / "note.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Prépare la même note pour janvier 2027, vide, même barème"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert f["A1"].value == "Note de frais de janvier 2027" and f["B2"].value == "Yanis Inventé" and f["E2"].value == 0.603
    assert [[c.value for c in r] for r in f["A5:D8"]] == [[None, None, None, "=C5*$E$2"], [None] * 4, [None, None, None, "=C7*$E$2"], ["Total", None, "=SUM(C5:C7)", "=SUM(D5:D7)"]]
    assert len(bilan.retires) == 3 and _montre(tmp_path / "s.xlsx")[f"{f.title}!D8"] == 0


@pytest.mark.parametrize(("demande", "vide"), [("Efface le téléphone de Mme Blanc", True), ("Vide la colonne Téléphone", True), ("Mme Blanc habite Digne", False)])
def test_une_case_a_effacer_s_efface(tmp_path, demande, vide):
    w = openpyxl.Workbook()
    for x in (["Nom", "Ville", "Téléphone"], ["Mme Blanc", "Digne", "06 00 00 00 01"], ["M. Coste", "Riez", "06 00 00 00 02"]):
        w.active.append(x)
    w.save(tmp_path / "clients.xlsx")
    texte = "| Nom | Ville | Téléphone |\n| --- | --- | --- |\n| Mme Blanc | Digne | |\n| M. Coste | Riez | 06 00 00 00 02 |"
    bilan = retoucher_classeur(tmp_path / "clients.xlsx", texte, tmp_path / "s.xlsx", permis=permis(demande))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert (f["C2"].value is None) is vide and bool(bilan.retires) is vide and f["C3"].value == "06 00 00 00 02"


def test_un_devis_devient_une_facture(tmp_path):
    """« Fais-en une facture datée du 22 décembre » : le fichier rendu était une copie, titre compris."""
    w = openpyxl.Workbook()
    f = w.active
    for x in (["PEINTURES FICTIVES"], ["Devis D-2026-118 du 15 décembre 2026, valable deux mois"], ["Client : Mme Roubaud"], [], ["Travaux", "Montant"], ["Murs", 399], ["Plafond", 384], ["Total", "=B6+B7"]):
        f.append(x)
    w.save(tmp_path / "devis.xlsx")
    texte = "| PEINTURES FICTIVES | |\n| --- | --- |\n| Facture F-2026-120 du 22 décembre 2026 | |\n| Client : Mme Roubaud | |\n| | |\n| Travaux | Montant |\n| Murs | 399 |\n| Plafond | 384 |\n| Total | =B6+B7 |"
    bilan = retoucher_classeur(tmp_path / "devis.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Fais-en une facture datée du 22 décembre 2026, numéro F-2026-120, même contenu"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [f[f"A{r}"].value for r in (1, 2, 3)] == ["PEINTURES FICTIVES", "Facture F-2026-120 du 22 décembre 2026", "Client : Mme Roubaud"] and len(bilan.modifies) == 1


def test_le_meme_devis_pour_un_autre_client_sans_une_piece(tmp_path):
    """« Le même pour M. Aubert, sans la chambre » : le nom du premier client restait, et la chambre aussi."""
    w = openpyxl.Workbook()
    f = w.active
    for x in (["Client : Mme Hélène Roubaud, 8 rue Droite, 04500 Riez"], [], ["Pièce", "Travaux", "Montant"], ["Salon", "Murs", 399], [None, "Plafond", 384], ["Chambre", "Murs", 294], [None, "Vert sauge", 480],
              [None, "Sous-total chambre", "=SUM(C6:C7)"], ["Total", None, "=C4+C5+C8"]):
        f.append(x)
    w.save(tmp_path / "devis.xlsx")
    texte = "Client : M. Paul Aubert, 12 place Colbert, 04000 Digne\n\n| Pièce | Travaux | Montant |\n| --- | --- | --- |\n| Salon | Murs | 399 |\n| | Plafond | 384 |\n| Total | | =C2+C3 |"
    bilan = retoucher_classeur(tmp_path / "devis.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Fais le même pour M. Paul Aubert, 12 place Colbert, 04000 Digne, sans la chambre"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert f["A1"].value == "Client : M. Paul Aubert, 12 place Colbert, 04000 Digne" and [f[f"B{r}"].value for r in (4, 5)] == ["Murs", "Plafond"]
    assert f["A6"].value == "Total" and _montre(tmp_path / "s.xlsx")[f"{f.title}!C6"] == 783 and len(bilan.retires) == 3 and not bilan.gardes


def test_un_en_tete_invente_pour_une_fiche_sans_en_tete_ne_s_ajoute_pas(tmp_path):
    """« | Indicateur | Valeur | » au-dessus d'une fiche qui n'en a pas : tout le classeur était refait, puis refusé."""
    w = openpyxl.Workbook()
    f = w.active
    f.title = "Base"
    for x in (["Nom", "Prix", "Actif"], ["Mme Blanc", 29, "Oui"], ["M. Coste", 45, "Oui"], ["M. Fabre", 19, "Non"]):
        f.append(x)
    for x in (["Abonnés actifs", '=COUNTIF(Base!C2:C4,"Oui")'], ["Recette", '=SUMIF(Base!C2:C4,"Oui",Base!B2:B4)'], ["Prix le plus haut", "=MAX(Base!B2:B4)"]):
        w["Bilan"].append(x) if "Bilan" in w.sheetnames else w.create_sheet("Bilan").append(x)
    w.save(tmp_path / "base.xlsx")
    texte = ("## Feuille : Base\n\n| Nom | Prix | Actif |\n| --- | --- | --- |\n| Mme Blanc | 29 | Oui |\n| M. Coste | 45 | Non |\n| M. Fabre | 19 | Non |\n\n"
             '## Feuille : Bilan\n\n| Indicateur | Valeur |\n| --- | --- |\n| Abonnés actifs | =COUNTIF(Base!C2:C4,"Oui") |\n| Recette | =SUMIF(Base!C2:C4,"Oui",Base!B2:B4) |\n| Prix le plus haut | =MAX(Base!B2:B4) |')
    bilan = retoucher_classeur(tmp_path / "base.xlsx", texte, tmp_path / "s.xlsx", permis=permis("M. Coste n'est plus actif"))
    montre = _montre(tmp_path / "s.xlsx")
    assert montre["Bilan!A1"] == "Abonnés actifs" and montre["Bilan!B2"] == 29 and len(bilan.modifies) == 1 and not bilan.ajoutes


def test_un_changement_demande_avec_un_fichier_porte_sur_ce_fichier():
    """« Ajoute une cliente », fichier joint : elle partait dans les contacts, et le fichier ne changeait pas."""
    from app.routers.chat import BLOC_PIECES_JOINTES

    assert "porte sur CE fichier" in BLOC_PIECES_JOINTES and "generate_document" in BLOC_PIECES_JOINTES


def test_une_remise_en_euros_a_la_place_d_un_pourcentage(tmp_path):
    """« Une remise de 100 € au lieu des 5 % » : la formule restait à 5 %."""
    w = openpyxl.Workbook()
    f = w.active
    for x in (["Travaux", "Quantité", "Prix", "Montant"], ["Murs", 40, 10, "=B2*C2"], ["Plafond", 20, 30, "=B3*C3"], ["Total HT", None, None, "=SUM(D2:D3)"], ["Remise", None, 0.05, "=-D4*C5"], ["Net", None, None, "=D4+D5"]):
        f.append(x)
    f["C5"].number_format = "0%"
    w.save(tmp_path / "devis.xlsx")
    texte = "| Travaux | Quantité | Prix | Montant |\n| --- | --- | --- | --- |\n| Murs | 40 | 10 | 400 |\n| Plafond | 20 | 30 | 600 |\n| Total HT | | | 1000 |\n| Remise | | | -100 |\n| Net | | | 900 |"
    bilan = retoucher_classeur(tmp_path / "devis.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Une remise de 100 € au lieu des 5 %"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert f["D5"].value == -100 and f["C5"].value is None and bilan.retires == ["« 5 % »"] and not bilan.ecarts
    assert _montre(tmp_path / "s.xlsx")[f"{f.title}!D6"] == 900


def test_retirer_des_lignes_et_trier_le_reste(tmp_path):
    w = openpyxl.Workbook()
    f = w.active
    for x in (["Article", "Quantité", "Prix", "Valeur"], ["Charnière", 140, 4, "=B2*C2"], ["Poignée", 35, 19, "=B3*C3"], ["Vis", 18, 12, "=B4*C4"], ["Tasseau", 62, 11, "=B5*C5"], ["Lasure", 9, 40, "=B6*C6"],
              ["Total", "=SUM(B2:B6)", None, "=SUM(D2:D6)"]):
        f.append(x)
    w.save(tmp_path / "stock.xlsx")
    texte = "| Article | Quantité | Prix | Valeur |\n| --- | --- | --- | --- |\n| Tasseau | 62 | 11 | 682 |\n| Poignée | 35 | 19 | 665 |\n| Charnière | 140 | 4 | 560 |\n| Total | 237 | | 1907 |"
    bilan = retoucher_classeur(tmp_path / "stock.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Supprime les articles à moins de 20 pièces et trie par valeur"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [[c.value for c in r] for r in f["A2:D5"]] == [["Tasseau", 62, 11, "=B2*C2"], ["Poignée", 35, 19, "=B3*C3"], ["Charnière", 140, 4, "=B4*C4"], ["Total", "=SUM(B2:B4)", None, "=SUM(D2:D4)"]]
    assert len(bilan.retires) == 2 and not bilan.ajoutes and not bilan.gardes


@pytest.mark.parametrize(("message", "designees"), [
    ("Lesquels sont en retard ? Mets-les en rouge", ["C-04"]), ("Mets le tableau en rouge", []), ("Mets-les en rouge sur fond noir", [])])
def test_des_lignes_a_colorer_ne_refont_pas_tout_le_fichier(tmp_path, message, designees):
    """« Mets-les en rouge » : le modèle nommait la ligne dans l'aspect voulu, et le classeur était refait au gabarit, puis refusé."""
    from app.services.retouche.geste import _lignes_designees, retoucher

    w = openpyxl.Workbook()
    for x in (["N°", "Client", "Facturé"], ["C-01", "Mairie", 5520], ["C-04", "École", 11592], ["Total", None, "=SUM(C2:C3)"], ["École", "voir la feuille", None]):
        w.active.append(x)
    w.save(tmp_path / "suivi.xlsx")
    texte = "| N° | Client | Facturé |\n| --- | --- | --- |\n| C-01 | Mairie | 5520 |\n| C-04 | École | 11592 |\n| Total | | 17112 |\n| École | voir la feuille | |"
    demande = {"style": "Texte en rouge sur la ligne « | C-04 | École | 11592 | », sans colorer les autres.", "_style_demande": {"accents": ["C2282D"]}}
    passages = _lignes_designees(demande, message, texte)
    assert [x["texte"] for x in passages] == designees
    if designees:
        bilan = retoucher("xlsx", tmp_path / "suivi.xlsx", texte, tmp_path / "s.xlsx", message=message, passages=passages)
        f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
        assert bilan.aspects == ["C-04"] and [f[f"C{r}"].font.color is not None and str(f[f"C{r}"].font.color.rgb).endswith("C2282D") for r in (2, 3, 4)] == [False, True, False]


async def test_le_gabarit_nomme_ses_onglets_comme_le_fichier_lu(tmp_path):
    """« ## Feuille : Synthèse », tel que THÉRÈSE lit un classeur : l'onglet devenait « Feuille Synthèse », et ses formules ne visaient plus rien."""
    from app.services.skills.base import SkillParams
    from app.services.skills.xlsx_generator import XlsxSkill

    texte = "## Feuille : Ventes\n\n| Mois | Montant |\n| --- | --- |\n| Janvier | 100 |\n| Février | 200 |\n\n## Feuille : Synthèse\n\n| Nom | Valeur |\n| --- | --- |\n| Ventes | =SUM(Ventes!B2:B3) |"
    rendu = await XlsxSkill(tmp_path).execute(SkillParams(title="Suivi", content=texte))
    assert openpyxl.load_workbook(rendu.file_path).sheetnames == ["Ventes", "Synthèse"]


def test_le_planning_des_semaines_suivantes_change_ses_dates(tmp_path):
    """« Le même planning pour les deux semaines suivantes » : les cases se vidaient, les dates restaient celles d'avant."""
    w = openpyxl.Workbook()
    f = w.active
    for x in ([None, "Semaine 1", None], ["Équipe", D.datetime(2027, 1, 4), D.datetime(2027, 1, 5)], ["Luc", "Les Amandiers", "Atelier"], ["Tom", "Atelier", "École"]):
        f.append(x)
    f.merge_cells("B1:C1")
    f.append(["Zoé", "Congés", None])
    f.merge_cells("B5:C5")
    for case, teinte in (("B3", "F4B183"), ("C4", "F4B183"), ("B5", "BDD7EE")):
        f[case].fill = PatternFill("solid", fgColor=teinte)
    w.save(tmp_path / "planning.xlsx")
    texte = "| | Semaine 3 | |\n| --- | --- | --- |\n| Équipe | 18/01/2027 | 19/01/2027 |\n| Luc | | |\n| Tom | | |\n| Zoé | | |"
    bilan = retoucher_classeur(tmp_path / "planning.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Prépare le même planning pour les deux semaines suivantes, vide"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert f["B1"].value == "Semaine 3" and [f["B2"].value, f["C2"].value] == [D.datetime(2027, 1, 18), D.datetime(2027, 1, 19)]
    assert [[c.value for c in r] for r in f["A3:C4"]] == [["Luc", None, None], ["Tom", None, None]] and len(bilan.modifies) == 3 and len(bilan.retires) == 5
    assert [f[c].fill.fill_type for c in ("B3", "C4", "B5", "C5")] == [None] * 4 and [str(x) for x in f.merged_cells.ranges] == ["B1:C1"]


def test_sans_les_recoltes_ni_les_remplissages_vide_ces_colonnes(tmp_path):
    """Le modèle laissait les colonnes vides et l'annonçait ; le fichier gardait les chiffres de l'année d'avant."""
    w = openpyxl.Workbook()
    for x in (["Parcelle", "Hectares", "Récolte (hl)", "Remplie (hl)"], ["Les Clots", 2.4, 98, 90], ["Le Plan", 3.1, 121, 120], ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)", "=SUM(D2:D3)"]):
        w.active.append(x)
    w.save(tmp_path / "vendange.xlsx")
    texte = "| Parcelle | Hectares | Récolte (hl) | Remplie (hl) |\n| --- | --- | --- | --- |\n| Les Clots | | | |\n| Le Plan | 3,1 | | |\n| Total | 5,5 | | |"
    bilan = retoucher_classeur(tmp_path / "vendange.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Le même tableau pour 2027, sans les récoltes ni les remplissages"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert [[c.value for c in r] for r in f["A2:D3"]] == [["Les Clots", 2.4, None, None], ["Le Plan", 3.1, None, None]] and len(bilan.retires) == 4 and f["C4"].value == "=SUM(C2:C3)"


def test_deux_feuilles_aux_memes_colonnes_se_reconnaissent_a_leur_nom(tmp_path):
    """« Scénario -20 % ventes », créée au tour d'avant sur le modèle de « Trésorerie » : le tour suivant refaisait tout."""
    w = openpyxl.Workbook()
    w.active.title = "Trésorerie"
    for f, ventes in ((w.active, 100), (w.create_sheet("Scénario -20 % ventes"), 80)):
        for x in (["Poste", "Janvier", "Février"], ["Ventes", ventes, ventes], ["Loyer", 30, 30]):
            f.append(x)
    w.save(tmp_path / "plan.xlsx")
    texte = extract_text(tmp_path / "plan.xlsx").replace("Loyer | 30 | 30", "Loyer | 30 | 35")
    bilan = retoucher_classeur(tmp_path / "plan.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Le loyer passe à 35 en février"))
    rendu = openpyxl.load_workbook(tmp_path / "s.xlsx")
    assert [f["C3"].value for f in rendu.worksheets] == [35, 35] and [f["B2"].value for f in rendu.worksheets] == [100, 80] and len(bilan.modifies) == 2
