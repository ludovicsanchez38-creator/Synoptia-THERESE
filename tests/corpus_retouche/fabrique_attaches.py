"""Un carnet de clients où tout s'attache à une ligne ou à une colonne : liens, notes, listes, alertes, photos, volets, filtre, zone et titres d'impression,
saut de page, noms, graphique, sommaire. Personnes et adresses inventées."""
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.drawing.image import Image
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.pagebreak import Break

from tests.corpus_retouche.fabrique_word import image

CLIENTS = [("C-01", "Roux", "Manosque", "roux@exemple.test", "fini", 1200), ("C-02", "Isnard", "Volx", "isnard@exemple.test", "en cours", 640),
           ("C-03", "Haddad", "Pierrevert", "haddad@exemple.test", "à faire", 1850), ("C-04", "Blanc", "Oraison", "blanc@exemple.test", "fini", 310),
           ("C-05", "Pascal", "Villeneuve", "pascal@exemple.test", "à faire", 1450)]
#: Une note sur la première, la troisième et la dernière ligne ; une photo sur chacune des trois mêmes.
NOTES = {"B2": "clé chez la voisine", "E4": "à rappeler lundi", "C6": "portail vert"}


def a01(c: Path) -> None:
    w = Workbook()
    f = w.active
    f.title = "Clients"
    f.append(["N°", "Client", "Ville", "Contact", "Statut", "Montant", "Photo"])
    for x in CLIENTS:
        f.append(x)
    f["E7"], f["F7"] = "Total", "=SUM(F2:F6)"
    for x in (*f[1], f["E7"], f["F7"]):
        x.font = Font(bold=True)
    for r in range(2, 7):
        f.row_dimensions[r].height = 48
        f.cell(r, 4).hyperlink = f"mailto:{f.cell(r, 4).value}"
        f.cell(r, 6).number_format = '#,##0.00\\ "€"'
    for ref, texte in NOTES.items():
        f[ref].comment = Comment(texte, "Atelier")
    for r, couleur in ((2, (20, 90, 110)), (4, (160, 70, 40)), (6, (60, 110, 60))):
        photo = Image(image(48, 40, couleur, "paysage"))
        photo.anchor = f"G{r}" if r != 4 else TwoCellAnchor("oneCell", AnchorMarker(6, 60000, 3, 60000), AnchorMarker(6, 500000, 3, 440000))
        f.add_image(photo)
    logo = Image(image(160, 120, (90, 60, 130), "paysage"))
    logo.anchor = "I1"
    f.add_image(logo)
    for v, zone in ((DataValidation("list", formula1='"à faire,en cours,fini"'), "E2:E6"), (DataValidation("decimal", operator="greaterThanOrEqual", formula1="0"), "F2:F6"),
                    (DataValidation("textLength", operator="lessThan", formula1="20"), "C4")):
        v.add(zone)
        f.add_data_validation(v)
    f.conditional_formatting.add("F2:F6", CellIsRule(operator="greaterThan", formula=["1000"], fill=PatternFill("solid", bgColor="F8CBAD")))
    f.conditional_formatting.add("A2:G6", FormulaRule(formula=['$E2="fini"'], font=Font(color="808080")))
    f.conditional_formatting.add("A4:G4", FormulaRule(formula=["$F$4>1500"], font=Font(color="C00000")))
    f.freeze_panes = "B2"
    for s in f.sheet_view.selection:
        s.activeCell = s.sqref = "C4"
    f.auto_filter.ref = "A1:G6"
    f.auto_filter.add_filter_column(4, ["à faire", "en cours", "fini"])
    f.print_area, f.print_title_rows = "A1:G7", "1:1"
    f.row_breaks.append(Break(id=4))
    g = BarChart()
    g.add_data(Reference(f, min_col=6, min_row=1, max_row=6), titles_from_data=True)
    g.set_categories(Reference(f, min_col=2, min_row=2, max_row=6))
    f.add_chart(g, "I10")
    s = w.create_sheet("Sommaire")
    s["A1"], s["A2"], s["B2"] = "Voir le client C-03", "Total des clients", "=SUM(Clients!F2:F6)"
    s["A1"].hyperlink = "#Clients!B4"
    s["A1"].hyperlink.location, s["A1"].hyperlink.target = "Clients!B4", None
    w.defined_names["Montants"] = DefinedName("Montants", attr_text="Clients!$F$2:$F$6")
    w.defined_names["Chantier_C03"] = DefinedName("Chantier_C03", attr_text="Clients!$F$4")
    w.save(c / "A01 carnet de clients.xlsx")


def tout(dossier: Path) -> None:
    a01(dossier)
