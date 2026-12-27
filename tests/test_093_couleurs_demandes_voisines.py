"""0.93 (Plateau, passe 6) : « mets tout en vert » marchait, sa voisine « mets moi tout ça en vert stp » refaisait le document.

Et trois lectures fausses du fichier lui-même : les « cases jaunes » et la colonne « État » d'un classeur aux tons bruns
passaient en vert, une présentation prenait pour couleur principale le bleu que PowerPoint cache sous chaque forme,
et un fichier déjà vert rendait une copie identique en l'annonçant changée.
"""
import json
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import CLE_REFUS, CLE_RETOUCHE, NonRetouchable, poser_la_retouche
from app.services.retouche.couleurs import recolorer
from app.services.retouche.geste import retoucher
from app.services.retouche.recoloriage import demande_de_couleur, ecrire, reserves
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor
from openpyxl.styles import PatternFill
from openpyxl.styles.colors import Color
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor as CouleurPptx
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

VERT, BLEU, MARINE, DORE = "2E7D4F", "1F5FBF", "14284B", "C9A24A"
BRUN, PALE, OR = "7B3F00", "F3E3D3", "E0A458"


# --- La demande -----------------------------------------------------------------------------------


@pytest.mark.parametrize("message", [
    "Mets moi tout ça en vert stp", "Tu peux me le mettre en vert ?", "je le voudrais en vert", "Tout pareil mais en vert", "Mets les deux fichiers en vert",
    "C'est trop marron, passe en vert", "En vert ce serait mieux", "Je voudrais que ma carte soit verte", "fais une version en vert", "Fais-en une version verte pour l'hôtel",
    "Peux tu passer ce doc en vert svp ?", "Passe la carte des cafés en vert", "Mets tout en vert\n\n[Fichiers joints: carte-des-cafes.docx]", "Tarifs 2027 en vert",
])
def test_les_facons_de_demander_tout_le_fichier(message):
    lue = demande_de_couleur(message, None, ["carte-des-cafes.docx", "tarifs-2027.xlsx"])
    assert lue is not None and lue.cibles == (VERT,) and lue.dites == "vert" and lue.seule and not lue.anciennes


@pytest.mark.parametrize("message", [
    "Le café vert passe à 8 €", "Ajoute un café vert à 12 €", "Mets les prix en vert", "Mets le Sidamo en vert", "mets les en vert", "Ajoute une colonne verte",
    "Remplace le thé vert par du thé noir", "Mets la page 2 en vert", "Ajoute une date\n\n[Fichiers joints: carte-verte.docx]",
])
def test_ce_qui_vise_un_passage_garde_son_chemin(message):
    assert demande_de_couleur(message, None, ["carte-des-cafes.docx"]) is None


def test_la_couleur_dont_on_ne_veut_plus_est_celle_qui_part():
    assert demande_de_couleur("Le bleu est triste, mets du vert").anciennes == (BLEU,)
    assert demande_de_couleur("Mets du vert à la place du bleu").anciennes == (BLEU,)


def test_enlever_les_couleurs():
    assert demande_de_couleur("Enlève les couleurs").dites == "noir et blanc"


# --- Le fichier -----------------------------------------------------------------------------------


def _carte(tmp_path: Path, *, brun: str = BRUN, pale: str = PALE, lien: bool = True) -> Path:
    d = Document()
    titre = d.add_paragraph().add_run("Carte des cafés")
    titre.bold, titre.font.color.rgb = True, RGBColor.from_string(brun)
    for nom, lignes in (("Origines", (("Sidamo", "24,90 €"), ("Huila", "23,50 €"))), ("Mélanges", (("Cimes", "22,40 €"), ("Décaféiné", "26,80 €")))):
        d.add_paragraph(nom)
        t = d.add_table(3, 2)
        for rang, textes in enumerate((("Café", "Prix"), *lignes)):
            for case, texte in zip(t.rows[rang].cells, textes, strict=True):
                case.text = texte
                fond = OxmlElement("w:shd")
                for cle, valeur in (("val", "clear"), ("color", "auto"), ("fill", brun if rang == 0 else pale)):
                    fond.set(qn(f"w:{cle}"), valeur)
                case._tc.get_or_add_tcPr().append(fond)
    if lien:
        d.add_paragraph().add_run("commande@exemple.test").font.color.rgb = RGBColor.from_string(BLEU)
    d.save(str(tmp_path / "carte.docx"))
    return tmp_path / "carte.docx"


def _tarifs(tmp_path: Path, *, theme: bool = False) -> Path:
    fond = (lambda rang, nuance, _: PatternFill("solid", fgColor=Color(theme=rang, tint=nuance))) if theme else (lambda _r, _n, c: PatternFill("solid", fgColor=c))
    w = openpyxl.Workbook()
    f = w.active
    f.append(["Les cases jaunes se modifient."])
    f.append(["Café", "Coût", "État"])
    for k, x in enumerate((["Sidamo", 7.9, "OK"], ["Huila", 7.2, "À commander"], ["Rwanda", 9.4, "Rupture"]), 3):
        f.append(x)
        f.cell(k, 1).fill, f.cell(k, 2).fill = PatternFill("solid", fgColor=PALE), PatternFill("solid", fgColor="FFF2CC")
    for case in f[2]:
        case.fill = PatternFill("solid", fgColor=BRUN)
    # Le vert, le rouge et l'orange du thème d'openpyxl ; à la main, ceux du ruban d'Excel.
    f["C3"].fill, f["C4"].fill, f["C5"].fill = fond(6, 0.6, "C6E0B4"), fond(9, 0.6, "FFE699"), fond(5, 0.6, "F8CBAD")
    w.save(tmp_path / "tarifs.xlsx")
    return tmp_path / "tarifs.xlsx"


def _presentation(tmp_path: Path) -> Path:
    p = Presentation()
    d = p.slides.add_slide(p.slide_layouts[6])
    for rang, couleur in enumerate((BRUN, PALE, OR, PALE)):
        bloc = d.shapes.add_shape(1, Inches(rang), Inches(1), Inches(1), Inches(1))  # Porte un style bleu sous son fond.
        bloc.fill.solid()
        bloc.fill.fore_color.rgb = CouleurPptx.from_string(couleur)
        r = bloc.text_frame.paragraphs[0].add_run()
        r.text, r.font.color.rgb = "Café", CouleurPptx.from_string(BRUN)
    donnees = CategoryChartData()
    donnees.categories = ["2025", "2026"]
    donnees.add_series("Tasses", (135, 162))
    serie = d.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(5), Inches(3), Inches(4), Inches(3), donnees).chart.plots[0].series[0]
    serie.format.fill.solid()
    serie.format.fill.fore_color.rgb = CouleurPptx.from_string(BRUN)
    d.shapes.add_connector(1, Inches(1), Inches(4), Inches(3), Inches(4))  # Un trait nu, au bleu du thème.
    p.save(str(tmp_path / "offre.pptx"))
    return tmp_path / "offre.pptx"


@pytest.mark.parametrize("theme", [False, True])
def test_les_cases_nommees_et_les_etats_restent_dans_un_classeur_brun(tmp_path, theme):
    source = _tarifs(tmp_path, theme=theme)
    rendu, _ = ecrire("xlsx", source, tmp_path / "vert.xlsx", demande_de_couleur("Mets tout en vert"), retoucher)
    avant, apres = openpyxl.load_workbook(source).active, openpyxl.load_workbook(tmp_path / "vert.xlsx").active
    assert apres["B3"].fill.fgColor.rgb[-6:] == "FFF2CC", "« les cases jaunes » le sont toujours"
    for case in ("C3", "C4", "C5"):
        # Pris au thème, le fond s'en détache pour garder sa couleur quand le thème change.
        assert apres[case].fill.fgColor.type == "rgb" and (theme or apres[case].fill.fgColor.rgb == avant[case].fill.fgColor.rgb)
    assert len({apres[c].fill.fgColor.rgb for c in ("C3", "C4", "C5")}) == 3
    assert apres["A2"].fill.fgColor.rgb[-6:] != BRUN and rendu.etats_gardes
    assert "Le jaune reste, parce que le texte du fichier en parle." in reserves(rendu, "xlsx")


def test_le_bleu_cache_sous_une_forme_ne_decide_pas(tmp_path):
    rendu = recolorer("pptx", _presentation(tmp_path), tmp_path / "sortie.pptx", [MARINE, DORE])
    assert rendu.couples[0][0] == BRUN and dict(rendu.couples)[BRUN] == MARINE
    r, v, b = (int(dict(rendu.couples)[OR][k:k + 2], 16) for k in (0, 2, 4))
    assert r > b and v > b, "le filet clair prend le doré, la seconde couleur demandée"


def test_un_fichier_deja_vert_le_dit(tmp_path):
    source = _carte(tmp_path, brun=VERT, pale="DDEFE3", lien=False)
    with pytest.raises(NonRetouchable, match="déjà dans cette couleur"):
        ecrire("docx", source, tmp_path / "vert.docx", demande_de_couleur("Mets tout en vert"), retoucher)


def test_ce_que_la_personne_veut_garder(tmp_path):
    source = _carte(tmp_path)
    rendu, _ = ecrire("docx", source, tmp_path / "a.docx", demande_de_couleur("Mets tout en vert sauf le bleu et les titres"), retoucher)
    assert BLEU not in dict(rendu.couples) and BRUN in dict(rendu.couples)
    assert "les titres" in reserves(rendu, "docx")[0] and "gard" in reserves(rendu, "docx")[0]
    lu = Document(str(tmp_path / "a.docx"))
    assert str(lu.paragraphs[0].runs[0].font.color.rgb) == BRUN
    assert BRUN not in lu.tables[0]._tbl.xml


@pytest.mark.parametrize("message", ["Passe le document en vert et le titre en bleu", "passe la carte en vert et les titres en bleu", "Mets les titres en bleu et tout le reste en vert"])
def test_le_document_en_vert_et_le_titre_en_bleu(tmp_path, message):
    ecrire("docx", _carte(tmp_path), tmp_path / "a.docx", demande_de_couleur(message, None, ["carte.docx"]), retoucher)
    lu = Document(str(tmp_path / "a.docx"))
    assert str(lu.paragraphs[0].runs[0].font.color.rgb) == BLEU
    assert BRUN not in lu.tables[0]._tbl.xml


def test_les_tableaux_seulement(tmp_path):
    source = _carte(tmp_path)
    ecrire("docx", source, tmp_path / "a.docx", demande_de_couleur("Mets les tableaux en vert"), retoucher)
    lu = Document(str(tmp_path / "a.docx"))
    assert str(lu.paragraphs[0].runs[0].font.color.rgb) == BRUN and BRUN not in lu.tables[0]._tbl.xml and BRUN not in lu.tables[1]._tbl.xml


# --- Deux demandes dans la même phrase -----------------------------------------------------------


async def _fil(session, chemin: Path):
    session.add(Conversation(id="fil", title="Fichier"))
    session.add(Message(conversation_id="fil", role="user", content="…", created_at=datetime(2027, 1, 4, 9),
                        extra_data=json.dumps({"attachments": [{"path": str(chemin), "name": chemin.name}]})))
    await session.commit()


async def test_les_entetes_changent_avec_le_reste(db_session, tmp_path):
    """« Mets les en-têtes en vert et ajoute le Pérou » dans un Excel : les deux se font sur la même copie."""
    from app.services.file_parser import extract_text

    source = _tarifs(tmp_path)
    await _fil(db_session, source)
    contenu = extract_text(source).rstrip() + "\nPérou | 8,1 | OK"
    arguments = {"format": "xlsx", "content": contenu, "_style_demande": {"titres": VERT}}
    note = await poser_la_retouche(arguments, db_session, "fil", "Mets les en-têtes en vert et ajoute un café : Pérou, 8,1, OK")
    assert CLE_RETOUCHE in arguments and CLE_REFUS not in arguments
    assert any("Pérou" in x for x in arguments["_retouche_ecran"]["ajouts"])
    assert "1 en-tête en vert" in arguments["_retouche_ecran"]["bilan"] and "1 en-tête en vert" in note


# --- D'un message à l'autre -----------------------------------------------------------------------


async def _suite(session, *messages: tuple[str, str, dict]):
    for rang, (role, texte, extra) in enumerate(messages, 1):
        session.add(Message(conversation_id="fil", role=role, content=texte, created_at=datetime(2027, 1, 4, 9, rang), extra_data=json.dumps(extra) if extra else None))
    await session.commit()


async def test_apres_la_couleur_la_demande_suivante_garde_la_copie(db_session, tmp_path):
    """« Mets tout en vert », puis « passe le Sidamo à 26 € » : la copie verte se refaisait au gabarit de THÉRÈSE."""
    from app.services.file_parser import extract_text
    from app.services.skills import get_skills_registry

    source = _carte(tmp_path)
    await _fil(db_session, source)
    copie = Path(get_skills_registry().output_dir) / "carte_verte.docx"
    ecrire("docx", source, copie, demande_de_couleur("Mets tout en vert"), retoucher)
    await _suite(db_session, ("user", "Mets tout en vert", {}), ("assistant", "Voilà", {"skill_files": [{"file_name": copie.name, "retouche_de": source.name}]}),
                 ("user", "Passe le Sidamo à 26 €", {}))
    arguments = {"format": "docx", "content": extract_text(copie).replace("24,90 €", "26,00 €"), "_style_demande": {"accents": [VERT]}}
    await poser_la_retouche(arguments, db_session, "fil", "Passe le Sidamo à 26 €")
    assert "_aspect_inchange" not in arguments and arguments[CLE_RETOUCHE]["chemin"] == str(copie)
    assert arguments["_retouche_ecran"]["changements"] == [["24,90 €", "26,00 €"]]
    # Mais une nouvelle couleur se demande encore.
    encore = {"format": "docx", "content": extract_text(copie), "_style_demande": {"accents": [BLEU]}}
    await poser_la_retouche(encore, db_session, "fil", "Finalement en bleu")
    assert encore["_retouche_ecran"]["bilan"] == "ses couleurs passées en bleu"


@pytest.mark.parametrize(("reponse", "bilan"), [("Tout le document", "ses couleurs passées en vert"), ("Oui", "ses couleurs passées en vert"), ("Uniquement les titres", "1 titre en vert")])
async def test_la_reponse_a_quelle_partie_garde_la_couleur_demandee(db_session, tmp_path, reponse, bilan):
    from app.services.file_parser import extract_text

    source = _carte(tmp_path)
    await _fil(db_session, source)
    await _suite(db_session, ("user", "Tu peux me le mettre en vert ?", {}), ("assistant", "Quelle partie veux-tu en vert ?", {}), ("user", reponse, {}))
    arguments = {"format": "docx", "content": extract_text(source), "_style_demande": {"accents": [VERT]}}
    await poser_la_retouche(arguments, db_session, "fil", reponse)
    assert arguments["_retouche_ecran"]["bilan"] == bilan


@pytest.mark.parametrize("message", ["Ajoute une colonne Couleur : vert, bleu, rouge", "Ajoute une colonne « Couleur » : vert, bleu, rouge", "Crée une ligne couleur : vert"])
def test_une_colonne_nommee_couleur_ne_colore_rien(message):
    from app.services.style_document import style_dans

    assert demande_de_couleur(message) is None and not (style_dans(message) or {}).get("accents")
    assert style_dans("Couleurs : vert et bleu")["accents"]
