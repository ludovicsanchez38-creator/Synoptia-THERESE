# ruff: noqa: E741, E743
"""Dix Word d'artisans, tous différents. Noms, adresses et prix inventés. Lancé par fabriquer.sh, sans l'application."""

from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageDraw


def image(l=240, h=120, fond=(20, 90, 110), forme="rond"):
    im = Image.new("RGB", (l, h), (255, 255, 255))
    d = ImageDraw.Draw(im)
    if forme == "rond":
        d.ellipse((8, 8, h - 8, h - 8), fill=fond)
        d.rectangle((h + 8, h // 3, l - 10, h // 2), fill=fond)
    else:
        d.rectangle((0, 0, l, h), fill=fond)
        d.polygon([(0, h), (l // 3, h // 3), (l // 2, h * 2 // 3), (l * 3 // 4, h // 5), (l, h)], fill=(235, 220, 190))
    b = BytesIO()
    im.save(b, "PNG")
    b.seek(0)
    return b


def fond(case, couleur):
    case._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{couleur}"/>'))


def ecrire(case, texte, gras=False, couleur=None, droite=False, taille=None, centre=False):
    p = case.paragraphs[0]
    lignes = texte.split("\n")
    for k, ligne in enumerate(lignes):
        p = p if k == 0 else case.add_paragraph()
        r = p.add_run(ligne)
        r.bold = gras or None
        if couleur:
            r.font.color.rgb = RGBColor.from_string(couleur)
        if taille:
            r.font.size = Pt(taille)
        if droite:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if centre:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return p


def largeurs(t, cm):
    t.autofit = False
    for rang in t.rows:
        for c, l in zip(rang.cells, cm, strict=False):
            c.width = Cm(l)
    for col, l in zip(t.columns, cm, strict=False):
        col.width = Cm(l)


def champ(p, code, vu="1"):
    for genre, texte in (("begin", None), (None, code), ("separate", None), ("t", vu), ("end", None)):
        r = p.add_run()
        if genre in ("begin", "separate", "end"):
            e = OxmlElement("w:fldChar")
            e.set(qn("w:fldCharType"), genre)
            r._r.append(e)
        elif genre == "t":
            r.text = texte
        else:
            e = OxmlElement("w:instrText")
            e.set(qn("xml:space"), "preserve")
            e.text = f" {texte} "
            r._r.append(e)


def base(police="Calibri", taille=10.5, marges=(2, 2, 2, 2)):
    d = Document()
    s = d.styles["Normal"]
    s.font.name = police
    s.font.size = Pt(taille)
    s.paragraph_format.space_after = Pt(4)
    x = d.sections[0]
    x.page_width, x.page_height = Cm(21), Cm(29.7)
    x.top_margin, x.bottom_margin, x.left_margin, x.right_margin = (Cm(m) for m in marges)
    return d


def zone_de_texte(p, lignes, x=11.5, y=0.5, l=6, h=2.2, fond_="FFF4D6"):
    paras = "".join(
        f'<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="22"/></w:rPr><w:t xml:space="preserve">{t}</w:t></w:r></w:p>' for t in lignes
    )

    def e(c):
        return int(c * 360000)

    p.add_run()._r.append(
        parse_xml(f'''<w:drawing {nsdecls("w")} xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">
<wp:anchor distT="0" distB="0" distL="114300" distR="114300" simplePos="0" relativeHeight="251659264" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>
<wp:positionH relativeFrom="column"><wp:posOffset>{e(x)}</wp:posOffset></wp:positionH><wp:positionV relativeFrom="paragraph"><wp:posOffset>{e(y)}</wp:posOffset></wp:positionV>
<wp:extent cx="{e(l)}" cy="{e(h)}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapSquare wrapText="bothSides"/><wp:docPr id="77" name="Encadré 77"/><wp:cNvGraphicFramePr/>
<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp><wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{e(l)}" cy="{e(h)}"/></a:xfrm><a:prstGeom prst="roundRect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="{fond_}"/></a:solidFill><a:ln w="12700"><a:solidFill><a:srgbClr val="C58B1B"/></a:solidFill></a:ln></wps:spPr>
<wps:txbx><w:txbxContent>{paras}</w:txbxContent></wps:txbx><wps:bodyPr rot="0" wrap="square" lIns="91440" tIns="45720" rIns="91440" bIns="45720" anchor="ctr"/></wps:wsp></a:graphicData></a:graphic></wp:anchor></w:drawing>''')
    )


def w01(c):  # Plombier : devis, logo et adresse en tête dans un tableau, lots, totaux fusionnés à droite, pied avec pages
    d = base("Arial", 10)
    s = d.sections[0]
    t = s.header.add_table(1, 2, Cm(17))
    t.rows[0].cells[0].paragraphs[0].add_run().add_picture(image(), width=Cm(3.6))
    ecrire(t.rows[0].cells[1], "Plomberie Kervadec\n8 venelle du Puits, 29200 Brest\n02 98 55 01 22", droite=True)
    p = s.footer.paragraphs[0]
    p.add_run("SIRET 000 111 222 00033, assurance décennale Mutuelle Fictive  -  page ")
    champ(p, "PAGE")
    p.add_run(" sur ")
    champ(p, "NUMPAGES")
    ti = d.add_paragraph()
    r = ti.add_run("DEVIS DV-2027-014")
    r.bold = True
    r.font.size = Pt(18)
    r.font.color.rgb = RGBColor(0x14, 0x5A, 0x6E)
    d.add_paragraph("Brest, le 11 janvier 2027")
    d.add_paragraph("Client : Mme Soizic Le Goff, 3 rue de Siam, 29200 Brest")
    d.add_paragraph("Objet : remplacement du ballon et reprise de la salle d’eau")
    t = d.add_table(1, 5)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for case, x in zip(t.rows[0].cells, ("Désignation", "Qté", "Unité", "PU HT", "Total HT"), strict=False):
        ecrire(case, x, True, "FFFFFF", x in ("PU HT", "Total HT"))
        fond(case, "145A6E")

    def lot(x):
        r = t.add_row().cells
        m = r[0].merge(r[4])
        ecrire(m, x, True)
        fond(m, "DCEBEF")

    def l(a, q, u, pu, tot):
        r = t.add_row().cells
        for k, x in enumerate((a, q, u, pu, tot)):
            ecrire(r[k], x, droite=k in (1, 3, 4))

    lot("Lot 1 - Eau chaude")
    l("Chauffe-eau thermodynamique 200 l", "1", "u", "2 190,00 €", "2 190,00 €")
    l("Dépose et évacuation de l’ancien ballon", "1", "forfait", "145,00 €", "145,00 €")
    lot("Lot 2 - Salle d’eau")
    l("Mitigeur thermostatique de douche", "2", "u", "172,00 €", "344,00 €")
    l("Tube multicouche diamètre 20", "14", "m", "9,50 €", "133,00 €")
    l("Main-d’œuvre, compagnon", "16", "h", "52,00 €", "832,00 €")
    for a, b in (("Total HT", "3 644,00 €"), ("TVA 10 %", "364,40 €"), ("Total TTC", "4 008,40 €")):
        r = t.add_row().cells
        m = r[0].merge(r[3])
        ecrire(m, a, True, droite=True)
        ecrire(r[4], b, True, droite=True)
    largeurs(t, (8, 1.5, 1.8, 2.7, 3))
    d.add_paragraph()
    d.add_paragraph("Acompte de 30 % à la commande, soit 1 202,52 €. Le solde à la fin des travaux.")
    d.add_paragraph("Devis valable deux mois. Bon pour accord, date et signature :")
    d.save(c)


def w02(c):  # Couvreur : contrat de trois pages, articles numérotés par Word, sauts de page, note de bas de page, signatures
    d = base("Georgia", 11, (2.5, 2.2, 2.5, 2.5))
    s = d.sections[0]
    s.header.paragraphs[0].text = "Toitures Mazaud, contrat de travaux n° 27-03"
    s.header.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p = s.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    champ(p, "PAGE")
    d.add_heading("Contrat de travaux de couverture", 0)
    d.add_paragraph(
        "Entre Toitures Mazaud, 12 route de Seilhac, 19000 Tulle, représentée par Denis Mazaud, et M. Étienne Roubeyrie, 5 impasse des Chênes, 19150 Laguenne."
    )
    n = d.styles["List Number"]

    def art(titre, *textes):
        p = d.add_paragraph(style=n)
        r = p.add_run(titre)
        r.bold = True
        r.font.color.rgb = RGBColor(0x8A, 0x2E, 0x1F)
        p.paragraph_format.keep_with_next = True
        for x in textes:
            d.add_paragraph(x).paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    art(
        "Objet",
        "Le présent contrat porte sur la réfection du versant sud de la toiture, 86 m² en ardoise naturelle, crochets inox et liteaux neufs.",
        "Les gouttières sont conservées.",
    )
    art(
        "Prix",
        "Le prix est fixé à 14 850,00 € HT, soit 16 335,00 € TTC avec une TVA de 10 %.",
        "Un acompte de 30 %, soit 4 900,50 € TTC, est versé à la signature. Le solde, soit 11 434,50 € TTC, est réglé à la réception des travaux.",
    )
    art("Délais", "Les travaux commencent le 15 mars 2027 et durent trois semaines, hors intempéries.")
    d.add_page_break()
    art("Obligations de l’entreprise", "L’entreprise protège les abords, bâche chaque soir et évacue les gravats.")
    for x in ("échafaudage aux normes, posé et déposé par ses soins ;", "bennes et tri des déchets ;", "nettoyage du jardin en fin de chantier."):
        d.add_paragraph(x, style="List Bullet")
    art("Obligations du client", "Le client laisse l’accès libre de 7 h 30 à 18 h et fournit l’eau et l’électricité.")
    art("Assurance", "L’entreprise est couverte par une assurance décennale n° 45-778-XB.")
    p = d.add_paragraph()
    r = p.add_run()
    r.add_break(WD_BREAK.PAGE)
    art("Résiliation", "En cas d’annulation avant le début des travaux, l’acompte de 4 900,50 € TTC reste acquis à l’entreprise.")
    art("Litiges", "Les parties recherchent d’abord un accord amiable. À défaut, le tribunal de Tulle est compétent.")
    d.add_paragraph("Fait à Tulle, en deux exemplaires, le ____________")
    t = d.add_table(2, 2)
    ecrire(t.cell(0, 0), "Pour l’entreprise\nDenis Mazaud")
    ecrire(t.cell(0, 1), "Le client\nÉtienne Roubeyrie", droite=True)
    t.rows[1].height = Cm(2.5)
    d.save(c)


def w03(c):  # Ostéopathe : tarifs à points de conduite, centrés, encadré posé à côté
    d = base("Garamond", 13, (2.5, 2, 3, 3))
    p = d.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Cabinet Aubrac Ostéopathie")
    r.font.size = Pt(26)
    r.font.color.rgb = RGBColor(0x3C, 0x5E, 0x3A)
    p = d.add_paragraph("Marius Aubrac, 14 place du Foirail, 12000 Rodez")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = d.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("~ Tarifs 2027 ~").italic = True
    zone_de_texte(p, ["Sur rendez-vous", "05 65 00 44 11"], x=10.5, y=0.6, l=5, h=1.6)

    def l(a, b, gras=False):
        p = d.add_paragraph()
        p.paragraph_format.tab_stops.add_tab_stop(Cm(14), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        r = p.add_run(a)
        r.bold = gras
        p.add_run("\t")
        p.add_run(b).bold = True

    def titre(x):
        p = d.add_paragraph()
        r = p.add_run(x.upper())
        r.bold = True
        r.font.color.rgb = RGBColor(0x3C, 0x5E, 0x3A)
        p.paragraph_format.space_before = Pt(14)

    titre("Au cabinet")
    l("Première consultation, une heure", "65 €")
    l("Consultation de suivi", "55 €")
    l("Nourrisson, jusqu’à un an", "50 €")
    l("Sportif, avec bilan", "70 €")
    titre("À domicile")
    l("Dans Rodez", "75 €")
    l("Jusqu’à 20 km", "85 €")
    p = d.add_paragraph("Forfait de trois consultations de suivi : 150 €, à utiliser dans l’année.")
    p.paragraph_format.space_before = Pt(16)
    d.add_paragraph("Règlement en espèces ou par chèque. Une séance annulée moins de 24 h avant est due.").runs[0].italic = True
    d.save(c)


def w04(c):  # Fleuriste : une ligne de mise en page, un tableau de prix à gauche, une photo et une liste à droite
    d = base("Verdana", 9.5, (1.5, 1.5, 1.5, 1.5))
    d.add_heading("Les fleurs de votre mariage", 1)
    d.add_paragraph("Atelier Pivoine, 6 quai de la Loire, 37000 Tours, pour Mlle Anaïs Bourreau et M. Hugo Lemesle, le 22 mai 2027")
    m = d.add_table(1, 2)
    g, dr = m.rows[0].cells
    largeurs(m, (10.5, 7.5))
    ecrire(g, "Ce que nous préparons", True, "9C3D5A")
    t = g.add_table(1, 3)
    t.style = "Light List Accent 2"
    for case, x in zip(t.rows[0].cells, ("Pièce", "Nombre", "Prix TTC"), strict=False):
        ecrire(case, x, True)
    for x in (
        ("Bouquet de la mariée", "1", "120,00 €"),
        ("Bouquets des témoins", "4", "180,00 €"),
        ("Centres de table", "12", "540,00 €"),
        ("Arche de la cérémonie", "1", "390,00 €"),
        ("Total", "", "1 230,00 €"),
    ):
        for case, y in zip(t.add_row().cells, x, strict=False):
            ecrire(case, y)
    g.add_paragraph("Livraison comprise à moins de 15 km.")
    dr.paragraphs[0].add_run().add_picture(image(300, 200, (156, 61, 90), "paysage"), width=Cm(6.5))
    dr.add_paragraph("Les fleurs de saison")
    for x in ("pivoines et renoncules", "feuillage d’eucalyptus", "gypsophile, sans supplément"):
        dr.add_paragraph(x, style="List Bullet")
    d.add_paragraph("Acompte de 40 % à la réservation, soit 492,00 €. Solde le jour de la livraison.")
    d.save(c)


def w05(c):  # Auto-école : dépliant en deux colonnes de journal, listes à puces avec prix, bandeau d'images
    d = base("Trebuchet MS", 11, (1.5, 1.5, 1.8, 1.8))
    p = d.add_paragraph()
    p.add_run().add_picture(image(700, 90, (200, 80, 30), "paysage"), width=Cm(17.4))
    p = d.add_paragraph()
    r = p.add_run("Auto-école du Rempart")
    r.bold = True
    r.font.size = Pt(22)
    d.add_paragraph("2 rue du Rempart, 84000 Avignon, 04 90 00 71 71")
    s = d.add_section(WD_SECTION.CONTINUOUS)
    co = s._sectPr.find(qn("w:cols"))
    if co is None:
        co = OxmlElement("w:cols")
        s._sectPr.append(co)
    co.set(qn("w:num"), "2")
    co.set(qn("w:space"), "567")
    co.set(qn("w:sep"), "1")

    def bloc(titre, *ls):
        p = d.add_paragraph()
        r = p.add_run(titre)
        r.bold = True
        r.font.color.rgb = RGBColor(0xC8, 0x50, 0x1E)
        r.font.size = Pt(14)
        for x in ls:
            d.add_paragraph(x, style="List Bullet")

    bloc("Permis B", "Forfait 20 h : 1 190 €", "Forfait 30 h : 1 640 €", "Heure de conduite en plus : 54 €")
    bloc("Conduite accompagnée", "Formation initiale : 1 290 €", "Rendez-vous pédagogique : 80 €")
    bloc("Code", "En ligne, six mois : 35 €", "En salle, illimité : 120 €")
    bloc("Boîte automatique", "Forfait 13 h : 890 €", "Passerelle vers la boîte manuelle, 7 h : 420 €")
    s = d.add_section(WD_SECTION.CONTINUOUS)
    s._sectPr.find(qn("w:cols")).set(qn("w:num"), "1")
    d.add_paragraph("Paiement en trois fois sans frais. Taux de réussite 2025 affiché à l’agence.")
    d.save(c)


def w06(c):  # Électricien : attestation à remplir, champs de Word, cases à cocher, tableau à cases vides
    d = base("Calibri", 11)
    s = d.sections[0]
    s.header.paragraphs[0].text = "Électricité Barthas\t\tFiche d’intervention"
    d.add_heading("Fiche d’intervention n° 118", 1)

    def sdt(p, texte):
        p._p.append(
            parse_xml(
                f'<w:sdt {nsdecls("w")}><w:sdtPr><w:alias w:val="champ"/><w:text/></w:sdtPr><w:sdtContent><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">{texte}</w:t></w:r></w:sdtContent></w:sdt>'
            )
        )

    p = d.add_paragraph("Client : ")
    sdt(p, "M. Paul Estève")
    p = d.add_paragraph("Adresse : ")
    sdt(p, "7 chemin de la Borie, 81100 Castres")
    p = d.add_paragraph("Date de la visite : ")
    sdt(p, "8 décembre 2026")
    d.add_paragraph("Téléphone : ........................................")
    d.add_paragraph("☒ Dépannage     ☐ Mise aux normes     ☐ Entretien")
    t = d.add_table(5, 3)
    t.style = "Table Grid"
    for r, x in enumerate(
        (
            ("Point contrôlé", "Conforme", "Remarque"),
            ("Tableau électrique", "oui", "disjoncteur 30 mA changé"),
            ("Prises de terre", "oui", ""),
            ("Chauffe-eau", "non", "résistance à remplacer"),
            ("Éclairage extérieur", "", ""),
        )
    ):
        for k, y in enumerate(x):
            ecrire(t.cell(r, k), y, r == 0)
    d.add_paragraph()
    d.add_paragraph("Temps passé : 2 h 30")
    d.add_paragraph("Montant réglé sur place : 148,50 € TTC, dont 13,50 € de TVA")
    p = d.add_paragraph("Signature du client\t\t\tSignature de l’électricien")
    d.add_paragraph("Fait à Castres, le ......................")
    d.save(c)


def w07(c):  # Boulangère : bon de commande, familles fusionnées en hauteur, colonnes vides à remplir
    d = base("Calibri", 11, (1.5, 1.5, 2, 2))
    p = d.add_paragraph()
    r = p.add_run("Bon de commande de la semaine")
    r.bold = True
    r.font.size = Pt(20)
    r.font.color.rgb = RGBColor(0x7B, 0x4B, 0x1E)
    d.add_paragraph("Fournil Escoffre, 1 place du Marché, 46000 Cahors. À rendre le vendredi avant midi.")
    d.add_paragraph("Client : Hôtel des Remparts")
    t = d.add_table(1, 6)
    t.style = "Table Grid"
    for case, x in zip(t.rows[0].cells, ("Famille", "Produit", "Prix HT", "Lundi", "Mercredi", "Vendredi"), strict=False):
        ecrire(case, x, True, centre=True)
        fond(case, "F1E0C8")

    def fam(nom, *ls):
        prem = None
        for a, b, *q in ls:
            r = t.add_row().cells
            prem = prem or r[0]
            ecrire(r[1], a)
            ecrire(r[2], b, droite=True)
            for k, y in enumerate(q):
                ecrire(r[3 + k], y, centre=True)
        m = prem.merge(r[0])
        m.paragraphs[0].add_run(nom).bold = True
        for x in m.paragraphs[1:]:
            x._p.getparent().remove(x._p)

    fam("Pains", ("Baguette tradition", "0,95 €", "40", "40", "60"), ("Pain de campagne 1 kg", "3,80 €", "4", "", "6"), ("Pain de mie", "2,90 €", "", "2", ""))
    fam("Viennoiseries", ("Croissant", "0,85 €", "30", "30", "45"), ("Pain au chocolat", "0,90 €", "30", "30", "45"))
    fam("Pâtisseries", ("Tarte aux pommes, 8 parts", "14,50 €", "", "", "2"), ("Pastis quercynois", "16,00 €", "", "", "1"))
    largeurs(t, (3, 5.2, 2.2, 2.2, 2.2, 2.2))
    d.add_paragraph()
    d.add_paragraph("Livraison offerte dès 60,00 € HT. Pain de campagne aussi en 2 kg, sur commande.")
    d.save(c)


def w08(c):  # Photographe : première page différente, image flottante, encadré ombré, zone de texte, lien
    d = base("Century Gothic", 10.5, (2.8, 2, 2.2, 2.2))
    s = d.sections[0]
    s.different_first_page_header_footer = True
    s.first_page_header.paragraphs[0].add_run().add_picture(image(500, 80, (40, 40, 60), "paysage"), width=Cm(16.6))
    s.header.paragraphs[0].text = "Studio Maëlle Ferrand, reportage de mariage"
    s.footer.paragraphs[0].text = "studio-ferrand.example"
    s.first_page_footer.paragraphs[0].text = "Studio Maëlle Ferrand, 9 rue Haute, 74000 Annecy"
    d.add_heading("Votre reportage photo", 1)
    p = d.add_paragraph("Merci de votre confiance, Léa et Bastien. Voici ce que nous avons prévu pour le 3 juillet 2027.")
    zone_de_texte(p, ["Réservé jusqu’au", "31 janvier 2027"], x=11, y=1.2, l=5, h=1.8, fond_="E8EDF7")
    d.add_heading("Ce que comprend la formule", 2)
    for x in (
        "La préparation, la cérémonie, le vin d’honneur et la soirée jusqu’à minuit",
        "400 photos retouchées, livrées en six semaines",
        "Un album de 40 pages, 30 × 30 cm",
    ):
        d.add_paragraph(x, style="List Bullet")
    p = d.add_paragraph()
    p._p.get_or_add_pPr().append(
        parse_xml(
            f"<w:pBdr {nsdecls('w')}>"
            + "".join(f'<w:{b} w:val="single" w:sz="8" w:space="6" w:color="28283C"/>' for b in ("top", "left", "bottom", "right"))
            + "</w:pBdr>"
        )
    )
    p._p.pPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="EEF0F6"/>'))
    p.add_run("Prix de la formule : ").bold = True
    r = p.add_run("1 9")
    r.bold = True
    r.font.size = Pt(15)
    r = p.add_run("50 € TTC")
    r.bold = True
    r.font.size = Pt(15)
    d.add_heading("En option", 2)
    t = d.add_table(3, 2)
    t.style = "Light Shading Accent 1"
    for r, x in enumerate((("Option", "Prix TTC"), ("Second photographe", "450 €"), ("Album parents, 20 pages", "180 €"))):
        ecrire(t.cell(r, 0), x[0])
        ecrire(t.cell(r, 1), x[1], droite=True)
    d.add_page_break()
    d.add_heading("Conditions", 2)
    d.add_paragraph("Un acompte de 585 € TTC, soit 30 %, réserve la date. Le solde de 1 365 € TTC est réglé le jour du mariage.")
    d.add_paragraph("Au-delà de minuit, chaque heure commencée est facturée 120 € TTC.")
    d.save(c)


def w09(c):  # Paysagiste : portrait, puis une page couchée avec un calendrier de douze mois, puis portrait
    d = base("Calibri", 11)
    d.sections[0].header.paragraphs[0].text = "Jardins Peyrol, contrat d’entretien annuel"
    d.add_heading("Entretien du jardin, année 2027", 1)
    d.add_paragraph("Client : Copropriété Les Micocouliers, 30 avenue Jean-Moulin, 34500 Béziers")
    d.add_paragraph("Le forfait annuel est de 3 960,00 € TTC, payé en douze mensualités de 330,00 € TTC.")
    d.add_paragraph("Le détail des passages est à la page suivante.")
    s = d.add_section(WD_SECTION.NEW_PAGE)
    s.orientation = WD_ORIENT.LANDSCAPE
    s.page_width, s.page_height = Cm(29.7), Cm(21)
    s.left_margin = s.right_margin = Cm(1.5)
    d.add_heading("Calendrier des passages", 2)
    t = d.add_table(1, 13)
    t.style = "Table Grid"
    for case, x in zip(t.rows[0].cells, ("Travaux", *["Jan", "Fév", "Mar", "Avr", "Mai", "Juin", "Juil", "Août", "Sep", "Oct", "Nov", "Déc"]), strict=False):
        ecrire(case, x, True, taille=9)
        fond(case, "DDE9D3")
    for nom, m in (("Tonte", "001222221100"), ("Taille des haies", "000010001000"), ("Désherbage", "001111111000"), ("Ramassage des feuilles", "000000000221")):
        for case, y in zip(t.add_row().cells, (nom, *("" if x == "0" else x for x in m)), strict=False):
            ecrire(case, y, taille=9)
    s = d.add_section(WD_SECTION.NEW_PAGE)
    s.orientation = WD_ORIENT.PORTRAIT
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(2)
    d.add_heading("Conditions", 2)
    d.add_paragraph("Un passage en plus est facturé 95,00 € TTC. Le contrat se renouvelle chaque année, sauf avis donné deux mois avant.")
    d.add_paragraph("À Béziers, le ______________")
    d.save(c)


def w10(c):  # Coiffeuse : deux listes de prix côte à côte dans une seule grille, colonne vide au milieu
    d = base("Lucida Sans", 10.5, (1.8, 1.8, 1.8, 1.8))
    p = d.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Salon Odile")
    r.font.size = Pt(28)
    r.font.color.rgb = RGBColor(0x5B, 0x2A, 0x6E)
    p = d.add_paragraph("18 rue des Arceaux, 30000 Nîmes, 04 66 00 18 18")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    t = d.add_table(1, 5)
    r = t.rows[0].cells
    ecrire(r[0].merge(r[1]), "Femmes", True, "5B2A6E", taille=14)
    ecrire(r[3].merge(r[4]), "Hommes et enfants", True, "5B2A6E", taille=14)
    for x in (
        ("Coupe et brushing", "42 €", "", "Coupe homme", "24 €"),
        ("Couleur racines", "38 €", "", "Coupe et barbe", "34 €"),
        ("Balayage", "75 €", "", "Barbe seule", "15 €"),
        ("Permanente", "68 €", "", "Garçon, moins de 12 ans", "16 €"),
        ("Chignon de mariée", "90 €", "", "Fille, moins de 12 ans", "19 €"),
        ("Soin profond", "18 €", "", "", ""),
    ):
        c5 = t.add_row().cells
        for k, y in enumerate(x):
            ecrire(c5[k], y, droite=k in (1, 4))
    largeurs(t, (5.6, 1.8, 1.2, 6, 1.8))
    d.add_paragraph()
    p = d.add_paragraph("Carte de fidélité : la dixième coupe à moitié prix.")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.runs[0].italic = True
    d.save(c)


FICHIERS = {
    "W01 devis plombier.docx": (w01, "tableau à lots, totaux fusionnés, logo en tête"),
    "W02 contrat couvreur.docx": (w02, "contrat de trois pages, articles numérotés"),
    "W03 tarifs osteopathe.docx": (w03, "points de conduite, encadré posé"),
    "W04 mariage fleuriste.docx": (w04, "tableaux imbriqués côte à côte, photo"),
    "W05 depliant auto-ecole.docx": (w05, "deux colonnes de journal, puces"),
    "W06 fiche electricien.docx": (w06, "formulaire à champs et cases"),
    "W07 commande boulangere.docx": (w07, "familles fusionnées en hauteur, cases vides"),
    "W08 formule photographe.docx": (w08, "première page différente, encadrés, zone de texte"),
    "W09 entretien paysagiste.docx": (w09, "page couchée au milieu, calendrier"),
    "W10 tarifs coiffeuse.docx": (w10, "deux listes côte à côte dans une grille"),
}


def tout(dossier: Path):
    for nom, (f, _) in FICHIERS.items():
        f(str(dossier / nom))
