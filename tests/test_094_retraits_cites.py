"""« Enlève la dernière diapo », « enlève la dépose » : le modèle cite ce qui part dans `a_retirer`, et la copie sortait sans aucun changement.

La citation se comparait au passage entier, et une diapositive ou une colonne ne partait que si aucun champ n'était rempli. Données inventées."""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.commun import permis
from app.services.retouche.geste import retoucher
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from openpyxl import Workbook, load_workbook
from pptx import Presentation


def _cite(*passages: str):
    return permis("", comprise={"reprise": "corriger", "a_retirer": list(passages)})


def test_un_passage_cite_autrement_reste_reconnu():
    ligne = "Pose du tapis | 1 | forfait | 145"
    assert _cite("Pose du tapis").retire(ligne), "l'intitulé seul nomme la ligne"
    assert _cite("Pose du tapis 1 forfait 145,00 € 10 % 159,50 €").retire(ligne), "le même nombre s'écrit de deux façons"
    assert _cite("Lundi 4 2", "Mardi 1 3", "Équipe matin soir").retire("Équipe | matin | soir\nLundi | 4 | 2\nMardi | 1 | 3"), "cité ligne à ligne"
    assert not _cite("Pose du tapis").retire("Pose de la moquette | 1 | forfait | 210")
    assert not _cite("Lundi 4 2").retire("Équipe | matin | soir\nLundi | 4 | 2\nMardi | 1 | 3\nJeudi | 2 | 2"), "une ligne citée n'emporte pas le tableau"
    assert not _cite("210").retire("Pose de la moquette | 1 | forfait | 210")


def _presentation(chemin: Path) -> Path:
    p = Presentation()
    for titre, corps in (("Atelier Fictif", "Reliure à Colmar"), ("Nos délais", "Trois semaines\nDeux en été"), ("Une question ?", "03 89 00 00 01")):
        d = p.slides.add_slide(p.slide_layouts[1])
        d.shapes.title.text, d.placeholders[1].text = titre, corps
    p.save(str(chemin))
    return chemin


@pytest.mark.parametrize("cite", [["Une question ? 03 89 00 00 01"], ["## Une question ?"], ["Une question ?", "03 89 00 00 01"]])
def test_une_diapositive_citee_s_en_va(tmp_path, cite):
    source = _presentation(tmp_path / "s.pptx")
    neuf = extract_text(source).split("--- Diapositive 3 ---")[0]
    bilan = retoucher("pptx", source, neuf, tmp_path / "c.pptx", message="La dernière ne sert plus.", comprise={"reprise": "corriger", "a_retirer": cite})
    assert [d.shapes.title.text for d in Presentation(str(tmp_path / "c.pptx")).slides] == ["Atelier Fictif", "Nos délais"]
    assert len(bilan.retires) == 1 and not bilan.gardes


def test_une_diapositive_oubliee_sans_etre_citee_reste(tmp_path):
    source = _presentation(tmp_path / "s.pptx")
    neuf = extract_text(source).split("--- Diapositive 3 ---")[0].replace("Trois semaines", "Quatre semaines")
    bilan = retoucher("pptx", source, neuf, tmp_path / "c.pptx", message="Quatre semaines.", comprise={"reprise": "corriger"})
    assert len(Presentation(str(tmp_path / "c.pptx")).slides) == 3 and bilan.gardes


def _classeur(chemin: Path) -> Path:
    w = Workbook()
    f = w.active
    for rang in (["Poste", "Qté", "PU", "TVA", "Total"], ["Dépose du parquet", 1, 145, 0.1, "=B2*C2"], ["Parquet chêne", 20, 48, 0.1, "=B3*C3"],
                 ["Plinthes", 18, 6.5, 0.1, "=B4*C4"], ["Total", None, None, None, "=SUM(E2:E4)"]):
        f.append(rang)
    for r in range(2, 6):
        f.cell(r, 3).number_format, f.cell(r, 4).number_format, f.cell(r, 5).number_format = '#,##0.00\\ "€"', "0%", '#,##0.00\\ "€"'
    w.save(chemin)
    return chemin


@pytest.mark.parametrize("cite", ["Dépose du parquet", "Dépose du parquet | 1 | 145,00 € | 10 % | 145,00 €"])
def test_une_ligne_de_classeur_citee_s_en_va_et_le_total_suit(tmp_path, cite):
    source = _classeur(tmp_path / "s.xlsx")
    neuf = "\n".join(x for x in extract_text(source).split("\n") if not x.startswith("Dépose"))
    retoucher("xlsx", source, neuf, tmp_path / "c.xlsx", message="Il la fait lui-même.", comprise={"reprise": "corriger", "a_retirer": [cite]})
    f = load_workbook(tmp_path / "c.xlsx").active
    assert [f.cell(r, 1).value for r in range(1, 5)] == ["Poste", "Parquet chêne", "Plinthes", "Total"] and f["E4"].value == "=SUM(E2:E3)"


def test_une_colonne_citee_s_en_va(tmp_path):
    source = _classeur(tmp_path / "s.xlsx")
    neuf = "\n".join(" | ".join(y for c, y in enumerate(x.split(" | ")) if c != 3) if " | " in x else x for x in extract_text(source).split("\n"))
    retoucher("xlsx", source, neuf, tmp_path / "c.xlsx", message="Sans la TVA.", comprise={"reprise": "corriger", "a_retirer": ["TVA"]})
    f = load_workbook(tmp_path / "c.xlsx").active
    assert [c.value for c in f[1]][:4] == ["Poste", "Qté", "PU", "Total"] and f["D2"].value == "=B2*C2"


def test_la_page_couchee_part_avec_son_calendrier(tmp_path):
    d = Document()
    d.sections[0].header.paragraphs[0].text = "Jardins Fictifs"
    d.add_heading("Entretien annuel", 1)
    d.add_paragraph("Le forfait est de 900 € par an.")
    d.add_section(WD_SECTION.NEW_PAGE).orientation = WD_ORIENT.LANDSCAPE
    d.add_heading("Calendrier", 2)
    t = d.add_table(3, 3)
    for r, rang in enumerate((("Travaux", "Mai", "Juin"), ("Tonte", "2", "2"), ("Taille des haies", "", "1"))):
        for c, x in enumerate(rang):
            t.cell(r, c).text = x
    d.add_section(WD_SECTION.NEW_PAGE).orientation = WD_ORIENT.PORTRAIT
    d.add_heading("Conditions", 2)
    d.add_paragraph("Sauf avis donné deux mois avant.")
    d.save(tmp_path / "s.docx")
    neuf = "# Entretien annuel\n\nLe forfait est de 900 € par an.\n\n## Conditions\n\nSauf avis donné deux mois avant."
    retoucher("docx", tmp_path / "s.docx", neuf, tmp_path / "c.docx", message="Le calendrier est à part maintenant.",
              comprise={"reprise": "corriger", "a_retirer": ["Calendrier", "Travaux Mai Juin", "Tonte 2 2", "Taille des haies 1"]})
    copie = Document(tmp_path / "c.docx")
    assert not copie.tables and [s.orientation for s in copie.sections] == [WD_ORIENT.PORTRAIT] * 2
    assert copie.sections[0].header.paragraphs[0].text == "Jardins Fictifs" and copie.paragraphs[-1].text == "Sauf avis donné deux mois avant."


def test_une_page_vide_voulue_reste(tmp_path):
    d = Document()
    d.add_paragraph("Première page du livret.")
    d.add_page_break()
    d.add_page_break()
    d.add_paragraph("Troisième page du livret.")
    d.add_paragraph("Mention à retirer du livret.")
    d.save(tmp_path / "s.docx")
    retoucher("docx", tmp_path / "s.docx", "Première page du livret.\n\nTroisième page du livret.", tmp_path / "c.docx", message="Retire la mention.",
              comprise={"reprise": "corriger", "a_retirer": ["Mention à retirer du livret."]})
    assert Document(tmp_path / "c.docx").element.xml.count('w:type="page"') == 2


@pytest.mark.parametrize("message", ["Enlève la dernière diapo.", "La dernière, on s'en passe."])
async def test_un_retrait_oublie_dans_le_champ_se_redemande_au_modele(tmp_path, db_session, monkeypatch, message):
    """Le modèle ôte la diapositive de son texte et laisse `a_retirer` vide : il lisait « ce contenu est identique », et la personne recevait une copie."""
    from app.services.retouche import CLE_A_REVOIR, CLE_RETOUCHE, poser_la_retouche
    from app.services.skills.demande_de_document import poser_la_demande

    from tests.test_093_sur_une_page_dit_autrement import _joint

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    source = _presentation(tmp_path / "s.pptx")
    await _joint(db_session, source, message)
    neuf = extract_text(source).split("--- Diapositive 3 ---")[0]
    arguments = {"format": "pptx", "content": neuf, "reprise": "corriger"}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    assert "Une question ?" in arguments[CLE_A_REVOIR] and "a_retirer" in arguments[CLE_A_REVOIR]
    arguments = {"format": "pptx", "content": neuf, "reprise": "corriger", "a_retirer": ["Une question ?"]}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    assert CLE_A_REVOIR not in arguments and arguments["_retouche_ecran"]["retires"] and CLE_RETOUCHE in arguments
