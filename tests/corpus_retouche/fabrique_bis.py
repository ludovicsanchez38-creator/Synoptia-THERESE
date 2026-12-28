# ruff: noqa: E741
"""Neuf fichiers de plus, écrits après les corrections et jamais regardés pour les écrire : ils jugent si une correction vaut ailleurs que chez les vingt-six premiers."""

from datetime import date
from pathlib import Path

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter as L
from pptx.enum.shapes import MSO_SHAPE as F
from pptx.util import Cm as CmP

from tests.corpus_retouche.fabrique_excel import EUR, PCT, mettre
from tests.corpus_retouche.fabrique_ppt import couverture, fin, forme, page, texte, vide
from tests.corpus_retouche.fabrique_word import base, ecrire, fond, image


def v01(c):  # Location de salle : « Article 1 » calculé par Word, tableau à cases à puces, trois signataires sur une ligne
    d = base("Cambria", 11)
    racine = d.part.numbering_part.element
    racine.insert(
        0,
        parse_xml(
            f'<w:abstractNum {nsdecls("w")} w:abstractNumId="91"><w:multiLevelType w:val="multilevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="Article %1 -"/></w:lvl></w:abstractNum>'
        ),
    )
    racine.append(parse_xml(f'<w:num {nsdecls("w")} w:numId="91"><w:abstractNumId w:val="91"/></w:num>'))
    d.add_heading("Location de la salle des Tilleuls", 0)
    d.add_paragraph("Entre l’association Les Tilleuls, 4 place de l’Église, 63000 Clermont-Ferrand, et Mme Louise Astier.")

    def art(t, *ps):
        h = d.add_heading(t, 2)
        h._p.get_or_add_pPr().append(parse_xml(f'<w:numPr {nsdecls("w")}><w:ilvl w:val="0"/><w:numId w:val="91"/></w:numPr>'))
        for x in ps:
            d.add_paragraph(x)

    art("La salle", "La salle est louée du samedi 5 juin à 9 h au dimanche 6 juin à 18 h, pour 80 personnes.")
    art("Le prix")
    t = d.add_table(4, 3)
    t.style = "Table Grid"
    for r, x in enumerate(
        (
            ("Ce qui est loué", "Comprend", "Prix"),
            ("Salle", "80 chaises\n12 tables\nla cuisine", "420,00 €"),
            ("Ménage", "sols et sanitaires", "90,00 €"),
            ("Total", "", "510,00 €"),
        )
    ):
        for k, y in enumerate(x):
            ecrire(t.cell(r, k), y, r in (0, 3), droite=k == 2)
    d.add_paragraph("La moitié, soit 255,00 €, est versée à la réservation.")
    art("La caution", "Un chèque de 800,00 € est remis avec les clés, et rendu après l’état des lieux.")
    art("Le bruit", "La musique s’arrête à 1 h du matin.")
    d.add_paragraph("Fait à Clermont-Ferrand, le ______________")
    s = d.add_table(1, 3)
    for k, x in enumerate(("Pour l’association\nYves Combes", "La locataire\nLouise Astier", "Le gardien\nMarc Tixier")):
        ecrire(s.cell(0, k), x)
    d.save(c)


def v02(c):  # Restaurant : menu centré, points tapés à la main, puces tapées, pas un tableau
    d = base("Palatino Linotype", 13, (2, 2, 3, 3))

    def p(x, t=None, g=False, i=False, e=None):
        q = d.add_paragraph()
        q.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = q.add_run(x)
        r.bold, r.italic = g or None, i or None
        if t:
            r.font.size = Pt(t)
        if e:
            r.font.color.rgb = RGBColor.from_string(e)

    p("Chez Ginette", 30, True, e="A23B2A")
    p("Menu du dimanche", 18, i=True)
    for t, ls in (
        ("Entrées", ("Soupe de potiron ........ 7 €", "Œuf mayonnaise ........ 6 €")),
        ("Plats", ("Poulet rôti, frites maison ........ 14 €", "Truite aux amandes ........ 16 €")),
        ("Desserts", ("Tarte Tatin ........ 7 €", "Fromage blanc, miel ........ 5 €")),
    ):
        p(t.upper(), 16, True, e="A23B2A")
        for x in ls:
            p(x)
    p("Menu complet à 24 €, café compris", 15, True)
    p("• sans gluten sur demande  • chiens acceptés", 11)
    d.save(c)


def v03(c):  # Serrurier : rapport avec photos dans les cases, états en couleur, sous-puces
    d = base("Tahoma", 10)
    d.sections[0].footer.paragraphs[0].text = "Serrurerie Dubosc, 21 rue des Forges, 18000 Bourges"
    d.add_heading("Visite du 12 janvier 2027", 1)
    d.add_paragraph("Immeuble du 8 rue Moyenne, syndic Cabinet Perrot")
    t = d.add_table(1, 4)
    t.style = "Table Grid"
    for k, x in enumerate(("Porte", "Photo", "État", "Travaux")):
        ecrire(t.cell(0, k), x, True, "FFFFFF")
        fond(t.cell(0, k), "333F50")
    for nom, etat, tr, coul in (
        ("Entrée", "Bon", "Graissage", "C6E0B4"),
        ("Local vélos", "Usé", "Changer le cylindre, 85 €", "FFE699"),
        ("Cave", "À refaire", "Porte neuve, 640 €", "F8CBAD"),
    ):
        r = t.add_row().cells
        ecrire(r[0], nom, True)
        r[1].paragraphs[0].add_run().add_picture(image(120, 80, (80, 90, 110), "paysage"), width=Cm(2.6))
        ecrire(r[2], etat)
        fond(r[2], coul)
        ecrire(r[3], tr)
    d.add_heading("À prévoir", 2)
    for x, n in (("Cylindre du local vélos", 0), ("clé identique aux autres", 1), ("Porte de la cave", 0), ("pose en une journée", 1)):
        d.add_paragraph(x, style="List Bullet 2" if n else "List Bullet")
    d.add_paragraph("Total des travaux : 725 € HT, soit 797,50 € TTC.")
    d.save(c)


def y01(c):  # Aide à domicile : total au-dessus de la liste, sous-totaux par semaine
    w = Workbook()
    f = w.active
    f.title = "Janvier"
    mettre(f, "A1", "Heures de janvier, Mme Lagarde", gras=True, taille=14)
    mettre(f, "A2", "Total à payer", gras=True)
    mettre(f, "D2", "=D9+D12", EUR, gras=True, fond="FFF2CC")
    mettre(f, "A3", "Taux horaire")
    mettre(f, "D3", 23.5, EUR)
    for k, x in enumerate(("Jour", "Tâche", "Heures", "Montant")):
        mettre(f, f"{L(k + 1)}5", x, gras=True, fond="DDEBF7", bord=True)
    r = 6
    for ls in (
        ((date(2027, 1, 4), "Ménage", 2), (date(2027, 1, 6), "Courses", 1.5), (date(2027, 1, 8), "Repas", 1)),
        ((date(2027, 1, 11), "Ménage", 2), (date(2027, 1, 13), "Courses", 1.5)),
    ):
        a = r
        for j, t, h in ls:
            for col, v, m in (("A", j, "dd/mm/yyyy"), ("B", t, None), ("C", h, "0.0"), ("D", f"=C{r}*$D$3", EUR)):
                mettre(f, f"{col}{r}", v, m, bord=True)
            r += 1
        mettre(f, f"A{r}", "Semaine", gras=True, bord=True)
        mettre(f, f"C{r}", f"=SUM(C{a}:C{r - 1})", "0.0", gras=True, bord=True)
        mettre(f, f"D{r}", f"=SUM(D{a}:D{r - 1})", EUR, gras=True, bord=True)
        r += 2 if a == 6 else 1
        r -= 1 if a == 6 else 0
    for k, l in enumerate((13, 16, 10, 13)):
        f.column_dimensions[L(k + 1)].width = l
    w.save(c)


def y02(c):  # Maraîchère : deux tableaux l'un sous l'autre, mêmes titres, un grand total
    w = Workbook()
    f = w.active
    f.title = "Marchés"
    tot = []
    r = 1
    for m, ls in (
        ("Marché du mercredi", (("Tomates", 32, 3.8), ("Courgettes", 21, 2.6), ("Salades", 40, 1.2))),
        ("Marché du samedi", (("Tomates", 58, 3.8), ("Melons", 25, 3), ("Salades", 66, 1.2))),
    ):
        f.merge_cells(f"A{r}:D{r}")
        mettre(f, f"A{r}", m, gras=True, fond="E2EFDA")
        r += 1
        for k, x in enumerate(("Légume", "Quantité", "Prix", "Recette")):
            mettre(f, f"{L(k + 1)}{r}", x, gras=True, bord=True)
        r += 1
        a = r
        for n, q, p in ls:
            for col, v, z in (("A", n, None), ("B", q, None), ("C", p, EUR), ("D", f"=B{r}*C{r}", EUR)):
                mettre(f, f"{col}{r}", v, z, bord=True)
            r += 1
        mettre(f, f"A{r}", "Total", gras=True)
        mettre(f, f"D{r}", f"=SUM(D{a}:D{r - 1})", EUR, gras=True)
        tot.append(r)
        r += 2
    mettre(f, f"A{r}", "Total de la semaine", gras=True)
    mettre(f, f"D{r}", f"=D{tot[0]}+D{tot[1]}", EUR, gras=True, fond="FFE699")
    f.column_dimensions["A"].width = 24
    w.save(c)


def y03(c):  # Club : un seul tableau aéré par une colonne vide ; chaque ligne est une personne, des deux côtés
    w = Workbook()
    f = w.active
    f.title = "Adhérents"
    mettre(f, "A1", "Club de poterie, saison 2026-2027", gras=True, taille=13)
    for k, x in enumerate(("Nom", "Téléphone", None, "Cours", "Payé", "Reste")):
        if x:
            mettre(f, f"{L(k + 1)}3", x, gras=True, fond="FCE4D6", bord=True)
    for i, (n, t, co, p) in enumerate(
        (
            ("Mme Barbier", "0600000011", "Lundi", 120),
            ("M. Chastel", "0600000012", "Jeudi", 240),
            ("Mme Delmas", "0600000013", "Lundi", 0),
            ("M. Escande", "0600000014", "Samedi", 240),
        )
    ):
        for col, v, z in (("A", n, None), ("B", t, "@"), ("D", co, None), ("E", p, EUR), ("F", f"=240-E{i + 4}", EUR)):
            mettre(f, f"{col}{i + 4}", v, z, bord=True)
    mettre(f, "A8", "Total", gras=True)
    mettre(f, "E8", "=SUM(E4:E7)", EUR, gras=True)
    mettre(f, "F8", "=SUM(F4:F7)", EUR, gras=True)
    f.column_dimensions["A"].width = 18
    f.column_dimensions["B"].width = 14
    f.column_dimensions["C"].width = 3
    f.conditional_formatting.add("F4:F7", CellIsRule(operator="greaterThan", formula=["0"], fill=PatternFill("solid", bgColor="FBD5D5")))
    w.save(c)


def y04(c):  # Traiteur : part de chaque ingrédient, colonne à glisser avant le total, TVA d'une autre feuille
    w = Workbook()
    f = w.active
    f.title = "Fiche"
    g = w.create_sheet("Réglages")
    mettre(g, "A1", "TVA")
    mettre(g, "B1", 0.1, "0%")
    mettre(g, "A2", "Perte")
    mettre(g, "B2", 0.05, "0%")
    for k, x in enumerate(("Ingrédient", "Quantité kg", "Prix au kg", "Coût", "Part")):
        mettre(f, f"{L(k + 1)}1", x, gras=True, fond="D9D9D9", bord=True)
    for i, (n, q, p) in enumerate((("Bœuf", 1.2, 14.5), ("Carottes", 0.8, 1.9), ("Vin rouge", 0.75, 6), ("Lardons", 0.2, 9.5))):
        r = i + 2
        for col, v, z in (("A", n, None), ("B", q, "0.00"), ("C", p, EUR), ("D", f"=B{r}*C{r}*(1+Réglages!$B$2)", EUR), ("E", f"=D{r}/$D$6", PCT)):
            mettre(f, f"{col}{r}", v, z, bord=True)
    mettre(f, "A6", "Total", gras=True, bord=True)
    mettre(f, "D6", "=SUM(D2:D5)", EUR, gras=True, bord=True)
    mettre(f, "E6", "=SUM(E2:E5)", PCT, gras=True, bord=True)
    mettre(f, "A8", "Prix de vente TTC pour 6")
    mettre(f, "D8", "=D6*3*(1+Réglages!B1)", EUR, gras=True)
    f.column_dimensions["A"].width = 26
    w.save(c)


def q01(c):  # Loueuse de vélos : deux formules seulement, une photo dans chacune, prix dans un bandeau du bas
    from tests.corpus_retouche.fabrique_word import image as im

    p = vide()
    couverture(p, "Louer un vélo à Annecy", "Lac Vélo, 3 quai des Marquisats", "1B4965")
    s = page(p)
    texte(s, 1.5, 0.7, 30, 1.8, "Deux formules", 30, "1B4965", True)
    for k, (n, d, px) in enumerate(
        (("La demi-journée", "Vélo de ville ou VTC, casque prêté", "18 €"), ("La journée", "Vélo électrique, antivol et carte du lac", "42 €"))
    ):
        x = 3 + 15 * k
        forme(s, F.RECTANGLE, x, 3.4, 13, 13, "F1F7FA", "62B6CB")
        s.add_picture(im(320, 160, (27, 73 + 40 * k, 101), "paysage"), CmP(x + 0.5), CmP(3.9), CmP(12), CmP(6))
        texte(s, x + 0.5, 10.2, 12, 1.4, n, 22, "1B4965", True, True)
        texte(s, x + 0.5, 11.8, 12, 1.6, d, 14, centre=True)
        b = forme(s, F.RECTANGLE, x, 14.4, 13, 2, "1B4965")
        texte(s, 0, 0, 0, 0, px, 24, "FFFFFF", True, True, dans=b)
    fin(p, "Réserver", ("04 50 00 60 60", "ouvert tous les jours d’avril à octobre"), "1B4965")
    p.save(c)


def q02(c):  # Couvreur : liste à deux niveaux, frise de dates sur un trait, tableau de prix serré
    p = vide()
    s = page(p)
    texte(s, 1.5, 0.7, 30, 1.8, "Votre toit en trois rendez-vous", 30, "7F4F24", True)
    forme(s, F.RECTANGLE, 3, 6.9, 27, 0.2, "B6AD90")
    for k, (j, t) in enumerate((("12 janvier", "Visite et photos"), ("26 janvier", "Devis signé"), ("15 mars", "Début du chantier"))):
        x = 3 + 9.5 * k
        forme(s, F.OVAL, x + 3.4, 6.2, 1.6, 1.6, "7F4F24")
        texte(s, x, 4, 8.4, 1.4, j, 20, "7F4F24", True, True)
        texte(s, x, 8.4, 8.4, 1.4, t, 16, centre=True)
    s = page(p)
    texte(s, 1.5, 0.7, 30, 1.8, "Ce que ça coûte", 30, "7F4F24", True)
    t = s.add_table(5, 3, CmP(2), CmP(3.5), CmP(28), CmP(7)).table
    for r, x in enumerate(
        (
            ("Travaux", "Surface", "Prix HT"),
            ("Ardoise naturelle", "86 m²", "9 890 €"),
            ("Zinguerie", "24 m", "1 680 €"),
            ("Isolation", "86 m²", "3 010 €"),
            ("Total", "", "14 580 €"),
        )
    ):
        for k, y in enumerate(x):
            t.cell(r, k).text = y
    texte(s, 2, 14, 28, 3, ("TVA à 10 % en plus, 5,5 % sur l’isolation.", "Échafaudage compris."), 16)
    p.save(c)


FICHIERS = {
    "V01 salle tilleuls.docx": (v01, "articles calculés, cases à puces, trois signataires"),
    "V02 menu ginette.docx": (v02, "menu centré, points tapés"),
    "V03 rapport serrurier.docx": (v03, "photos dans les cases, états en couleur"),
    "Y01 heures aide.xlsx": (y01, "total au-dessus, sous-totaux par semaine"),
    "Y02 marches maraichere.xlsx": (y02, "deux tableaux l'un sous l'autre"),
    "Y03 adherents poterie.xlsx": (y03, "un tableau aéré par une colonne vide"),
    "Y04 fiche traiteur.xlsx": (y04, "parts, réglages sur une autre feuille"),
    "Q01 formules velos.pptx": (q01, "deux cartes à photo et bandeau"),
    "Q02 toit couvreur.pptx": (q02, "frise sur un trait, tableau serré"),
}


def tout(dossier: Path):
    for nom, (f, _) in FICHIERS.items():
        f(str(dossier / nom))
