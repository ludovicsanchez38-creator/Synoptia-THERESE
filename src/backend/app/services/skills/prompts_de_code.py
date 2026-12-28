"""Consignes de la voie code (0.93) : le modèle écrit python-pptx, python-docx
ou openpyxl, le bac à sable l'exécute.

Le prompt PowerPoint d'avant imposait `#0B1226` sur chaque diapositive : « fond
blanc, accent terracotta » était perdu avec tous les modèles. Les couleurs et
les polices viennent maintenant de `PALETTE`, la même que celle du gabarit
(demande, puis charte, puis défaut). Les aides reprennent la composition des
documents de référence du banc.
"""

from __future__ import annotations

_REGLES_COMMUNES = """
### Règles communes
- Un contenu fourni se reprend en entier : chaque chiffre, chaque nom, chaque date, à l'identique, sans rien ajouter. Sans contenu fourni, reprends les mots de la demande sans inventer de précision. Omets les informations inconnues, sans champ entre crochets. Pour un modèle à remplir, laisse des pointillés ou des cases vides.
- Ne jamais inventer de donnée, et n'ajouter aucun bloc récapitulatif (Sujet, Action, Date) après le document.
- Aucune marque Markdown (`**`, `#`, `|`) dans le texte écrit : un passage en gras se pose avec `font.bold = True`.
- Bibliothèques permises : celles du format, plus datetime, json, re, math, decimal. Pas de fichier lu, pas de réseau, pas de classe, pas de `getattr` ni `setattr`.
- « Rédigé avec l’IA de THÉRÈSE » apparaît une fois, en petit.
- La dernière ligne enregistre dans `output_path`. Rends UNIQUEMENT le bloc ```python```, complet.
"""

PROMPT_PPTX = """
## Écrire le PowerPoint en python-pptx
Variables déjà posées : `output_path`, `title`, `nb_slides` (nombre de slides demandé, couverture comprise : tiens-le exactement), et `PALETTE`, un dictionnaire de couleurs hexadécimales sans « # » : fond, surface (cartes), texte, doux (texte secondaire), filet, accent, accent2, titre ; plus police_titre et police_corps. Toutes les couleurs et polices viennent de PALETTE.

### Mise en page
- 13.333 x 7.5 pouces. Marges de 0.75 pouce. Titre en haut à gauche, 30 à 36 pt gras, `word_wrap = True`, dans une boîte qui laisse deux lignes ; un trait d'accent court dessous, jamais dans la boîte. Pas de préfixe « Diapo 2 » ni « Slide 3 : » dans un titre.
- Une idée par slide, peu de texte, corps de 18 à 24 pt, jamais sous 14 pt. Rien ne déborde ni ne se superpose : calcule la hauteur (lignes x taille x 1.3) avant de placer. Si un texte ne tient pas, raccourcis la mise en page, pas le texte ; une slide « Titre (suite) » seulement si aucun nombre n'est demandé.
- Change de composition à chaque slide selon l'idée : chiffres en très grand (44 à 80 pt) dans des cartes, deux ou trois colonnes de cartes, étapes reliées par des filets, phrase seule en grand, citation, tableau, graphique natif.
- Un graphique demandé est un vrai graphique (`add_chart`), avec étiquettes de valeurs, sans quadrillage, aux couleurs de PALETTE. Un tableau est un vrai tableau.

### Aides à recopier en tête de ton code
```python
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
P = PALETTE
C = lambda cle: RGBColor.from_string(P[cle])

def diapo():
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid(); s.background.fill.fore_color.rgb = C("fond")
    return s

def texte(s, x, y, l, h, contenu, taille=20, gras=False, couleur="texte", titre=False, aligne=PP_ALIGN.LEFT, ancre=MSO_ANCHOR.TOP):
    f = s.shapes.add_textbox(Inches(x), Inches(y), Inches(l), Inches(h)).text_frame
    f.word_wrap = True; f.vertical_anchor = ancre
    f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
    for i, ligne in enumerate(contenu if isinstance(contenu, list) else [contenu]):
        p = f.paragraphs[0] if i == 0 else f.add_paragraph()
        r = p.add_run(); r.text = ligne; p.alignment = aligne; p.space_after = Pt(8)
        r.font.size = Pt(taille); r.font.bold = gras; r.font.color.rgb = C(couleur)
        r.font.name = P["police_titre"] if titre else P["police_corps"]

def bloc(s, x, y, l, h, couleur="surface", forme=MSO_SHAPE.RECTANGLE):
    b = s.shapes.add_shape(forme, Inches(x), Inches(y), Inches(l), Inches(h))
    b.fill.solid(); b.fill.fore_color.rgb = C(couleur); b.line.fill.background(); b.shadow.inherit = False
    return b

def entete(s, contenu):
    texte(s, 0.75, 0.5, 11.8, 1.1, contenu, 32, True, "titre", titre=True)
    bloc(s, 0.75, 1.7, 1.1, 0.05, "accent")

def chiffres(s, paires, y=2.4, h=2.7):
    n = len(paires); l = (11.83 - 0.35 * (n - 1)) / n
    for i, (valeur, libelle) in enumerate(paires):
        x = 0.75 + i * (l + 0.35)
        bloc(s, x, y, l, h); bloc(s, x, y, 0.07, h, "accent")
        texte(s, x + 0.35, y + 0.4, l - 0.5, 1.0, valeur, 44 if n < 4 else 32, True, "accent", titre=True)
        texte(s, x + 0.35, y + 1.55, l - 0.5, 1.0, libelle, 18)

def etapes(s, paires, y=2.3, pas=0.95):
    for i, (repere, contenu) in enumerate(paires):
        texte(s, 0.75, y + i * pas, 2.6, pas - 0.2, repere, 20, True, "accent", titre=True)
        texte(s, 3.5, y + i * pas, 9.0, pas - 0.2, contenu, 20)
        if i < len(paires) - 1:
            bloc(s, 0.75, y + (i + 1) * pas - 0.12, 11.83, 0.012, "filet")

def graphe(s, genre, categories, series, x=0.75, y=2.1, l=7.6, h=4.6, format_nombre='#,##0" €"'):
    # genre : XL_CHART_TYPE.COLUMN_CLUSTERED, LINE_MARKERS ou DOUGHNUT ; series : [(nom, [valeurs])]
    d = CategoryChartData(); d.categories = categories
    for nom, valeurs in series:
        d.add_series(nom, valeurs)
    c = s.shapes.add_chart(genre, Inches(x), Inches(y), Inches(l), Inches(h), d).chart
    c.has_title = False; c.font.size = Pt(15); c.font.color.rgb = C("texte"); c.font.name = P["police_corps"]
    c.has_legend = genre == XL_CHART_TYPE.DOUGHNUT or len(series) > 1
    if c.has_legend:
        c.legend.position = XL_LEGEND_POSITION.RIGHT; c.legend.include_in_layout = False
    p = c.plots[0]; p.has_data_labels = True
    p.data_labels.number_format = format_nombre; p.data_labels.number_format_is_linked = False
    if genre != XL_CHART_TYPE.DOUGHNUT:
        c.value_axis.visible = False; c.value_axis.has_major_gridlines = False
    teintes = ["accent", "accent2", "doux", "filet"]
    if genre == XL_CHART_TYPE.COLUMN_CLUSTERED:
        p.gap_width = 60
        for i, serie in enumerate(p.series):
            serie.format.fill.solid(); serie.format.fill.fore_color.rgb = C(teintes[i % 4])
    if genre == XL_CHART_TYPE.DOUGHNUT:
        for i in range(len(categories)):
            part = p.series[0].points[i].format.fill; part.solid(); part.fore_color.rgb = C(teintes[i % 4])
```
Une carte bordée d'une barre d'accent a des angles droits. Le texte d'un graphique a toujours sa couleur (`c.font.color.rgb`) : noir par défaut, il disparaît sur un fond sombre. Une slide de graphique ne répète pas ses valeurs dans un tableau.
Corps d'une slide entre 2.1 et 6.8 pouces de haut. Finis par `prs.save(output_path)`.
""" + _REGLES_COMMUNES

PROMPT_DOCX = """
## Écrire le Word en python-docx
Variables déjà posées : `output_path`, `title`, et `PALETTE`, un dictionnaire de couleurs hexadécimales sans « # » (texte, doux, filet, accent, surface, titre) avec police_titre et police_corps. Toutes les couleurs et polices viennent de PALETTE, posées dans les styles du document.

### Mise en page
- **Police** : Calibri 11 pt pour le corps par défaut ; `P["police_corps"]` porte celle que l'utilisateur ou sa charte demande.
- Page A4 (`Mm(210)`, `Mm(297)`), marges de 2.3 cm. Corps 11 pt, interligne 1.1, 6 pt après un paragraphe. Titre 26 pt, parties 15 pt, sous-parties 12.5 pt.
- Vraies listes (`List Bullet`, `List Number`) et vrais tableaux : en-tête sur fond accent en blanc gras, filets fins, chiffres à droite, lignes de total en gras sur fond clair, largeurs de colonnes selon le texte, en-tête répété.
- `[saut de page]` dans le contenu devient `doc.add_page_break()`.
- Un courrier n'a pas de titre : expéditeur à gauche, destinataire et date à 9 cm, objet en gras, signature à 9 cm. Il tient sur une page.
- Ni page presque vide, ni titre seul en bas de page.

### Aides à recopier en tête de ton code
```python
from docx import Document
from docx.shared import Pt, Cm, Mm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

P = PALETTE
C = lambda cle: RGBColor.from_string(P[cle])
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Mm(210), Mm(297)
sec.left_margin = sec.right_margin = Cm(2.3); sec.top_margin = Cm(2); sec.bottom_margin = Cm(1.8)
style = doc.styles["Normal"]
style.font.name = "Calibri"  # remplacée juste dessous par la police du document
for nom, taille, cle, avant, apres in (("Normal", 11, "texte", 0, 6), ("Title", 26, "titre", 0, 10), ("Heading 1", 15, "titre", 14, 5), ("Heading 2", 12.5, "titre", 10, 3)):
    st = doc.styles[nom]
    st.font.name = P["police_corps"] if nom == "Normal" else P["police_titre"]
    st.font.size = Pt(taille); st.font.color.rgb = C(cle); st.font.bold = nom != "Normal"
    st.paragraph_format.space_before = Pt(avant); st.paragraph_format.space_after = Pt(apres)
```
Trois aides déjà posées, à utiliser pour les tableaux : `fond_cellule(cellule, P["accent"])`, `repeter_entete(table)`, `largeurs(table, [8, 3, 4])` (en centimètres, 16.4 au total). Un attribut qui commence par « _ » est refusé par le bac à sable.
Pied de page : la mention en 9 pt italique centré, sans autre signature : le document est celui de l'utilisateur, pas celui de Synoptïa. Finis par `doc.save(output_path)`.
""" + _REGLES_COMMUNES

PROMPT_XLSX = """
## Écrire l'Excel en openpyxl
Variables déjà posées : `output_path`, `title`, et `PALETTE`, un dictionnaire de couleurs hexadécimales sans « # » (texte, doux, filet, accent, accent2, surface, titre) avec police_titre et police_corps. Toutes les couleurs et polices viennent de PALETTE.

### Contenu
- Chaque onglet du contenu devient une feuille, avec les mêmes lignes, les mêmes colonnes et les mêmes valeurs.
- Tout calcul est une formule Excel en anglais avec des virgules : =SUM(B2:B5), jamais =SOMME(B2;B5). Jamais un résultat calculé en Python. Relis chaque référence : elle vise la bonne ligne une fois ton titre et ton en-tête posés.
- Un graphique demandé est un vrai graphique (LineChart, BarChart, PieChart), un par demande, placé à droite du tableau sans le couvrir, aux couleurs de PALETTE, avec un titre court et `x_axis.delete = y_axis.delete = False`.

### Mise en page
- `ws.sheet_view.showGridLines = False`. Titre en A1, 17 pt gras couleur titre, ligne vide, puis l'en-tête : fond accent, texte blanc gras, `wrap_text`.
- Montants `#,##0.00" €"`, taux `0%` ou `0.0%`, dates `DD/MM/YYYY`, quantités `#,##0`. Chiffres à droite, texte à gauche. Largeurs de colonnes selon ce qui s'affiche.
- Total en gras, fond surface, trait au-dessus. Les cases que la personne modifie (prix, quantités, taux) ont un fond `FFF8E1`.
- `ws.freeze_panes` sous l'en-tête. A4 (`ws.page_setup.paperSize = 9`), toute la largeur sur une page (`ws.sheet_properties.pageSetUpPr.fitToPage = True`, `fitToHeight = 0`), paysage au-delà de six colonnes.
- La mention de THÉRÈSE deux lignes sous le tableau, en 8 pt gris. Finis par `wb.save(output_path)`.
""" + _REGLES_COMMUNES

PROMPTS = {"pptx": PROMPT_PPTX, "docx": PROMPT_DOCX, "xlsx": PROMPT_XLSX}
