# ruff: noqa: E741
"""Huit classeurs et un CSV d'artisans, tous différents. Noms et montants inventés. Lancé par fabriquer.sh, sans l'application."""

from datetime import date, time
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.drawing.image import Image as Photo
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo

from tests.corpus_retouche.fabrique_word import image

EUR, EUR0, PCT = '#,##0.00\\ "€"', '#,##0\\ "€"', "0.0%"
FIN = Side(style="thin", color="B0B0B0")
BORD = Border(FIN, FIN, FIN, FIN)


def mettre(ws, ref, v, fmt=None, gras=False, fond=None, encre=None, bord=False, h=None, taille=None):
    c = ws[ref]
    c.value = v
    if fmt:
        c.number_format = fmt
    if gras or encre or taille:
        c.font = Font(bold=gras, color=encre, size=taille or 11)
    if fond:
        c.fill = PatternFill("solid", fgColor=fond)
    if bord:
        c.border = BORD
    if h:
        c.alignment = Alignment(horizontal=h, vertical="center", wrap_text=True)
    return c


def x01(c):  # Plombier : chiffrage par lots, sous-totaux, TVA à deux taux, zone d'impression, volets figés
    w = Workbook()
    ws = w.active
    ws.title = "Chiffrage"
    ws.merge_cells("A1:F1")
    mettre(ws, "A1", "Chiffrage salle d’eau, Mme Le Goff", gras=True, fond="145A6E", encre="FFFFFF", taille=15, h="center")
    ws.row_dimensions[1].height = 30
    for k, x in enumerate(("Poste", "Qté", "Unité", "PU HT", "TVA", "Total HT")):
        mettre(ws, f"{L(k + 1)}3", x, gras=True, fond="DCEBEF", bord=True, h="center")
    r = 4
    sous = []
    for lot, ls in (
        ("Eau chaude", (("Chauffe-eau thermodynamique", 1, "u", 2190, 0.1), ("Dépose de l’ancien ballon", 1, "forfait", 145, 0.1))),
        (
            "Salle d’eau",
            (
                ("Mitigeur de douche", 2, "u", 172, 0.1),
                ("Tube multicouche 20", 14, "m", 9.5, 0.1),
                ("Main-d’œuvre", 16, "h", 52, 0.1),
                ("Miroir éclairant", 1, "u", 189, 0.2),
            ),
        ),
    ):
        ws.merge_cells(f"A{r}:F{r}")
        mettre(ws, f"A{r}", lot, gras=True, fond="F3F7F8", bord=True)
        r += 1
        d = r
        for a, q, u, p, t in ls:
            for col, v, f in (("A", a, None), ("B", q, None), ("C", u, None), ("D", p, EUR), ("E", t, "0%"), ("F", f"=B{r}*D{r}", EUR)):
                mettre(ws, f"{col}{r}", v, f, bord=True)
            r += 1
        ws.merge_cells(f"A{r}:E{r}")
        mettre(ws, f"A{r}", f"Sous-total {lot.lower()}", gras=True, h="right", bord=True)
        mettre(ws, f"F{r}", f"=SUM(F{d}:F{r - 1})", EUR, gras=True, bord=True)
        sous.append((r, d))
        r += 1
    fin = r - 1
    r += 1
    for a, f in (
        ("Total HT", "=" + "+".join(f"F{s}" for s, _ in sous)),
        ("TVA 10 %", f"=SUMIF(E4:E{fin},0.1,F4:F{fin})*0.1"),
        ("TVA 20 %", f"=SUMIF(E4:E{fin},0.2,F4:F{fin})*0.2"),
        ("Total TTC", f"=SUM(F{r}:F{r + 2})"),
    ):
        ws.merge_cells(f"A{r}:E{r}")
        mettre(ws, f"A{r}", a, gras=True, h="right")
        mettre(ws, f"F{r}", f, EUR, gras=True)
        r += 1
    for k, l in enumerate((38, 8, 10, 13, 8, 15)):
        ws.column_dimensions[L(k + 1)].width = l
    ws.freeze_panes = "A4"
    ws.print_area = f"A1:F{r - 1}"
    ws.print_title_rows = "1:3"
    ws.oddFooter.center.text = "Plomberie Kervadec, page &P sur &N"
    w.save(c)


def x02(c):  # Boulangère : coût des recettes, familles fusionnées en hauteur, coefficient à part, couleur d'alerte
    w = Workbook()
    ws = w.active
    ws.title = "Coût de revient"
    mettre(ws, "A1", "Fournil Escoffre, coût de revient 2027", gras=True, taille=14)
    mettre(ws, "E1", "Coût horaire", h="right")
    mettre(ws, "F1", 24, EUR, fond="FFF2CC")
    for k, x in enumerate(("Famille", "Produit", "Matières", "Minutes", "Main-d’œuvre", "Coût", "Prix HT", "Marge", "Marge %")):
        mettre(ws, f"{L(k + 1)}3", x, gras=True, fond="7B4B1E", encre="FFFFFF", bord=True, h="center")
    r = 4
    for fam, ls in (
        ("Pains", (("Baguette tradition", 0.21, 0.9, 0.95), ("Pain de campagne 1 kg", 0.92, 2.5, 3.8), ("Pain de mie", 0.78, 2, 2.9))),
        ("Viennoiseries", (("Croissant", 0.24, 0.7, 0.85), ("Pain au chocolat", 0.31, 0.7, 0.9))),
        ("Pâtisseries", (("Tarte aux pommes", 3.9, 9, 14.5), ("Pastis quercynois", 4.4, 12, 16))),
    ):
        d = r
        for a, m, mn, p in ls:
            for col, v, f in (
                ("B", a, None),
                ("C", m, EUR),
                ("D", mn, "0.0"),
                ("E", f"=D{r}*$F$1/60", EUR),
                ("F", f"=C{r}+E{r}", EUR),
                ("G", p, EUR),
                ("H", f"=G{r}-F{r}", EUR),
                ("I", f"=H{r}/G{r}", PCT),
            ):
                mettre(ws, f"{col}{r}", v, f, bord=True)
            ws[f"A{r}"].border = BORD
            r += 1
        ws.merge_cells(f"A{d}:A{r - 1}")
        mettre(ws, f"A{d}", fam, gras=True, fond="F1E0C8", bord=True, h="center")
    mettre(ws, f"B{r}", "Moyenne", gras=True, bord=True)
    mettre(ws, f"H{r}", f"=AVERAGE(H4:H{r - 1})", EUR, gras=True, bord=True)
    mettre(ws, f"I{r}", f"=AVERAGE(I4:I{r - 1})", PCT, gras=True, bord=True)
    ws.conditional_formatting.add(
        f"I4:I{r - 1}", CellIsRule(operator="lessThan", formula=["0.4"], font=Font(color="C00000", bold=True), fill=PatternFill("solid", bgColor="FCE4E4"))
    )
    for k, l in enumerate((15, 26, 11, 10, 14, 11, 11, 11, 10)):
        ws.column_dimensions[L(k + 1)].width = l
    ws.freeze_panes = "C4"
    w.save(c)


def x03(c):  # Garage : planning de la semaine, jours fusionnés sur deux colonnes, heures, colonne de séparation vide
    w = Workbook()
    ws = w.active
    ws.title = "Semaine 3"
    ws.merge_cells("A1:N1")
    mettre(ws, "A1", "Garage Tissandier, atelier, semaine du 18 au 23 janvier 2027", gras=True, taille=13, fond="1F3B57", encre="FFFFFF", h="center")
    mettre(ws, "A2", "Mécanicien", gras=True, bord=True)
    ws.merge_cells("A2:A3")
    for k, j in enumerate(("Lundi 18", "Mardi 19", "Mercredi 20", "Jeudi 21", "Vendredi 22", "Samedi 23")):
        a, b = L(2 + 2 * k), L(3 + 2 * k)
        ws.merge_cells(f"{a}2:{b}2")
        mettre(ws, f"{a}2", j, gras=True, fond="D9E3EE", bord=True, h="center")
        mettre(ws, f"{a}3", "Début", bord=True, h="center")
        mettre(ws, f"{b}3", "Fin", bord=True, h="center")
    ws.column_dimensions["N"].width = 3
    ws.column_dimensions["O"].width = 13
    mettre(ws, "O2", "Heures", gras=True, fond="FFF2CC", bord=True, h="center")
    ws.merge_cells("O2:O3")
    eq = (
        ("Yanis Tissandier", [(8, 17)] * 5 + [None]),
        ("Corentin Oliveres", [(8, 16), (8, 16), None, (8, 16), (8, 16), (9, 12)]),
        ("Mélina Fabre", [None, (9, 18), (9, 18), (9, 18), (9, 18), (9, 12)]),
    )
    for i, (nom, js) in enumerate(eq):
        r = 4 + i
        mettre(ws, f"A{r}", nom, bord=True)
        for k, h in enumerate(js):
            a, b = L(2 + 2 * k), L(3 + 2 * k)
            for x, v in ((a, h and time(h[0])), (b, h and time(h[1]))):
                mettre(ws, f"{x}{r}", v or None, "hh:mm", bord=True, h="center", fond=None if h else "EFEFEF")
        mettre(ws, f"O{r}", "=" + "+".join(f"({L(3 + 2 * k)}{r}-{L(2 + 2 * k)}{r})" for k in range(6)), "[h]:mm", gras=True, bord=True)
    mettre(ws, "A7", "Total atelier", gras=True)
    mettre(ws, "O7", "=SUM(O4:O6)", "[h]:mm", gras=True, fond="FFF2CC", bord=True)
    ws.column_dimensions["A"].width = 22
    mettre(ws, "A9", "Pont n° 2 en révision mercredi matin.")
    ws["O7"].comment = Comment("Plafond 120 h", "Garage")
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    w.save(c)


def x04(c):  # Peintre : ventes et achats côte à côte, une colonne vide entre les deux, un total sous chaque liste
    w = Workbook()
    ws = w.active
    ws.title = "Janvier"
    ws.merge_cells("A1:E1")
    mettre(ws, "A1", "Ce qu’on me doit", gras=True, fond="2F6B4F", encre="FFFFFF", h="center")
    ws.merge_cells("G1:J1")
    mettre(ws, "G1", "Ce que je dois", gras=True, fond="8A3B1F", encre="FFFFFF", h="center")
    for k, x in enumerate(("N°", "Client", "Échéance", "Montant TTC", "Payé")):
        mettre(ws, f"{L(1 + k)}2", x, gras=True, bord=True, fond="E3EFE8")
    for k, x in enumerate(("Fournisseur", "Échéance", "Montant TTC", "Payé")):
        mettre(ws, f"{L(7 + k)}2", x, gras=True, bord=True, fond="F6E5DE")
    g = (
        ("F-201", "SCI Les Tilleuls", date(2027, 1, 10), 1840, "non"),
        ("F-202", "Mme Ricard", date(2027, 1, 15), 620.5, "oui"),
        ("F-203", "École Pasteur", date(2027, 1, 31), 3275, "non"),
        ("F-204", "M. Bonnafous", date(2027, 2, 5), 410, "non"),
        ("F-205", "Hôtel du Lac", date(2027, 2, 12), 2190, "oui"),
    )
    h = (
        ("Couleurs de l’Est", date(2027, 1, 8), 512.4, "oui"),
        ("Échafaudages Roc", date(2027, 1, 20), 890, "non"),
        ("Carburant Avia", date(2027, 1, 31), 146.75, "non"),
    )
    for i, x in enumerate(g):
        for k, v in enumerate(x):
            mettre(ws, f"{L(1 + k)}{3 + i}", v, {2: "dd/mm/yyyy", 3: EUR}.get(k), bord=True)
    for i, x in enumerate(h):
        for k, v in enumerate(x):
            mettre(ws, f"{L(7 + k)}{3 + i}", v, {1: "dd/mm/yyyy", 2: EUR}.get(k), bord=True)
    mettre(ws, "A8", "Total", gras=True, bord=True)
    mettre(ws, "D8", "=SUM(D3:D7)", EUR, gras=True, bord=True)
    mettre(ws, "A9", "Reste à encaisser", gras=True)
    mettre(ws, "D9", '=SUMIF(E3:E7,"non",D3:D7)', EUR, gras=True)
    mettre(ws, "G6", "Total", gras=True, bord=True)
    mettre(ws, "I6", "=SUM(I3:I5)", EUR, gras=True, bord=True)
    mettre(ws, "G7", "Reste à payer", gras=True)
    mettre(ws, "I7", '=SUMIF(J3:J5,"non",I3:I5)', EUR, gras=True)
    ws.conditional_formatting.add("A3:E7", FormulaRule(formula=['AND($E3="non",$C3<DATE(2027,1,20))'], fill=PatternFill("solid", bgColor="FBD5D5")))
    dv = DataValidation(type="list", formula1='"oui,non"', allow_blank=True)
    dv.add("E3:E7")
    dv.add("J3:J5")
    ws.add_data_validation(dv)
    for k, l in enumerate((9, 21, 12, 14, 8, 4, 21, 12, 14, 8)):
        ws.column_dimensions[L(k + 1)].width = l
    w.save(c)


def x05(c):  # Gîte : réservations, tarifs, bilan d'une feuille à l'autre, nom défini, liste de choix, graphique, colonne masquée
    w = Workbook()
    a = w.active
    a.title = "Réservations"
    b = w.create_sheet("Tarifs")
    s = w.create_sheet("Bilan")
    for k, x in enumerate(("Arrivée", "Client", "Logement", "Nuits", "Prix la nuit", "Ménage", "Total", "Téléphone")):
        mettre(a, f"{L(k + 1)}1", x, gras=True, fond="3E5C76", encre="FFFFFF")
    for i, (d, n, l, q, t) in enumerate(
        (
            (date(2027, 2, 6), "Famille Audouin", "La Grange", 7, "0611000001"),
            (date(2027, 2, 13), "Claire Vasseur", "Le Pigeonnier", 3, "0611000002"),
            (date(2027, 2, 20), "Marc Delprat", "La Grange", 5, "0611000003"),
            (date(2027, 3, 6), "Inès Carrère", "Le Lavoir", 2, "0611000004"),
            (date(2027, 3, 13), "Famille Nadal", "La Grange", 4, "0611000005"),
        )
    ):
        r = i + 2
        for col, v, f in (
            ("A", d, "dd/mm/yyyy"),
            ("B", n, None),
            ("C", l, None),
            ("D", q, None),
            ("E", f"=VLOOKUP(C{r},Tarifs!$A$2:$B$4,2,FALSE)", EUR),
            ("F", "=menage", EUR),
            ("G", f"=D{r}*E{r}+F{r}", EUR),
            ("H", t, "@"),
        ):
            mettre(a, f"{col}{r}", v, f)
    a.column_dimensions["H"].hidden = True
    for k, l in enumerate((12, 20, 16, 8, 13, 11, 13, 14)):
        a.column_dimensions[L(k + 1)].width = l
    a.auto_filter.ref = "A1:H6"
    a.freeze_panes = "A2"
    dv = DataValidation(type="list", formula1="Tarifs!$A$2:$A$4")
    dv.add("C2:C60")
    a.add_data_validation(dv)
    for r, x in enumerate((("Logement", "Prix la nuit"), ("La Grange", 118), ("Le Pigeonnier", 84), ("Le Lavoir", 72)), 1):
        mettre(b, f"A{r}", x[0], gras=r == 1)
        mettre(b, f"B{r}", x[1], EUR if r > 1 else None, gras=r == 1)
    mettre(b, "A6", "Ménage")
    mettre(b, "B6", 45, EUR)
    w.defined_names["menage"] = DefinedName("menage", attr_text="Tarifs!$B$6")
    b.column_dimensions["A"].width = 18
    b.column_dimensions["B"].width = 13
    for r, x in enumerate((("Logement", "Nuits", "Recette"), ("La Grange",), ("Le Pigeonnier",), ("Le Lavoir",)), 1):
        for k, y in enumerate(x):
            mettre(s, f"{L(k + 1)}{r}", y, gras=r == 1)
        if r > 1:
            s[f"B{r}"] = f"=SUMIF(Réservations!$C$2:$C$6,A{r},Réservations!$D$2:$D$6)"
            mettre(s, f"C{r}", f"=SUMIF(Réservations!$C$2:$C$6,A{r},Réservations!$G$2:$G$6)", EUR)
    mettre(s, "A5", "Total", gras=True)
    mettre(s, "B5", "=SUM(B2:B4)", gras=True)
    mettre(s, "C5", "=SUM(C2:C4)", EUR, gras=True)
    s.column_dimensions["A"].width = 18
    s.column_dimensions["C"].width = 14
    g = BarChart()
    g.title = "Recette par logement"
    g.add_data(Reference(s, min_col=3, min_row=1, max_row=4), titles_from_data=True)
    g.set_categories(Reference(s, min_col=1, min_row=2, max_row=4))
    s.add_chart(g, "E2")
    w.save(c)


def x06(c):  # Fleuriste : vrai tableau Excel avec ligne de total, photo, commentaire, lien
    w = Workbook()
    ws = w.active
    ws.title = "Stock"
    ws.add_image(Photo(image(200, 70, (156, 61, 90))), "A1")
    ws.row_dimensions[1].height = 54
    mettre(ws, "C1", "Stock au 4 janvier 2027", gras=True, taille=14)
    for k, x in enumerate(("Référence", "Article", "Quantité", "Prix achat", "Valeur", "Seuil")):
        mettre(ws, f"{L(k + 1)}3", x, gras=True)
    for i, (a, n, q, p, z) in enumerate(
        (
            ("PIV-01", "Pivoine, botte de 5", 14, 9.8, 6),
            ("REN-02", "Renoncule, botte de 10", 22, 6.4, 10),
            ("EUC-03", "Eucalyptus, botte", 9, 4.2, 12),
            ("GYP-04", "Gypsophile, botte", 17, 3.9, 8),
            ("VAS-05", "Vase verre 25 cm", 31, 5.5, 10),
        )
    ):
        r = i + 4
        for col, v, f in (("A", a, None), ("B", n, None), ("C", q, None), ("D", p, EUR), ("E", f"=C{r}*D{r}", EUR), ("F", z, None)):
            mettre(ws, f"{col}{r}", v, f)
    for col, v, f in (("A", "Total", None), ("C", "=SUBTOTAL(109,C4:C8)", None), ("E", "=SUBTOTAL(109,E4:E8)", EUR)):
        mettre(ws, f"{col}9", v, f, gras=True)
    t = Table(displayName="Stock", ref="A3:F9", totalsRowCount=1)
    t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium4", showRowStripes=True)
    t._initialise_columns()
    for col, h in zip(t.tableColumns, ("Référence", "Article", "Quantité", "Prix achat", "Valeur", "Seuil"), strict=False):
        col.name = h
    t.tableColumns[0].totalsRowLabel = "Total"
    t.tableColumns[2].totalsRowFunction = "sum"
    t.tableColumns[4].totalsRowFunction = "sum"
    ws.add_table(t)
    ws["C6"].comment = Comment("À recommander vendredi", "Atelier")
    ws["B8"].hyperlink = "https://exemple.invalid/vase"
    ws.conditional_formatting.add("C4:C8", FormulaRule(formula=["$C4<$F4"], font=Font(color="C00000", bold=True)))
    for k, l in enumerate((12, 26, 11, 12, 13, 9)):
        ws.column_dimensions[L(k + 1)].width = l
    w.save(c)


def x07(c):  # Taxi : recettes en mois sur la largeur, total à droite et en bas, moyenne, courbe
    w = Workbook()
    ws = w.active
    ws.title = "Recettes 2026"
    mettre(ws, "A1", "Taxi Lorenzi, recettes 2026", gras=True, taille=14)
    m = ["Jan", "Fév", "Mar", "Avr", "Mai", "Juin"]
    for k, x in enumerate(("Course", *m, "Total", "Part")):
        mettre(ws, f"{L(k + 1)}3", x, gras=True, fond="FFD966", bord=True, h="center")
    for i, (n, v) in enumerate(
        (
            ("Gare et aéroport", (1820, 1740, 1995, 2110, 2380, 2540)),
            ("Transport médical", (2650, 2480, 2710, 2590, 2620, 2700)),
            ("Ville", (940, 870, 1010, 1080, 1230, 1310)),
            ("Mariages", (0, 180, 0, 360, 900, 1440)),
        )
    ):
        r = i + 4
        mettre(ws, f"A{r}", n, bord=True)
        for k, y in enumerate(v):
            mettre(ws, f"{L(2 + k)}{r}", y, EUR0, bord=True)
        mettre(ws, f"H{r}", f"=SUM(B{r}:G{r})", EUR0, gras=True, bord=True)
        mettre(ws, f"I{r}", f"=H{r}/$H$8", "0.0%", bord=True)
    mettre(ws, "A8", "Total", gras=True, bord=True, fond="FFF2CC")
    for k in range(7):
        mettre(ws, f"{L(2 + k)}8", f"=SUM({L(2 + k)}4:{L(2 + k)}7)", EUR0, gras=True, bord=True, fond="FFF2CC")
    mettre(ws, "I8", "=SUM(I4:I7)", "0.0%", gras=True, bord=True, fond="FFF2CC")
    mettre(ws, "A9", "Moyenne par mois")
    mettre(ws, "H9", "=AVERAGE(B8:G8)", EUR0)
    ws.column_dimensions["A"].width = 22
    g = LineChart()
    g.title = "Recettes par mois"
    g.add_data(Reference(ws, min_col=1, max_col=7, min_row=8), titles_from_data=True, from_rows=True)
    g.set_categories(Reference(ws, min_col=2, max_col=7, min_row=3))
    ws.add_chart(g, "A12")
    w.save(c)


def x08(c):  # Menuisier : fiche de débit, lignes vides entre les parties, colonnes groupées, bas de feuille avec récapitulatif à côté
    w = Workbook()
    ws = w.active
    ws.title = "Débit"
    mettre(ws, "A1", "Fiche de débit, bibliothèque de M. Garrigue", gras=True, taille=13)
    mettre(ws, "A2", "Chêne à 68 € le m², chutes 15 %")
    for k, x in enumerate(("Pièce", "Nb", "Long. mm", "Larg. mm", "Surface m²", "Bois")):
        mettre(ws, f"{L(k + 1)}4", x, gras=True, bord=True, fond="E8D9C5")
    r = 5
    totaux = []
    for ls in (
        (("Montant", 4, 2200, 320), ("Tablette", 10, 900, 300)),
        (("Fond", 1, 2200, 1850), ("Plinthe", 2, 1850, 90)),
        (("Porte", 4, 700, 440), ("Tiroir, façade", 3, 440, 180)),
    ):
        d = r
        for a, n, x, y in ls:
            for col, v, f in (
                ("A", a, None),
                ("B", n, None),
                ("C", x, "0"),
                ("D", y, "0"),
                ("E", f"=B{r}*C{r}*D{r}/1000000", "0.00"),
                ("F", "chêne" if a != "Fond" else "peuplier", None),
            ):
                mettre(ws, f"{col}{r}", v, f, bord=True)
            r += 1
        mettre(ws, f"A{r}", "Sous-total", gras=True)
        mettre(ws, f"E{r}", f"=SUBTOTAL(9,E{d}:E{r - 1})", "0.00", gras=True)
        totaux.append(r)
        r += 2
    mettre(ws, f"A{r}", "Surface totale", gras=True)
    mettre(ws, f"E{r}", f"=SUBTOTAL(9,E5:E{r - 1})", "0.00", gras=True)
    mettre(ws, f"A{r + 1}", "Bois à acheter, chutes comprises", gras=True)
    mettre(ws, f"E{r + 1}", f"=E{r}*1.15", "0.00", gras=True)
    mettre(ws, f"A{r + 2}", "Prix du bois", gras=True)
    mettre(ws, f"E{r + 2}", f"=E{r + 1}*68", EUR, gras=True)
    mettre(ws, "H4", "Quincaillerie", gras=True, fond="E8D9C5")
    mettre(ws, "I4", "Prix", gras=True, fond="E8D9C5")
    for i, (a, p) in enumerate((("Charnières, 8", 36), ("Coulisses, 3 paires", 57), ("Vis et colle", 18))):
        mettre(ws, f"H{5 + i}", a)
        mettre(ws, f"I{5 + i}", p, EUR)
    mettre(ws, "H8", "Total", gras=True)
    mettre(ws, "I8", "=SUM(I5:I7)", EUR, gras=True)
    ws.column_dimensions.group("C", "D", outline_level=1)
    for col, l in (("A", 32), ("E", 12), ("F", 11), ("G", 4), ("H", 22), ("I", 11)):
        ws.column_dimensions[col].width = l
    ws.print_title_rows = "4:4"
    w.save(c)


def x09(c):  # Apicultrice : export de caisse en CSV à point-virgule, virgules décimales, accents d'un vieil encodage
    Path(c).write_bytes(
        "Date;Article;Quantité;Prix unitaire;Total\r\n02/01/2027;Miel de châtaignier 500 g;12;8,50;102,00\r\n02/01/2027;Miel de fleurs 250 g;20;5,20;104,00\r\n03/01/2027;Pain d’épices;9;6,00;54,00\r\n03/01/2027;Bougie en cire;4;7,90;31,60\r\n".encode(
            "cp1252"
        )
    )


FICHIERS = {
    "X01 chiffrage plombier.xlsx": (x01, "lots, sous-totaux, deux TVA"),
    "X02 couts boulangere.xlsx": (x02, "familles fusionnées, coefficient à part"),
    "X03 planning garage.xlsx": (x03, "jours fusionnés, heures"),
    "X04 factures peintre.xlsx": (x04, "deux listes côte à côte"),
    "X05 reservations gite.xlsx": (x05, "feuilles liées, nom défini, graphique"),
    "X06 stock fleuriste.xlsx": (x06, "vrai tableau Excel, photo"),
    "X07 recettes taxi.xlsx": (x07, "mois en largeur, total à droite"),
    "X08 debit menuisier.xlsx": (x08, "parties séparées, récapitulatif à côté"),
    "X09 caisse apicultrice.csv": (x09, "CSV français"),
}


def tout(dossier: Path):
    for nom, (f, _) in FICHIERS.items():
        f(str(dossier / nom))
