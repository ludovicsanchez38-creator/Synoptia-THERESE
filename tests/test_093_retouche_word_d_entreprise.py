"""0.93, chasse « retouche » : le Word d'une entreprise, avec ce que Word y met vraiment.

Sommaire et lettre à tabulations, notes de bas de page, tableaux imbriqués d'un devis,
en-tête en tableau, adresse dans une zone de texte : relire le fichier sans rien changer
le salissait déjà, et un mot demandé s'y perdait. Données inventées.
"""
import re
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.commun import blocs, permis
from app.services.retouche.word import retoucher_word
from docx import Document
from docx.opc.constants import CONTENT_TYPE, RELATIONSHIP_TYPE
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm

NOTE = "Relevé fait le 8 décembre, bâtiment occupé."
_ZONE = (
    f'<w:p {nsdecls("w", "wp", "a")} xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" xmlns:v="urn:schemas-microsoft-com:vml">'
    '<w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wp:inline><wp:extent cx="900000" cy="900000"/>'
    '<wp:docPr id="7" name="Zone"/><a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
    '<wps:wsp><wps:txbx><w:txbxContent>{x}</w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp></a:graphicData></a:graphic></wp:inline></w:drawing>'
    '</mc:Choice><mc:Fallback><w:pict><v:shape><v:textbox><w:txbxContent>{x}</w:txbxContent></v:textbox></v:shape></w:pict></mc:Fallback>'
    '</mc:AlternateContent></w:r></w:p>')


def _tableau(cote, lignes):
    t = cote.add_table(rows=len(lignes), cols=len(lignes[0]))
    for rang, ligne in zip(t.rows, lignes, strict=True):
        for case, texte in zip(rang.cells, ligne, strict=True):
            case.text = texte
    return t


@pytest.fixture
def document(tmp_path: Path) -> Path:
    d = Document()
    entete = d.sections[0].header.add_table(1, 2, Cm(16))
    entete.cell(0, 0).text, entete.cell(0, 1).text = "Menuiserie Fictive", "Dossier 14, version 2"
    adresse = "".join(f"<w:p><w:r><w:t>{x}</w:t></w:r></w:p>" for x in ("Mairie inventée", "2 place du Marché"))
    d.element.body.insert(0, parse_xml(_ZONE.format(x=adresse)))
    d.add_heading("Rapport et devis", 0)
    d.add_paragraph("Sommaire")
    for ligne in ("Constat\t1", "Devis\t2", "Suites\t3"):
        d.add_paragraph(ligne)
    d.add_heading("Constat", 1)
    p = d.add_paragraph("Douze portes ferment mal")
    renvoi = OxmlElement("w:footnoteReference")
    renvoi.set(qn("w:id"), "2")
    p.add_run()._r.append(renvoi)
    p.add_run(". Les ferme-portes datent de 2004.")
    d.add_heading("Devis", 1)
    page = d.add_table(1, 2)
    page.cell(0, 0).text = "Acompte de 30 % à la commande.\nSolde à la fin."
    _tableau(page.cell(0, 1), [("Total HT", "5 400 €"), ("Total TTC", "5 940 €")])
    _tableau(d, [("Réf.", "Désignation", "Prix"), ("V1", "Volet battant\npeinture comprise", "2 060 €"), ("P1", "Porte en chêne", "3 340 €")])
    d.add_heading("Suites", 1)
    d.add_paragraph("Réf. :\tF-097\tÉchéance :\t30/11/2026")
    d.add_paragraph("Une visite de contrôle est prévue en octobre.")
    notes = (f'<w:footnotes {nsdecls("w")}><w:footnote w:type="separator" w:id="0"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
             f'<w:footnote w:id="2"><w:p><w:r><w:footnoteRef/></w:r><w:r><w:t xml:space="preserve"> {NOTE}</w:t></w:r></w:p></w:footnote></w:footnotes>')
    d.part.relate_to(Part(PackURI("/word/footnotes.xml"), CONTENT_TYPE.WML_FOOTNOTES, notes.encode(), d.part.package), RELATIONSHIP_TYPE.FOOTNOTES)
    chemin = tmp_path / "rapport.docx"
    d.save(chemin)
    return chemin


def _markdown(texte: str) -> str:
    """Le même texte, comme un modèle le récrit : les lignes à tabulations deviennent des tableaux."""
    sortie, bloc = [], []
    for ligne in [*texte.split("\n"), "\u200b"]:
        if "\t" in ligne:
            bloc.append(ligne.split("\t"))
            continue
        if not ligne.strip() and bloc:
            continue
        if bloc:
            # Un tableau par nombre de colonnes, comme le modèle les distingue.
            for largeur in dict.fromkeys(len(x) for x in bloc):
                rangs = [x for x in bloc if len(x) == largeur]
                sortie += ["", "| " + " | ".join(rangs[0]) + " |", "|" + " --- |" * largeur, *("| " + " | ".join(x) + " |" for x in rangs[1:]), ""]
            bloc = []
        sortie.append(ligne)
    return "\n".join(sortie[:-1])


def _tout(chemin: Path) -> list[str]:
    """Tous les paragraphes du fichier, notes et en-têtes compris."""
    import zipfile

    with zipfile.ZipFile(chemin) as archive:
        pieces = [archive.read(n).decode() for n in sorted(archive.namelist()) if re.match(r"word/(document|header\d*|footnotes)\.xml", n)]
    return ["".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p)) for x in pieces for p in re.split(r"</w:p>", x)]


def test_le_modele_lit_l_adresse_et_les_tableaux_cote_a_cote(document):
    lu = (extract_text(document) or "").split("\n\n")
    assert lu[:2] == ["Mairie inventée", "2 place du Marché"]  # une seule fois : la copie de repli ne se lit pas
    i = lu.index("Total HT\t5 400 €")
    assert lu[i - 1:i + 2] == ["Acompte de 30 % à la commande.\nSolde à la fin.", "Total HT\t5 400 €", "Total TTC\t5 940 €"]


@pytest.mark.parametrize("ecrire", [str, _markdown])
def test_relu_tel_quel_le_fichier_ne_bouge_pas(document, tmp_path, ecrire):
    bilan = retoucher_word(document, ecrire(extract_text(document) or ""), tmp_path / "s.docx")
    assert not bilan.change() and not bilan.gardes, bilan
    assert _tout(tmp_path / "s.docx") == _tout(document)


@pytest.mark.parametrize("ecrire", [str, _markdown])
@pytest.mark.parametrize(("avant", "apres"), [
    ("Échéance :\t30/11/2026", "Échéance :\t15/12/2026"),  # une ligne à tabulations
    (NOTE, "Relevé fait le 9 décembre, bâtiment occupé."),  # une note de bas de page
    ("Total TTC\t5 940 €", "Total TTC\t6 000 €"),  # un tableau dans une case
    ("version 2", "version 3"),  # l'en-tête, en tableau
    ("2 place du Marché", "4 place du Marché"),  # une zone de texte
    ("peinture comprise", "peinture offerte"),  # la seconde ligne d'une case
    ("Suites", "Prochaines étapes"),  # un titre remplacé, et sa ligne du sommaire
])
def test_un_mot_change_ou_qu_il_soit(document, tmp_path, ecrire, avant, apres):
    texte = extract_text(document) or ""
    assert avant in texte
    bilan = retoucher_word(document, ecrire(texte.replace(avant, apres)), tmp_path / "s.docx", permis=permis("change ce passage"))
    mots = [(x, y) for x, y in zip(avant.split("\t"), apres.split("\t"), strict=True) if x != y]
    attendu = _tout(document)
    for x, y in mots:
        attendu = [t.replace(x, y) for t in attendu]
    assert _tout(tmp_path / "s.docx") == attendu
    assert bilan.modifies and not bilan.ajoutes and not bilan.gardes, bilan


def test_une_ligne_ajoutee_garde_ses_tabulations(document, tmp_path):
    texte = (extract_text(document) or "").replace("Échéance :\t30/11/2026", "Échéance :\t30/11/2026\n\nRéf. :\tF-098\tÉchéance :\t31/12/2026")
    retoucher_word(document, texte, tmp_path / "s.docx")
    neuve = next(p for p in Document(str(tmp_path / "s.docx")).paragraphs if "F-098" in p.text)
    assert neuve.text == "Réf. :\tF-098\tÉchéance :\t31/12/2026" and len(neuve._p.findall(".//" + qn("w:tab"))) == 3


def test_une_ligne_de_toute_la_largeur_reste_dans_son_tableau(tmp_path):
    d = Document()
    t = _tableau(d, [("Modèle", "Prix"), ("Volet", "412 €"), ("", "")])
    t.cell(2, 0).merge(t.cell(2, 1)).text = "Prix valables jusqu’au 30 juin, hors dépose"
    d.add_paragraph("Remise à partir de dix volets.")
    d.save(tmp_path / "tarif.docx")
    texte = "| Modèle | Prix |\n| --- | --- |\n| Volet | 430 € |\n\nPrix valables jusqu’au 31 août, hors dépose\n\nRemise à partir de dix volets."
    bilan = retoucher_word(tmp_path / "tarif.docx", texte, tmp_path / "s.docx")
    s = Document(str(tmp_path / "s.docx"))
    assert [x.text for x in s.tables[0].columns[0].cells] == ["Modèle", "Volet", "Prix valables jusqu’au 31 août, hors dépose"]
    assert [p.text for p in s.paragraphs] == ["Remise à partir de dix volets."] and len(bilan.modifies) == 2


def test_des_lignes_a_tabulations_de_longueurs_differentes():
    (tableau,) = blocs("Famille\tPrix HT\t\tDélai\n\n\tFourni\tPosé\n\nVolets\t290 €\t412 €\t5 semaines")
    assert [len(x) for x in tableau.lignes] == [4, 4, 4]


def test_un_meme_intitule_est_la_meme_ligne_et_vider_retire(tmp_path):
    """« Remplis sans réserve et vide la liste » : la ligne « Fermeture » se dédoublait, la liste restait."""
    d = Document()
    d.add_paragraph("Réserves")
    d.add_paragraph("Joint à reprendre sur la porte du garage.")
    _tableau(d, [("Point", "Conforme", "Observation"), ("Aplomb", "Oui", ""), ("Fermeture", "Non", "Porte 3 à régler, voir avec le client")])
    d.save(tmp_path / "fiche.docx")
    texte = "Réserves\n\n| Point | Conforme | Observation |\n| --- | --- | --- |\n| Aplomb | Oui | |\n| Fermeture | Oui | |"
    bilan = retoucher_word(tmp_path / "fiche.docx", texte, tmp_path / "s.docx", permis=permis("Réception sans réserve, et vide la liste des réserves"))
    s = Document(str(tmp_path / "s.docx"))
    assert [c.text for c in s.tables[0].rows[2].cells] == ["Fermeture", "Oui", ""] and len(s.tables[0].rows) == 3
    assert [p.text for p in s.paragraphs] == ["Réserves"] and not bilan.gardes


def test_le_devis_et_le_sommaire_recrits_autrement(tmp_path):
    """Vu avec Mistral : « Date : 18/12/2026 » pour une ligne de tableau, un sommaire à trois colonnes,
    un retour à la ligne tapé dans une case."""
    d = Document()
    _tableau(d, [("Date", "18/12/2026"), ("Client", "Mme Fictive\n8 rue Inventée")])
    for x in ("Article 1 Objet\t1", "Article 2 Prix\t2", "Article 3 Délais\t2"):
        d.add_paragraph(x)
    _tableau(d, [("Pour l’entreprise\nAda Fictive", "Pour le client\nBob Inventé")])
    d.save(tmp_path / "devis.docx")
    texte = ("**Date :** 19/12/2026  \n**Client :** Mme Fictive  \n8 rue Inventée\n\n| Article | Titre | Page |\n| --- | --- | --- |\n"
             "| Article 1 | Objet | 1 |\n| Article 2 | Prix | 2 |\n| Article 3 | Délais | 2 |\n\n"
             "| Pour l’entreprise  \nAda Fictive | Pour le client  \nBob Inventé |\n| --- | --- |")
    bilan = retoucher_word(tmp_path / "devis.docx", texte, tmp_path / "s.docx", permis=permis("Date du 19"))
    assert _tout(tmp_path / "s.docx") == [x.replace("18/12", "19/12") for x in _tout(tmp_path / "devis.docx")]
    assert bilan.modifies == [("18/12/2026", "19/12/2026")] and not bilan.ajoutes


@pytest.fixture
def numerote(tmp_path: Path) -> Path:
    """« Article 1 », « 1.1 » : des numéros que Word calcule, et un sommaire où ils sont écrits."""
    d = Document()
    racine = d.part.numbering_part.element
    niveaux = "".join(f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="{t}"/></w:lvl>' for i, t in enumerate(("Article %1", "%1.%2")))
    racine.insert(0, parse_xml(f'<w:abstractNum {nsdecls("w")} w:abstractNumId="80"><w:multiLevelType w:val="multilevel"/>{niveaux}</w:abstractNum>'))
    racine.append(parse_xml(f'<w:num {nsdecls("w")} w:numId="80"><w:abstractNumId w:val="80"/></w:num>'))
    for ligne in ("Article 1 Objet\t1", "Article 2 Prix\t2"):
        d.add_paragraph(ligne)
    for texte, rang in (("Objet", 0), ("Le contrat porte sur la pose.", 1), ("Prix", 0), ("Le prix est de 900 €.", 1), ("Il est payé à trente jours.", 1)):
        p = d.add_heading(texte, 1) if rang == 0 else d.add_paragraph(texte)
        p._p.get_or_add_pPr().append(parse_xml(f'<w:numPr {nsdecls("w")}><w:ilvl w:val="{rang}"/><w:numId w:val="80"/></w:numPr>'))
    d.save(tmp_path / "contrat.docx")
    return tmp_path / "contrat.docx"


def test_les_numeros_calcules_par_word_se_lisent(numerote):
    assert (extract_text(numerote) or "").split("\n\n") == [
        "Article 1 Objet\t1", "Article 2 Prix\t2", "Article 1 Objet", "1.1 Le contrat porte sur la pose.",
        "Article 2 Prix", "2.1 Le prix est de 900 €.", "2.2 Il est payé à trente jours."]


@pytest.mark.parametrize("ecrire", [
    str, lambda x: x.replace("Article 1 Objet\t1", "Article 1 — Objet — 1").replace("Article 2 Prix\t2", "Article 2 ..... Prix ..... 2").replace("\n\nArticle ", "\n\n## Article "),
    lambda x: x.replace("\n\n2.1 ", "\n\n**2.1** ").replace("\n\n1.1 ", "\n\n").replace("Article 2 Prix\n", "Prix\n")])
def test_un_numero_calcule_ne_s_ecrit_pas_une_seconde_fois(numerote, tmp_path, ecrire):
    bilan = retoucher_word(numerote, ecrire(extract_text(numerote) or ""), tmp_path / "s.docx")
    assert _tout(tmp_path / "s.docx") == _tout(numerote) and not bilan.gardes, bilan


def test_un_article_ajoute_prend_le_numero_de_sa_liste(numerote, tmp_path):
    texte = (extract_text(numerote) or "").replace("2.2 Il est", "2.2 Il est révisé chaque année.\n\n2.3 Il est")
    retoucher_word(numerote, texte, tmp_path / "s.docx", permis=permis("Ajoute que le prix est révisé chaque année"))
    lu = (extract_text(tmp_path / "s.docx") or "").split("\n\n")
    assert lu[-2:] == ["2.2 Il est révisé chaque année.", "2.3 Il est payé à trente jours."]


def test_une_carte_a_points_de_conduite_et_deux_signatures(tmp_path):
    """« Gnocchis à la ⇥ sauge ⇥ 18 € » : le nouveau plat débordait sur la colonne des prix."""
    d = Document()
    for x in ("Risotto aux truffes\t26 €", "Tarte aux noix\t8 €", "Le client\t\t\tLe restaurant"):
        d.add_paragraph(x)
    d.save(tmp_path / "carte.docx")
    texte = "Gnocchis à la sauge\t18 €\n\nTarte aux noix\t8 €\n\nLe client\n\nLe restaurant"
    bilan = retoucher_word(tmp_path / "carte.docx", texte, tmp_path / "s.docx", permis=permis("Des gnocchis à la sauge au lieu du risotto, 18 €"))
    s = Document(str(tmp_path / "s.docx"))
    assert [p.text for p in s.paragraphs] == ["Gnocchis à la sauge\t18 €", "Tarte aux noix\t8 €", "Le client\t\t\tLe restaurant"]
    assert len(s.paragraphs[0]._p.findall(".//" + qn("w:tab"))) == 1 and len(bilan.modifies) == 1 and not bilan.ajoutes


def test_les_couleurs_d_un_planning_word(tmp_path):
    """Une personne ajoutée prenait le bleu « CFA » de sa voisine ; un « Repos » devenu une matinée restait jaune."""
    d = Document()
    t = _tableau(d, [("", "Mardi", "Mercredi"), ("Ada", "9 h - 17 h", "9 h - 17 h"), ("Bob", "Repos", "9 h - 13 h"), ("Lola", "9 h - 17 h", "CFA")])
    for r, c, teinte in ((2, 1, "FFE699"), (3, 2, "BDD7EE")):
        t.cell(r, c)._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{teinte}"/>'))
    d.save(tmp_path / "planning.docx")
    texte = ("| | Mardi | Mercredi |\n| --- | --- | --- |\n| Ada | 9 h - 17 h | 9 h - 17 h |\n| Bob | 14 h - 18 h | 9 h - 13 h |\n| Lola | 9 h - 17 h | CFA |\n"
             "| Zoé | CFA | |")
    retoucher_word(tmp_path / "planning.docx", texte, tmp_path / "s.docx", permis=permis("Bob vient mardi après-midi, ajoute Zoé, au CFA mardi"))
    t = Document(str(tmp_path / "s.docx")).tables[0]

    def teinte(r: int, c: int) -> str:
        fond = t.cell(r, c)._tc.find(f"{qn('w:tcPr')}/{qn('w:shd')}")
        return fond.get(qn("w:fill")) if fond is not None else ""

    assert [teinte(2, 1), teinte(3, 2), teinte(4, 1), teinte(4, 2)] == ["", "BDD7EE", "BDD7EE", ""]


def test_un_modele_de_facture_a_controles_de_contenu(tmp_path):
    """Les modèles de facture de Word enveloppent lignes et cases : elles ne se lisaient pas du tout."""
    def enveloppe(element, ident):
        controle = parse_xml(f'<w:sdt {nsdecls("w")}><w:sdtPr><w:id w:val="{ident}"/></w:sdtPr><w:sdtContent/></w:sdt>')
        element.addprevious(controle)
        controle.find(qn("w:sdtContent")).append(element)

    d = Document()
    t = _tableau(d, [("Désignation", "Montant"), ("Pose de volets", "960 €"), ("Fourniture", "2 060 €")])
    for rang, element in enumerate((t.rows[2].cells[0].paragraphs[0]._p, t.rows[2].cells[1]._tc, t.rows[1]._tr), 11):
        enveloppe(element, rang)
    d.save(tmp_path / "facture.docx")
    texte = extract_text(tmp_path / "facture.docx") or ""
    assert texte == "Désignation\tMontant\n\nPose de volets\t960 €\n\nFourniture\t2 060 €"
    bilan = retoucher_word(tmp_path / "facture.docx", _markdown(texte.replace("960", "990").replace("Fourniture", "Volets")), tmp_path / "s.docx",
                           permis=permis("La pose est à 990 €"))
    assert extract_text(tmp_path / "s.docx") == texte.replace("960", "990").replace("Fourniture", "Volets") and len(bilan.modifies) == 2
    assert len(Document(str(tmp_path / "s.docx")).element.body.findall(".//" + qn("w:sdt"))) == 3


def test_une_case_a_puces_garde_ses_lignes(tmp_path):
    """« Ajoute que le camion fait 19 tonnes » : trois puces d'une case devenaient une seule phrase."""
    d = Document()
    t = _tableau(d, [("Sujet", "Discussion"), ("Livraison", "Le camion arrive lundi. Prévoir :")])
    for x in ("deux personnes ;", "un accès par la cour."):
        t.cell(1, 1).add_paragraph(x, style="List Bullet")
    d.save(tmp_path / "cr.docx")
    texte = "| Sujet | Discussion |\n| --- | --- |\n| Livraison | Le camion arrive lundi. Prévoir : deux personnes ; un accès par la cour. Il fait 19 tonnes. |"
    retoucher_word(tmp_path / "cr.docx", texte, tmp_path / "s.docx", permis=permis("Ajoute qu'il fait 19 tonnes"))
    case = Document(str(tmp_path / "s.docx")).tables[0].cell(1, 1)
    assert [p.text for p in case.paragraphs] == ["Le camion arrive lundi. Prévoir :", "deux personnes ;", "un accès par la cour.", "Il fait 19 tonnes."]
    assert [p.style.name for p in case.paragraphs[1:3]] == ["List Bullet"] * 2


@pytest.mark.parametrize(("demande", "restent"), [
    ("Remplace les volets par trois fenêtres", 1), ("Des fenêtres à la place des volets", 1), ("Trois fenêtres au lieu des volets", 1), ("Ajoute trois fenêtres", 2)])
def test_remplacer_une_ligne_retire_l_ancienne(tmp_path, demande, restent):
    d = Document()
    d.add_paragraph("Devis établi pour la rénovation des menuiseries, valable un mois à compter de ce jour, pose et évacuation comprises.")
    _tableau(d, [("Désignation", "Quantité"), ("Volet battant posé", "6"), ("Porte d’entrée", "1")])
    d.save(tmp_path / "devis.docx")
    texte = ("Devis établi pour la rénovation des menuiseries, valable un mois à compter de ce jour, pose et évacuation comprises.\n\n"
             "| Désignation | Quantité |\n| --- | --- |\n| Porte d’entrée | 1 |\n| Fenêtre un vantail avec store intégré, pose comprise | 3 |")
    bilan = retoucher_word(tmp_path / "devis.docx", texte, tmp_path / "s.docx", permis=permis(demande))
    assert (bilan.gardes if restent == 2 else bilan.retires) == ["Volet battant posé | 6"] and len(bilan.ajoutes) == 1
    lus = [r.cells[0].text for r in Document(str(tmp_path / "s.docx")).tables[0].rows[1:]]
    assert len(lus) == restent + 1 and ("Volet battant posé" in lus) is (restent == 2)


def test_une_ligne_recopiee_a_premiere_case_vide_ne_se_recolle_pas():
    (tableau,) = blocs("Vertige |  | Facture | FA-204\n |  | Échéance | 17/01\nFacturé à |  |  | \nLes Cèdres |  |  | ")
    assert len(tableau.lignes) == 4 and tableau.lignes[1] == ["", "", "Échéance", "17/01"]


def test_un_petit_tableau_recrit_intitule_puis_valeur(tmp_path):
    """« **Contrat** », puis « CDI, 35 heures » à la ligne : le tableau restait, avec un second à côté."""
    d = Document()
    _tableau(d, [("Service", "Restauration"), ("Contrat", "CDI, 30 heures"), ("Salaire", "1 560 € brut")])
    d.add_paragraph("Le poste est ouvert à compter du 15 janvier 2027.")
    d.save(tmp_path / "fiche.docx")
    texte = "**Service**  \nRestauration\n\n**Contrat**  \nCDI, 35 heures\n\n**Salaire**  \n1 820 € brut\n\nLe poste est ouvert à compter du 15 janvier 2027."
    bilan = retoucher_word(tmp_path / "fiche.docx", texte, tmp_path / "s.docx", permis=permis("On passe à 35 heures, 1 820 € brut"))
    assert [c.text for r in Document(str(tmp_path / "s.docx")).tables[0].rows for c in r.cells][3::2] == ["CDI, 35 heures", "1 820 € brut"]
    assert len(bilan.modifies) == 2 and not bilan.ajoutes and not bilan.gardes


def test_un_passage_deplace_ne_se_recopie_pas(tmp_path):
    """« La même fiche pour un plongeur » : la plonge passait en tête, et restait aussi à sa place."""
    d = Document()
    for x in ("Fiche de poste", "Préparer les entrées et les desserts", "Signaler les ruptures de stock", "Assurer la plonge et le nettoyage", "Contrôler les températures"):
        d.add_paragraph(x)
    d.save(tmp_path / "fiche.docx")
    texte = "Fiche de poste\n\nAssurer la plonge et le nettoyage\n\nSignaler les ruptures de stock\n\nContrôler les températures"
    for demande, attendus in (("Pour un plongeur, enlève la cuisine", 4), ("Mets la plonge en premier", 5)):
        bilan = retoucher_word(tmp_path / "fiche.docx", texte, tmp_path / "s.docx", permis=permis(demande))
        lus = [p.text for p in Document(str(tmp_path / "s.docx")).paragraphs]
        assert len(lus) == attendus and lus.count("Assurer la plonge et le nettoyage") == 1 and not bilan.ajoutes
        assert lus.index("Assurer la plonge et le nettoyage") == 1


def test_les_cases_vides_de_la_fin_restent_des_cases():
    (tableau,) = blocs("Code\tDésignation\tTotal\n\nLot 1\t\t\n\nTER\tTerrassement\t1 056 €")
    assert [len(x) for x in tableau.lignes] == [3, 3, 3] and tableau.lignes[1] == ["Lot 1", "", ""]


def test_un_total_recrit_en_lignes_change_d_intitule_et_de_taux(tmp_path):
    """« TVA 20 % : 1 080,00 € », en texte, pour la ligne « TVA 10 % | 540,00 € » du tableau."""
    d = Document()
    d.add_paragraph("Devis établi pour la réfection de la façade, échafaudage compris.")
    _tableau(d, [("Total HT", "5 400,00 €"), ("TVA 10 %", "540,00 €"), ("Total TTC", "5 940,00 €"), ("Valable jusqu’au", "18/01/2027")])
    d.save(tmp_path / "devis.docx")
    texte = ("Devis établi pour la réfection de la façade, échafaudage compris.\n\n**Total HT :** 5 400,00 €  \n**TVA 20 % :** 1 080,00 €  \n"
             "**Total TTC :** 6 480,00 €  \n**Valable jusqu’au :** 18/01/2027")
    bilan = retoucher_word(tmp_path / "devis.docx", texte, tmp_path / "s.docx", permis=permis("Mets la TVA à 20 %"))
    lus = [[c.text for c in r.cells] for r in Document(str(tmp_path / "s.docx")).tables[0].rows]
    assert lus == [["Total HT", "5 400,00 €"], ["TVA 20 %", "1 080,00 €"], ["Total TTC", "6 480,00 €"], ["Valable jusqu’au", "18/01/2027"]]
    assert len(bilan.modifies) == 3 and not bilan.ajoutes and not bilan.gardes


def test_une_carte_recrite_sur_le_meme_plan_se_retouche(tmp_path):
    """« Fais-en la carte de printemps » : chaque plat change, la page reste celle du restaurant."""
    d = Document()
    d.add_heading("Le Bistrot inventé", 0)
    d.add_paragraph("Carte d’hiver, du 1er décembre au 28 février")
    for rubrique, plats in (("Entrées", ("Velouté de potimarron\t9 €", "Terrine maison, pickles\t10 €")),
                            ("Plats", ("Daube d’agneau, polenta\t22 €", "Risotto aux truffes\t26 €")), ("Desserts", ("Tarte aux noix\t8 €", "Poire au miel\t8 €"))):
        d.add_heading(rubrique, 1)
        for plat in plats:
            d.add_paragraph(plat, style="Quote")
    d.save(tmp_path / "carte.docx")
    texte = ("# Le Bistrot inventé\n\nCarte de printemps, du 1er mars au 31 mai\n\n## Entrées\n\nPetits pois et menthe\t9 €\n\nAsperges vertes, œuf mollet\t10 €\n\n"
             "## Plats\n\nAgneau rôti, primeurs\t22 €\n\nTruite, beurre blanc\t26 €\n\n## Desserts\n\nFraises, crème légère\t8 €\n\nTarte au citron\t8 €")
    bilan = retoucher_word(tmp_path / "carte.docx", texte, tmp_path / "s.docx", permis=permis("Fais-en la carte de printemps, en gardant les prix et la présentation"))
    p = Document(str(tmp_path / "s.docx")).paragraphs
    assert [x.text for x in p if x.style.name == "Quote"] == [x for x in texte.split("\n\n") if "€" in x]
    assert p[0].style.name == "Title" and len(p) == 11 and len(bilan.modifies) == 7 and not bilan.ajoutes


def test_un_trait_a_decouper_garde_sa_longueur(tmp_path):
    d = Document()
    for x in ("Bulletin d’inscription, saison 2026-2027", "- " * 34 + "-", "Coupon à garder, signature : ..............................", "Rentrée le mercredi 9 septembre 2026, au dojo du stade."):
        d.add_paragraph(x)
    d.save(tmp_path / "bulletin.docx")
    texte = "Bulletin d’inscription, saison 2027-2028\n\n" + "- " * 60 + "-\n\nCoupon à garder, signature : ..............\n\nRentrée le mercredi 9 septembre 2026, au dojo du stade."
    bilan = retoucher_word(tmp_path / "bulletin.docx", texte, tmp_path / "s.docx", permis=permis("Passe à la saison 2027-2028"))
    lus = [p.text for p in Document(str(tmp_path / "s.docx")).paragraphs]
    assert lus[1] == "- " * 34 + "-" and lus[2].endswith("signature : ..............................") and len(bilan.modifies) == 1


@pytest.mark.parametrize(("demande", "vide"), [("Fais-moi le même planning vierge, à remplir, pour la semaine 3", True), ("Passe le planning à la semaine 3", False)])
def test_le_meme_planning_vierge_ne_garde_pas_les_horaires(tmp_path, demande, vide):
    d = Document()
    d.add_paragraph("Planning du salon, semaine 53, affiché en réserve")
    _tableau(d, [("", "Mardi", "Mercredi"), ("Léa", "9 h - 17 h", "Repos"), ("Tom", "10 h - 19 h", "CFA")])
    d.save(tmp_path / "planning.docx")
    texte = "Planning du salon, semaine 3, affiché en réserve\n\n| | Mardi | Mercredi |\n| --- | --- | --- |\n| Léa | | |\n| Tom | | |"
    bilan = retoucher_word(tmp_path / "planning.docx", texte, tmp_path / "s.docx", permis=permis(demande))
    lus = [[c.text for c in r.cells] for r in Document(str(tmp_path / "s.docx")).tables[0].rows]
    assert (lus == [["", "Mardi", "Mercredi"], ["Léa", "", ""], ["Tom", "", ""]]) is vide
    assert len(bilan.retires) == 4 * vide and len(bilan.gardes) == 4 * (not vide)


def test_un_total_recrit_en_lignes_ne_repete_pas_son_intitule(tmp_path):
    """« TVA 10 % : 437,00 € » : la case du montant recevait l'intitulé avec."""
    d = Document()
    d.add_paragraph("Devis établi pour la pose d’un store banne, dépose et évacuation comprises.")
    _tableau(d, [("Total HT", "5 400,00 €"), ("TVA 10 %", "540,00 €"), ("Total TTC", "5 940,00 €")])
    d.save(tmp_path / "devis.docx")
    texte = "Devis établi pour la pose d’un store banne, dépose et évacuation comprises.\n\nTotal HT : 4 370,00 €\n\nTVA 10 % : 437,00 €\n\nTotal TTC : 4 807,00 €"
    retoucher_word(tmp_path / "devis.docx", texte, tmp_path / "s.docx", permis=permis("Mets les totaux à jour"))
    lus = [[c.text for c in r.cells] for r in Document(str(tmp_path / "s.docx")).tables[0].rows]
    assert lus == [["Total HT", "4 370,00 €"], ["TVA 10 %", "437,00 €"], ["Total TTC", "4 807,00 €"]]


@pytest.mark.parametrize("entete", ["|  |  |\n| --- | --- |\n", ""])
def test_une_ligne_du_tableau_ecrite_en_titre_y_retourne(tmp_path, entete):
    """« # Devis n° D-2027-001 », puis un tableau qui commence à la date : le devis portait deux dates, et l'ancien numéro."""
    d = Document()
    d.add_paragraph("Menuiserie Fictive, 04300 Forcalquier")
    _tableau(d, [("Devis n°", "D-2026-118"), ("Date", "18/12/2026"), ("Valable jusqu’au", "18/01/2027"), ("Client", "Mme Delmas")])
    d.add_paragraph("Objet : remplacement de cinq volets et d’une porte d’entrée, pose comprise")
    d.save(tmp_path / "devis.docx")
    lignes = "| Date | 04/01/2027 |\n" + ("" if entete else "| --- | --- |\n") + "| Valable jusqu’au | 04/02/2027 |\n| Client | M. Yves Roche |"
    texte = f"Menuiserie Fictive, 04300 Forcalquier\n\n# Devis n° D-2027-001\n\n{entete}{lignes}\n\nObjet : remplacement de cinq volets et d’une porte d’entrée, pose comprise"
    bilan = retoucher_word(tmp_path / "devis.docx", texte, tmp_path / "s.docx", permis=permis("Le même pour M. Yves Roche, daté du 4 janvier 2027, numéro D-2027-001"))
    s = Document(str(tmp_path / "s.docx"))
    assert [[c.text for c in r.cells] for r in s.tables[0].rows] == [["Devis n°", "D-2027-001"], ["Date", "04/01/2027"], ["Valable jusqu’au", "04/02/2027"], ["Client", "M. Yves Roche"]]
    assert len(s.paragraphs) == 2 and not bilan.ajoutes and not bilan.gardes and len(bilan.modifies) == 4


def test_la_premiere_ligne_oubliee_d_un_tableau_reste_a_sa_place(tmp_path):
    d = Document()
    d.add_paragraph("Fiche du chantier des Amandiers, à garder dans le dossier")
    _tableau(d, [("Référence", "A-14"), ("Date", "18/12/2026"), ("Lieu", "Volx"), ("Chef", "Luc")])
    d.save(tmp_path / "fiche.docx")
    texte = "Fiche du chantier des Amandiers, à garder dans le dossier\n\n| | |\n| --- | --- |\n| Date | 04/01/2027 |\n| Lieu | Volx |\n| Chef | Luc |"
    bilan = retoucher_word(tmp_path / "fiche.docx", texte, tmp_path / "s.docx", permis=permis("Mets la date au 4 janvier 2027"))
    lus = [[c.text for c in r.cells] for r in Document(str(tmp_path / "s.docx")).tables[0].rows]
    assert lus == [["Référence", "A-14"], ["Date", "04/01/2027"], ["Lieu", "Volx"], ["Chef", "Luc"]] and len(bilan.modifies) == 1 and bilan.gardes == ["Référence | A-14"]


def test_aucune_reserve_remplace_la_liste_des_reserves(tmp_path):
    """« Sans réserve » : « Aucune. » s'ajoutait au-dessus des trois anciennes."""
    d = Document()
    d.add_paragraph("Réception du chantier des Oliviers")
    d.add_paragraph("Les travaux ont été visités pièce par pièce, en présence du maître d’ouvrage et de l’entreprise, qui signent tous deux ce document.")
    d.add_heading("Réserves", 1)
    for x in ("Porte 3 à régler", "Joint du vitrage à reprendre", "Clé de la cave manquante"):
        d.add_paragraph(x, style="List Bullet")
    d.add_paragraph("Le présent document vaut réception au sens du code civil.")
    d.add_paragraph("Fait en deux exemplaires, le jour de la visite.")
    d.save(tmp_path / "reception.docx")
    visite = "Les travaux ont été visités pièce par pièce, en présence du maître d’ouvrage et de l’entreprise, qui signent tous deux ce document."
    texte = f"Réception du chantier École de Volx\n\n{visite}\n\n# Réserves\n\nAucune.\n\nFait en deux exemplaires, le jour de la visite."
    bilan = retoucher_word(tmp_path / "reception.docx", texte, tmp_path / "s.docx", permis=permis("Remplis cette fiche pour l'école de Volx, sans réserve"))
    lus = [p.text for p in Document(str(tmp_path / "s.docx")).paragraphs]
    assert lus == ["Réception du chantier École de Volx", visite, "Réserves", "Aucune.", "Le présent document vaut réception au sens du code civil.", "Fait en deux exemplaires, le jour de la visite."]
    assert len(bilan.retires) == 3 and bilan.gardes == ["Le présent document vaut réception au sens du code civil."]


def test_une_version_pour_un_seul_cours_retire_les_autres(tmp_path):
    d = Document()
    d.add_paragraph("Bulletin d’inscription, à rendre avant la fin du mois")
    _tableau(d, [("Cours", "Jour", "Prix"), ("Éveil", "Mercredi", "120 €"), ("Adultes", "Mardi", "210 €"), ("Taïso", "Lundi", "130 €")])
    d.save(tmp_path / "bulletin.docx")
    texte = "Bulletin d’inscription, à rendre avant la fin du mois\n\n| Cours | Jour | Prix |\n| --- | --- | --- |\n| Taïso | Lundi | 130 € |"
    for demande, lignes in (("Fais-en une version pour le cours de taïso uniquement", 2), ("Change le prix pour les adultes uniquement", 4)):
        retoucher_word(tmp_path / "bulletin.docx", texte, tmp_path / "s.docx", permis=permis(demande))
        assert len(Document(str(tmp_path / "s.docx")).tables[0].rows) == lignes


def test_une_famille_fusionnee_que_le_modele_repete_se_reconnait(tmp_path):
    """« Fenêtres », écrit une fois sur trois lignes fusionnées : répété à chaque ligne, il faisait refaire tout le tarif."""
    d = Document()
    d.add_paragraph("Tarifs 2027 des menuiseries, prix hors taxes et hors dépose")
    t = _tableau(d, [("Famille", "Modèle", "Prix"), ("Fenêtres", "Un vantail", "310 €"), ("", "Deux vantaux", "480 €"), ("Portes", "Intérieure", "240 €"), ("", "Entrée", "1 850 €")])
    t.cell(1, 0).merge(t.cell(2, 0))
    t.cell(3, 0).merge(t.cell(4, 0))
    d.save(tmp_path / "tarifs.docx")
    texte = ("Tarifs 2027 des menuiseries, prix hors taxes et hors dépose\n\n| Famille | Modèle | Prix |\n| --- | --- | --- |\n| Fenêtres | Un vantail | 310 € |\n| Fenêtres | Deux vantaux | 480 € |\n"
             "| Portes | Intérieure | 240 € |\n| Portes | Entrée | 1 900 € |\n| Dépannage | Week-end | 95 € |")
    bilan = retoucher_word(tmp_path / "tarifs.docx", texte, tmp_path / "s.docx", permis=permis("La porte d'entrée passe à 1 900 €, et ajoute le dépannage du week-end à 95 €"))
    lignes = [x for x in extract_text(tmp_path / "s.docx").split("\n") if "\t" in x]
    assert lignes[-2:] == ["\tEntrée\t1 900 €", "Dépannage\tWeek-end\t95 €"] and bilan.modifies == [("1 850 €", "1 900 €")] and len(bilan.ajoutes) == 1


@pytest.mark.parametrize(("demande", "restent"), [("Fais la même lettre pour le client SCI Les Pins", []), ("Écris à la SCI Les Pins", ["Mairie inventée", "2 place du Marché"])])
def test_la_meme_lettre_pour_un_autre_client_ne_garde_pas_l_adresse_du_premier(tmp_path, demande, restent):
    d = Document()
    for x in ("Menuiserie Fictive", "ZA des Pins", "Mairie inventée", "Service des bâtiments", "2 place du Marché", "Volx, le 21 décembre 2026", "Madame, Monsieur,",
              "Sauf erreur de notre part, la facture citée en objet reste impayée à ce jour, et nous vous remercions de la régler sous huit jours.", "Luc Fictif", "Gérant"):
        d.add_paragraph(x)
    d.save(tmp_path / "lettre.docx")
    texte = ("Menuiserie Fictive\n\nZA des Pins\n\nSCI Les Pins\n\nVolx, le 22 décembre 2026\n\nMadame, Monsieur,\n\n"
             "Sauf erreur de notre part, la facture citée en objet reste impayée à ce jour, et nous vous remercions de la régler sous huit jours.\n\nLuc Fictif\n\nGérant")
    bilan = retoucher_word(tmp_path / "lettre.docx", texte, tmp_path / "s.docx", permis=permis(demande))
    lus = [p.text for p in Document(str(tmp_path / "s.docx")).paragraphs]
    assert [x for x in lus if x in ("Mairie inventée", "Service des bâtiments", "2 place du Marché")] == restent
    assert "SCI Les Pins" in lus and "Volx, le 22 décembre 2026" in lus and lus[-1] == "Gérant" and len(bilan.gardes) == len(restent)
