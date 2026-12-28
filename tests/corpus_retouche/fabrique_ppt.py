# ruff: noqa: E741
"""Sept présentations d'artisans, toutes différentes. Noms et prix inventés. Lancé par fabriquer.sh, sans l'application."""

from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.enum.shapes import MSO_SHAPE as F
from pptx.enum.text import PP_ALIGN
from pptx.util import Cm, Pt

from tests.corpus_retouche.fabrique_word import image


def rgb(x):
    return RGBColor.from_string(x)


def forme(s, g, x, y, l, h, fond=None, trait=None, nom=None):
    f = s.add_shape(g, Cm(x), Cm(y), Cm(l), Cm(h))
    if fond:
        f.fill.solid()
        f.fill.fore_color.rgb = rgb(fond)
    else:
        f.fill.background()
    if trait:
        f.line.color.rgb = rgb(trait)
    else:
        f.line.fill.background()
    f.shadow.inherit = False
    if nom:
        f.name = nom
    return f


def texte(s, x, y, l, h, lignes, taille=16, encre="222222", gras=False, centre=False, police="Calibri", nom=None, dans=None):
    f = dans or s.add_textbox(Cm(x), Cm(y), Cm(l), Cm(h))
    t = f.text_frame
    t.word_wrap = True
    if nom:
        f.name = nom
    for k, x_ in enumerate(lignes if isinstance(lignes, (list, tuple)) else [lignes]):
        p = t.paragraphs[0] if k == 0 else t.add_paragraph()
        r = p.add_run()
        r.text = x_
        r.font.size = Pt(taille)
        r.font.bold = gras
        r.font.color.rgb = rgb(encre)
        r.font.name = police
        if centre:
            p.alignment = PP_ALIGN.CENTER
    return f


def vide(large=33.867, haut=19.05):
    p = Presentation()
    p.slide_width, p.slide_height = Cm(large), Cm(haut)
    return p


def page(p):
    return p.slides.add_slide(p.slide_layouts[6]).shapes


def couverture(p, titre, sous, fond, encre="FFFFFF"):
    s = page(p)
    forme(s, F.RECTANGLE, 0, 0, 33.867, 19.05, fond)
    texte(s, 3, 6.5, 27, 3, titre, 44, encre, True)
    texte(s, 3, 10.5, 27, 2, sous, 20, encre)
    return s


def fin(p, titre, lignes, encre):
    s = page(p)
    texte(s, 3, 5, 27, 3, titre, 36, encre, True)
    texte(s, 3, 9, 27, 5, lignes, 20)
    return s


def p01(c):  # Menuisière : trois cartes, un dessin d'outil posé à gauche de chaque carte (hors de la carte), bandeau en bas
    p = vide()
    couverture(p, "Trois niveaux de finition", "Menuiserie Aurore Lescure, Figeac", "3B2A1E")
    s = page(p)
    texte(s, 1.5, 0.8, 30, 1.8, "Choisissez votre finition", 32, "3B2A1E", True)
    for k, (n, px, l) in enumerate(
        (
            ("Brute", "480 €", ("Bois poncé", "Prêt à peindre")),
            ("Huilée", "620 €", ("Deux couches d’huile", "Entretien une fois par an")),
            ("Vernie", "790 €", ("Vernis mat trois couches", "Garantie cinq ans")),
        )
    ):
        x = 3 + 10.3 * k
        forme(s, F.ROUNDED_RECTANGLE, x, 4, 7.6, 10.5, "F4EDE4", "C9B79C")
        forme(s, F.RECTANGLE, x - 1.5, 5, 0.5, 4.2, "8C6239", nom=f"Manche {k + 1}")
        forme(s, F.TRAPEZOID, x - 2.0, 9.2, 1.5, 1.8, "9AA0A6", nom=f"Lame {k + 1}")
        texte(s, x + 0.4, 4.5, 6.8, 1.5, n, 24, "3B2A1E", True, True)
        texte(s, x + 0.4, 6.3, 6.8, 1.6, px, 28, "8C6239", True, True)
        texte(s, x + 0.4, 8.6, 6.8, 4, l, 14, centre=True)
    forme(s, F.RECTANGLE, 0, 17.4, 33.867, 1.65, "3B2A1E")
    texte(s, 1.5, 17.6, 30, 1.2, "Prix au mètre carré, pose comprise", 14, "FFFFFF")
    fin(p, "On en parle ?", ("Aurore Lescure, 05 65 00 77 88", "aurore@exemple.invalid"), "3B2A1E")
    p.save(c)


def p02(c):  # Architecte d'intérieur : modèles de PowerPoint avec emplacements, photos légendées, commentaires de l'orateur
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[0])
    s.shapes.title.text = "Rénover sans se tromper"
    s.placeholders[1].text = "Agence Clémence Vidal, Albi"
    s.notes_slide.notes_text_frame.text = "Se présenter en une minute."
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text = "Ce que je fais pour vous"
    b = s.placeholders[1].text_frame
    b.text = "Une visite conseil de deux heures : 180 €"
    for x, n in (("Un plan d’aménagement : 25 € le m²", 0), ("Plan coté et vue en trois dimensions", 1), ("Le suivi du chantier : 9 % des travaux", 0)):
        q = b.add_paragraph()
        q.text = x
        q.level = n
    s.notes_slide.notes_text_frame.text = "Rappeler que la visite est déduite si le plan est commandé."
    s = p.slides.add_slide(p.slide_layouts[3])
    s.shapes.title.text = "Avant, après"
    s.placeholders[1].text = "Cuisine de 1974, fermée"
    s.placeholders[2].text = "Cuisine ouverte, 14 m²"
    for k in (0, 1):
        s.shapes.add_picture(image(320, 200, (90, 110 + 60 * k, 120), "paysage"), Cm(1.6 + 12 * k), Cm(9), Cm(10), Cm(6.2))
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Le calendrier"
    t = s.shapes.add_table(4, 3, Cm(1.5), Cm(5), Cm(22), Cm(6)).table
    for r, x in enumerate((("Étape", "Durée", "Prix"), ("Visite", "2 h", "180 €"), ("Plans", "3 semaines", "1 050 €"), ("Chantier", "2 mois", "2 700 €"))):
        for k, y in enumerate(x):
            t.cell(r, k).text = y
    p.save(c)


def p03(c):  # Gîte : tableau de saison avec en-tête fusionné et ligne de total, photo à droite
    p = vide(25.4, 19.05)
    s = page(p)
    s.add_picture(image(500, 380, (60, 110, 90), "paysage"), 0, 0, Cm(25.4), Cm(19.05))
    f = forme(s, F.RECTANGLE, 0, 13, 25.4, 3.4, "FFFFFF")
    texte(s, 1, 13.2, 23, 3, "Le Mas des Cigales, Uzès", 34, "2F5D50", True, dans=f)
    s = page(p)
    texte(s, 1.2, 0.8, 23, 1.8, "Nos prix à la semaine", 30, "2F5D50", True)
    g = s.add_table(6, 4, Cm(1.2), Cm(3.5), Cm(15.5), Cm(9))
    t = g.table
    for k, l in enumerate((5, 3.5, 3.5, 3.5)):
        t.columns[k].width = Cm(l)
    t.cell(0, 0).merge(t.cell(1, 0))
    t.cell(0, 1).merge(t.cell(0, 3))
    t.cell(0, 0).text = "Logement"
    t.cell(0, 1).text = "Saison"
    for r, x in enumerate(
        (
            ("", "Basse", "Moyenne", "Haute"),
            ("La Magnanerie", "560 €", "720 €", "980 €"),
            ("Le Moulin", "430 €", "590 €", "790 €"),
            ("Le Cabanon", "310 €", "420 €", "560 €"),
            ("Tout le mas", "1 300 €", "1 730 €", "2 330 €"),
        ),
        1,
    ):
        for k, y in enumerate(x):
            if y:
                t.cell(r, k).text = y
                t.cell(r, k).text_frame.paragraphs[0].runs[0].font.size = Pt(14)
    s.add_picture(image(240, 320, (180, 120, 60), "paysage"), Cm(17.6), Cm(3.5), Cm(6.6), Cm(8.8))
    texte(s, 1.2, 14, 23, 2, ("Draps et ménage compris. Taxe de séjour en plus.", "Animaux acceptés au Cabanon seulement."), 14)
    fin(p, "Réserver", ("04 66 00 21 21", "Arrhes de 25 %"), "2F5D50")
    p.save(c)


def p04(c):  # Charcutier : bandes horizontales, prix à droite, un rond numéroté à gauche, traits de séparation
    p = vide()
    couverture(p, "Nos paniers de fin d’année", "Maison Taillefer, Aurillac", "7A1F2B")
    s = page(p)
    texte(s, 1.5, 0.7, 30, 1.8, "Quatre paniers à offrir", 30, "7A1F2B", True)
    for k, (n, d, px) in enumerate(
        (
            ("Le Montagnard", "Saucisson, jambon cru, cantal", "29 €"),
            ("Le Gourmand", "Foie gras, confit, figues", "54 €"),
            ("Le Familial", "Terrines, rillettes, boudin blanc", "46 €"),
            ("Le Prestige", "Truffe, foie gras entier, vin", "98 €"),
        )
    ):
        y = 3.4 + 3.4 * k
        forme(s, F.RECTANGLE, 1.5, y, 30.8, 2.8, "FBF3EC")
        f = forme(s, F.OVAL, 2, y + 0.4, 2, 2, "7A1F2B")
        texte(s, 0, 0, 0, 0, str(k + 1), 20, "FFFFFF", True, True, dans=f)
        texte(s, 4.8, y + 0.2, 18, 1.2, n, 20, "7A1F2B", True)
        texte(s, 4.8, y + 1.4, 18, 1.2, d, 14)
        texte(s, 25, y + 0.6, 6.6, 1.6, px, 28, "7A1F2B", True, True)
        l = s.add_connector(MSO_CONNECTOR.STRAIGHT, Cm(24.4), Cm(y + 0.4), Cm(24.4), Cm(y + 2.4))
        l.line.color.rgb = rgb("C9A98F")
        l.line.width = Pt(1.5)
    fin(p, "Commandez avant le 18 décembre", ("04 71 00 35 35", "Retrait en boutique ou livraison à 8 €"), "7A1F2B")
    p.save(c)


def p05(c):  # Pressing : quatre cartes groupées en carré, chacune un groupe de formes (fond, pictogramme, texte, prix)
    p = vide()
    couverture(p, "Le pressing qui vient à vous", "Pressing Lavandin, Manosque", "2C4A6E")
    s = page(p)
    texte(s, 1.5, 0.7, 30, 1.8, "Ce qu’on nettoie", 30, "2C4A6E", True)
    for k, (n, px, d) in enumerate(
        (
            ("Chemise", "3,90 €", "lavée, repassée, sur cintre"),
            ("Costume", "17,50 €", "deux pièces, sous housse"),
            ("Robe de mariée", "95 €", "à la main, trois semaines"),
            ("Couette", "29 €", "toutes tailles, séchage doux"),
        )
    ):
        x, y = 1.5 + 15.8 * (k % 2), 3.2 + 7.4 * (k // 2)
        g = s.add_group_shape()
        g.name = f"Carte {n}"
        z = g.shapes
        forme(z, F.ROUNDED_RECTANGLE, x, y, 15, 6.6, "E9EFF6")
        forme(z, F.OVAL, x + 0.6, y + 1.5, 3.4, 3.4, "2C4A6E")
        forme(z, F.CROSS, x + 1.5, y + 2.4, 1.6, 1.6, "FFFFFF")
        texte(z, x + 4.6, y + 0.8, 10, 1.4, n, 22, "2C4A6E", True)
        texte(z, x + 4.6, y + 2.4, 10, 1.4, d, 14)
        texte(z, x + 4.6, y + 4, 10, 1.6, px, 26, "C2571A", True)
    texte(s, 1.5, 17.9, 30, 1, "Enlèvement gratuit dès 25 €", 14)
    fin(p, "Prendre rendez-vous", ("04 92 00 12 12",), "2C4A6E")
    p.save(c)


def p06(c):  # Maçon : étapes en flèches, numéros dans des ronds, textes dessous, graphique sur la diapositive d'après
    p = vide()
    couverture(p, "Votre extension en quatre étapes", "Bâti Rouergue, Millau", "374A3C")
    s = page(p)
    texte(s, 1.5, 0.7, 30, 1.8, "Comment ça se passe", 30, "374A3C", True)
    for k, (n, d, t) in enumerate(
        (
            ("Visite", "2 h", ("On mesure et on écoute",)),
            ("Plans", "3 semaines", ("Dépôt du permis", "Choix des matériaux")),
            ("Gros œuvre", "8 semaines", ("Fondations", "Murs et toiture")),
            ("Finitions", "4 semaines", ("Enduits", "Remise des clés")),
        )
    ):
        x = 1.5 + 7.8 * k
        f = forme(s, F.CHEVRON, x, 4, 7.4, 3, "B7C9A8" if k % 2 else "8FA97C")
        texte(s, 0, 0, 0, 0, n, 18, "1E2B21", True, True, dans=f)
        f = forme(s, F.OVAL, x + 2.7, 7.6, 1.8, 1.8, "374A3C")
        texte(s, 0, 0, 0, 0, str(k + 1), 16, "FFFFFF", True, True, dans=f)
        texte(s, x + 0.3, 9.8, 6.6, 1.2, d, 18, "374A3C", True, True)
        texte(s, x + 0.3, 11.2, 6.6, 3, t, 14, centre=True)
    s = page(p)
    texte(s, 1.5, 0.7, 30, 1.8, "Où va votre budget", 30, "374A3C", True)
    d = CategoryChartData()
    d.categories = ["Gros œuvre", "Toiture", "Finitions"]
    d.add_series("Part en %", (48, 27, 25))
    s.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Cm(2), Cm(3.5), Cm(20), Cm(12), d)
    texte(s, 23, 5, 9, 6, ("Une extension de 25 m² :", "52 000 € TTC"), 20, "374A3C", True)
    fin(p, "Une question ?", ("05 65 00 90 90",), "374A3C")
    p.save(c)


def p07(c):  # Institut : carte des soins en deux colonnes de texte avec tabulations, trois photos avec prix dans une pastille
    p = vide()
    s = couverture(p, "La carte des soins", "Institut Séréna, Cassis", "6E4B63")
    s = page(p)
    texte(s, 1.5, 0.7, 30, 1.8, "Visage et corps", 30, "6E4B63", True)
    texte(s, 1.5, 3, 14.5, 9, ("Visage", "Soin éclat, 45 min\t48 €", "Soin hydratant, 1 h\t62 €", "Gommage, 30 min\t29 €"), 18)
    texte(s, 17.5, 3, 14.5, 9, ("Corps", "Modelage du dos, 30 min\t39 €", "Modelage complet, 1 h\t72 €", "Enveloppement d’algues\t58 €"), 18)
    s = page(p)
    texte(s, 1.5, 0.7, 30, 1.8, "Trois cadeaux à offrir", 30, "6E4B63", True)
    for k, (n, px) in enumerate((("Pause", "48 €"), ("Évasion", "95 €"), ("Rituel", "140 €"))):
        x = 1.5 + 10.6 * k
        s.add_picture(image(300, 200, (110, 75 + 30 * k, 99), "paysage"), Cm(x), Cm(3.4), Cm(9.6), Cm(6.4))
        f = forme(s, F.OVAL, x + 7, 8.4, 3, 3, "D9A441")
        texte(s, 0, 0, 0, 0, px, 16, "FFFFFF", True, True, dans=f)
        texte(s, x, 11.8, 9.6, 1.4, n, 22, "6E4B63", True, True)
        texte(s, x, 13.4, 9.6, 1.4, "bon valable un an", 14, centre=True)
    p.save(c)


FICHIERS = {
    "P01 finitions menuisiere.pptx": (p01, "trois cartes, dessins posés à côté"),
    "P02 architecte interieur.pptx": (p02, "emplacements de modèle, photos, notes"),
    "P03 prix gite.pptx": (p03, "tableau à en-tête fusionné"),
    "P04 paniers charcutier.pptx": (p04, "bandes horizontales numérotées"),
    "P05 services pressing.pptx": (p05, "cartes groupées en carré"),
    "P06 etapes macon.pptx": (p06, "flèches, ronds, graphique"),
    "P07 soins institut.pptx": (p07, "listes à tabulations, photos et pastilles"),
}


def tout(dossier: Path):
    for nom, (f, _) in FICHIERS.items():
        f(str(dossier / nom))
