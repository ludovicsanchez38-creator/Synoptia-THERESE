"""Sept fichiers témoins, écrits une fois les corrections rangées en commits : rien n'a été corrigé d'après eux. Leur taux est celui qui se compare à un métier neuf."""

from datetime import date
from pathlib import Path

from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.formatting.rule import DataBarRule
from openpyxl.utils import get_column_letter as L
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE as F
from pptx.util import Cm as C

from tests.corpus_retouche.fabrique_excel import EUR, mettre
from tests.corpus_retouche.fabrique_ppt import fin, forme, page, texte, vide
from tests.corpus_retouche.fabrique_word import base, ecrire, fond, image, largeurs


def t01(c):  # Imprimeur : lettre avec deux blocs d'adresse, petit tableau de factures, signature en image
    d = base("Calibri", 11, (2, 2, 2.5, 2.5))
    for x in ("Imprimerie Fabre", "17 rue des Teinturiers", "84000 Avignon"):
        d.add_paragraph(x).paragraph_format.space_after = Pt(0)
    for x in ("Librairie Le Marque-Page", "À l’attention de Mme Sylvie Noguès", "3 place Pie, 84000 Avignon"):
        p = d.add_paragraph(x)
        p.paragraph_format.left_indent = Cm(9)
        p.paragraph_format.space_after = Pt(0)
    p = d.add_paragraph("Avignon, le 6 janvier 2027")
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p = d.add_paragraph()
    p.add_run("Objet : ").bold = True
    p.add_run("deux factures en attente")
    d.add_paragraph("Madame,")
    d.add_paragraph("Sauf erreur de ma part, ces deux factures restent à régler, pour un total de 1 284,00 € TTC.")
    t = d.add_table(4, 3)
    t.style = "Light Grid Accent 1"
    for r, x in enumerate(
        (("Facture", "Date", "Montant TTC"), ("F-2026-311", "12/11/2026", "864,00 €"), ("F-2026-327", "02/12/2026", "420,00 €"), ("Total", "", "1 284,00 €"))
    ):
        for k, y in enumerate(x):
            ecrire(t.cell(r, k), y, droite=k == 2)
    d.add_paragraph("Un virement avant le 20 janvier m’arrangerait. Je reste à votre disposition au 04 90 00 32 32.")
    d.add_paragraph("Bien cordialement,")
    d.add_paragraph().add_run().add_picture(image(160, 60, (30, 30, 90)), width=Cm(3.5))
    d.add_paragraph("Lionel Fabre")
    d.save(c)


def t02(c):  # Pharmacie : planning couché, en-tête sur deux rangs, cases en couleur
    d = base("Arial", 10)
    s = d.sections[0]
    s.orientation = WD_ORIENT.LANDSCAPE
    s.page_width, s.page_height = Cm(29.7), Cm(21)
    p = d.add_paragraph()
    r = p.add_run("Planning de la semaine du 11 janvier 2027")
    r.bold = True
    r.font.size = Pt(16)
    t = d.add_table(2, 7)
    t.style = "Table Grid"
    a = t.rows[0].cells
    ecrire(a[0].merge(t.rows[1].cells[0]), "Équipe", True, centre=True)
    for k, j in enumerate(("Lundi", "Mardi", "Mercredi")):
        m = a[1 + 2 * k].merge(a[2 + 2 * k])
        ecrire(m, j, True, centre=True)
        fond(m, "DAE8FC")
        [ecrire(t.rows[1].cells[1 + 2 * k + z], x, centre=True) for z, x in enumerate(("Matin", "Soir"))]
    for n, js in (("Hélène", "C-CRC-"), ("Samir", "RC-CC-"), ("Lucie", "--C-RC")):
        cs = t.add_row().cells
        ecrire(cs[0], n, True)
        for k, x in enumerate(js):
            v = {"C": "Comptoir", "R": "Réserve", "-": ""}[x]
            ecrire(cs[k + 1], v, centre=True)
            (fond(cs[k + 1], "D5E8D4" if x == "C" else "FFF2CC") if v else None)
    d.add_paragraph("Fermeture à 19 h 30. Garde le mercredi soir.")
    d.save(c)


def t03(c):  # Savonnière : photo à gauche, texte et prix en grand à droite, tableau des formats dessous
    d = base("Garamond", 12, (1.8, 1.8, 2, 2))
    m = d.add_table(1, 2)
    g, r = m.rows[0].cells
    largeurs(m, (7, 10))
    g.paragraphs[0].add_run().add_picture(image(220, 260, (120, 150, 110), "paysage"), width=Cm(6))
    ecrire(r, "Savon à l’huile d’olive", True, "5B7553", taille=22)
    for x in ("saponifié à froid, séché six semaines", "sans colorant ni huile de palme"):
        r.add_paragraph(x, style="List Bullet")
    q = r.add_paragraph()
    z = q.add_run("6,50 €")
    z.bold = True
    z.font.size = Pt(28)
    z.font.color.rgb = RGBColor(0xB0, 0x5A, 0x2A)
    r.add_paragraph("les 100 g, au marché de Forcalquier")
    d.add_heading("Les formats", 2)
    t = d.add_table(4, 3)
    t.style = "Medium Shading 1 Accent 3"
    for r_, x in enumerate((("Format", "Poids", "Prix"), ("Pain", "100 g", "6,50 €"), ("Bloc", "300 g", "17,00 €"), ("Coffret", "4 × 100 g", "24,00 €"))):
        for k, y in enumerate(x):
            ecrire(t.cell(r_, k), y)
    d.save(c)


def t04(c):  # Menuisier : devis avec coordonnées en haut des deux côtés, tableau au milieu, remise, acompte
    w = Workbook()
    f = w.active
    f.title = "Devis"
    mettre(f, "A1", "Menuiserie Pagès", gras=True, taille=14)
    mettre(f, "A2", "12 rue du Four, 46100 Figeac")
    mettre(f, "D1", "Client", gras=True)
    mettre(f, "D2", "Mme Aline Bories")
    mettre(f, "D3", "5 quai Bessières, 46100 Figeac")
    mettre(f, "A5", "Devis n°", gras=True)
    mettre(f, "B5", "2027-08")
    mettre(f, "D5", "Date", gras=True)
    mettre(f, "E5", date(2027, 1, 11), "dd/mm/yyyy")
    for k, x in enumerate(("Ouvrage", "Qté", "PU HT", "Remise", "Total HT")):
        mettre(f, f"{L(k + 1)}8", x, gras=True, fond="E7DCC8", bord=True)
    for i, (n, q, p, z) in enumerate((("Porte d’entrée en chêne", 1, 2350, 0.05), ("Fenêtre deux vantaux", 3, 780, 0.1), ("Pose et réglages", 14, 48, 0))):
        r = 9 + i
        for col, v, y in (("A", n, None), ("B", q, None), ("C", p, EUR), ("D", z, "0%"), ("E", f"=B{r}*C{r}*(1-D{r})", EUR)):
            mettre(f, f"{col}{r}", v, y, bord=True)
    for r, a, y in ((13, "Total HT", "=SUM(E9:E11)"), (14, "TVA 10 %", "=E13*10%"), (15, "Total TTC", "=E13+E14"), (16, "Acompte 40 %", "=ROUND(E15*0.4,2)")):
        mettre(f, f"D{r}", a, gras=True)
        mettre(f, f"E{r}", y, EUR, gras=True)
    mettre(f, "A18", "Bon pour accord, date et signature")
    f.column_dimensions["A"].width = 32
    f.column_dimensions["D"].width = 15
    f.column_dimensions["E"].width = 16
    w.save(c)


def t05(c):  # Chauffagiste : avancement des chantiers, barres de progression, liste de téléphones à côté, sans total
    w = Workbook()
    f = w.active
    f.title = "Chantiers"
    for k, x in enumerate(("Chantier", "Début", "Fin", "Jours", "Avancement", None, "Équipe", "Téléphone")):
        if x:
            mettre(f, f"{L(k + 1)}1", x, gras=True, fond="D6DCE4", bord=True)
    for i, (n, a, b, p) in enumerate(
        (
            ("Gymnase", date(2027, 1, 4), date(2027, 1, 22), 0.4),
            ("Mme Vidal", date(2027, 1, 11), date(2027, 1, 15), 0),
            ("École Jaurès", date(2027, 2, 8), date(2027, 2, 26), 0),
            ("Hôtel Bellevue", date(2026, 12, 1), date(2027, 1, 8), 0.9),
        )
    ):
        r = i + 2
        for col, v, y in (("A", n, None), ("B", a, "dd/mm/yyyy"), ("C", b, "dd/mm/yyyy"), ("D", f"=C{r}-B{r}+1", "0"), ("E", p, "0%")):
            mettre(f, f"{col}{r}", v, y, bord=True)
    mettre(f, "A7", "Dernier jour", gras=True)
    mettre(f, "C7", "=MAX(C2:C5)", "dd/mm/yyyy", gras=True)
    mettre(f, "D7", "=SUM(D2:D5)", "0", gras=True)
    for i, (n, t) in enumerate((("Omar", "0600000031"), ("Vincent", "0600000032"), ("Théo", "0600000033"))):
        mettre(f, f"G{i + 2}", n)
        mettre(f, f"H{i + 2}", t, "@")
    f.conditional_formatting.add("E2:E5", DataBarRule("num", 0, "num", 1, color="63BE7B"))
    f.column_dimensions["A"].width = 20
    [setattr(f.column_dimensions[x], "width", 13) for x in "BCEGH"]
    w.save(c)


def t06(c):  # Fleuriste : modèle de PowerPoint, deux contenus, liste numérotée, tableau
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[0])
    s.shapes.title.text = "Fleurir votre entreprise"
    s.placeholders[1].text = "Atelier Corolle, Dijon"
    s = p.slides.add_slide(p.slide_layouts[3])
    s.shapes.title.text = "Deux façons de faire"
    for k, ls in ((1, ("Abonnement", "Un bouquet par semaine", "85 € par mois")), (2, ("À la demande", "Livré le jour même", "à partir de 35 €"))):
        t = s.placeholders[k].text_frame
        t.text = ls[0]
        for x in ls[1:]:
            q = t.add_paragraph()
            q.text = x
            q.level = 1
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Ils nous font confiance"
    t = s.shapes.add_table(4, 2, C(2), C(5), C(21), C(6)).table
    for r, x in enumerate((("Client", "Depuis"), ("Cabinet Morel", "2021"), ("Hôtel Philippe", "2023"), ("Clinique du Parc", "2024"))):
        for k, y in enumerate(x):
            t.cell(r, k).text = y
    p.save(c)


def t07(c):  # Coach sportif : trois cartes d'un seul cadre chacune, avec titre, prix et puces dans le même texte
    p = vide()
    s = page(p)
    texte(s, 1.5, 0.7, 30, 1.8, "Mes trois programmes", 30, "0B3954", True)
    for k, ls in enumerate(
        (
            ("Reprise", "45 €", "une séance par semaine", "bilan compris"),
            ("Forme", "80 €", "deux séances par semaine", "suivi par message"),
            ("Marathon", "150 €", "quatre séances par semaine", "plan sur douze semaines"),
        )
    ):
        f = forme(s, F.ROUNDED_RECTANGLE, 1.5 + 10.6 * k, 4, 9.6, 10, "E0F2F1", "0B3954")
        texte(s, 0, 0, 0, 0, ls, 18, "0B3954", centre=True, dans=f)
    fin(p, "On commence quand ?", ("06 00 00 44 44",), "0B3954")
    p.save(c)


FICHIERS = {
    "T01 relance imprimeur.docx": (t01, "lettre, deux adresses, petit tableau"),
    "T02 planning pharmacie.docx": (t02, "planning couché, en-tête sur deux rangs"),
    "T03 savon.docx": (t03, "photo à gauche, prix en grand, tableau"),
    "T04 devis menuisier.xlsx": (t04, "coordonnées en haut, remise, acompte"),
    "T05 chantiers chauffagiste.xlsx": (t05, "avancement, téléphones à côté"),
    "T06 fleurs entreprise.pptx": (t06, "modèle à deux contenus, tableau"),
    "T07 coach.pptx": (t07, "trois cartes d'un seul cadre"),
}


def tout(dossier: Path):
    for nom, (f, _) in FICHIERS.items():
        f(str(dossier / nom))
