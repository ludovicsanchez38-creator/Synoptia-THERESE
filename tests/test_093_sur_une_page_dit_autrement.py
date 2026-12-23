"""0.93 (Plateau, passe 10) : « que ça rentre sur un seul A4 », « fo ke sa rentre sur 1 feuye », « sans qu'il se coupe en largeur ».

Le fichier joint revenait « sans aucun changement », ou le modèle abrégeait le texte, et l'Excel recevait un mode d'emploi. Données inventées."""
import json
from datetime import datetime
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.file_parser import extract_text
from app.services.retouche import CLE_REFUS, CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.geste import retoucher
from app.services.retouche.une_page import pages_du_fichier, tient_deja
from app.services.skills.demande_de_document import poser_la_demande
from app.services.skills.une_page import pages_estimees
from docx import Document
from docx.shared import Pt
from openpyxl import Workbook, load_workbook


def _word(chemin: Path, paragraphes: int) -> Path:
    d = Document()
    d.add_heading("Contrat d'entretien", 1)
    for k in range(paragraphes):
        d.add_paragraph(f"Article {k + 1}. Le prestataire passe deux fois par mois et laisse les lieux propres, sauf en cas de gel ou de neige.")
    d.save(chemin)
    return chemin


async def _joint(session, chemin: Path, message: str) -> None:
    session.add(Conversation(id="fil", title="Contrat"))
    session.add(Message(conversation_id="fil", role="user", content=message, created_at=datetime(2027, 1, 4, 9), extra_data=json.dumps({"attachments": [{"path": str(chemin)}]})))
    await session.commit()


@pytest.fixture(autouse=True)
def _chemins(monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))


@pytest.mark.parametrize("message", ["c tro lon fo ke sa rentre sur 1 feuye", "il déborde, je le voudrais recto seulement"])
async def test_un_word_joint_qui_deborde_se_resserre(db_session, tmp_path, message):
    chemin = _word(tmp_path / "contrat.docx", 21)
    assert 1.0 < pages_estimees(Document(str(chemin))) < 1.6
    await _joint(db_session, chemin, message)
    arguments = {"format": "docx", "content": extract_text(chemin), "une_page": True, "reprise": "corriger"}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    assert arguments["_retouche_ecran"]["bilan"] == "une mise en page resserrée pour tenir sur une page"
    pose = arguments[CLE_RETOUCHE]
    copie = tmp_path / "copie.docx"
    retoucher("docx", chemin, pose["contenu"], copie, message=message, comprise=pose["_demande_comprise"])
    assert pages_estimees(Document(str(copie))) <= 0.95 and extract_text(copie) == extract_text(chemin), "le texte ne change pas"
    assert Document(str(copie)).styles["Normal"].font.size is None or Document(str(copie)).styles["Normal"].font.size >= Pt(8)


@pytest.mark.parametrize(("paragraphes", "dit"), [(4, "tient déjà sur une page A4"), (90, "ne tient pas sur une page, même resserré")])
async def test_un_word_qui_tient_deja_ou_ne_tiendra_jamais_le_dit(db_session, tmp_path, paragraphes, dit):
    """« Sans aucun changement » n'apprenait rien, et sept pages serrées en quatre ne sont pas une page."""
    chemin = _word(tmp_path / "contrat.docx", paragraphes)
    await _joint(db_session, chemin, "un seul A4 recto")
    arguments = {"format": "docx", "content": extract_text(chemin), "une_page": True}
    poser_la_demande(arguments, ["un seul A4 recto"])
    assert await poser_la_retouche(arguments, db_session, "fil", "un seul A4 recto") == ""
    assert dit in arguments[CLE_REFUS] and CLE_RETOUCHE not in arguments


def test_ce_que_word_a_compte_passe_avant_le_calcul(tmp_path):
    from zipfile import ZipFile

    chemin = _word(tmp_path / "a.docx", 4)
    assert pages_du_fichier(chemin) == 1 and tient_deja("docx", chemin)
    with ZipFile(chemin) as lu, ZipFile(tmp_path / "b.docx", "w") as ecrit:
        for nom in lu.namelist():
            octets = lu.read(nom)
            ecrit.writestr(nom, octets.replace(b"<Pages>1</Pages>", b"<Pages>2</Pages>") if nom == "docProps/app.xml" else octets)
    assert pages_du_fichier(tmp_path / "b.docx") == 2 and not tient_deja("docx", tmp_path / "b.docx")


def test_un_excel_s_imprime_dans_sa_largeur(tmp_path):
    w = Workbook()
    f = w.active
    f.title = "Ventes de l'an"
    f.append(["Date", "Client", "Commune", "Article", "Quantité", "Prix HT", "Total HT"])
    for k in range(90):
        f.append([f"{k % 28 + 1:02d}/01/2027", f"Client {k}", "Riez", "Bol bleu", k, 12, f"=E{k + 2}*F{k + 2}"])
    for lettre in "ABCDEFG":
        f.column_dimensions[lettre].width = 22
    petite = w.create_sheet("Stock")
    petite.append(["Article", "Reste"])
    petite.append(["Bol bleu", 14])
    w.save(tmp_path / "ventes.xlsx")
    bilan = retoucher("xlsx", tmp_path / "ventes.xlsx", extract_text(tmp_path / "ventes.xlsx"), tmp_path / "s.xlsx", message="sans qu'il se coupe en largeur", comprise={"une_page": True})
    s = load_workbook(tmp_path / "s.xlsx")
    large, etroite = s.worksheets
    assert large.sheet_properties.pageSetUpPr.fitToPage and (large.page_setup.fitToWidth, large.page_setup.fitToHeight, large.page_setup.orientation) == (1, 0, "landscape")
    assert large.print_title_rows == "$1:$1" and (etroite.page_setup.fitToHeight, etroite.page_setup.orientation) == (1, "portrait")
    assert bilan.en_clair() == "une impression réglée sur toute sa largeur, avec les titres répétés à chaque page"
    assert [[c.value for c in r] for r in large] == [[c.value for c in r] for r in load_workbook(tmp_path / "ventes.xlsx").worksheets[0]]


def test_l_espace_entre_les_paragraphes_que_word_met_de_lui_meme_se_compte(tmp_path):
    """Un Word de la personne ne dit pas l'espace sous ses paragraphes : il vient du document. Le calcul rendait 0,8 page pour deux vraies."""
    serre = Document(str(_word(tmp_path / "a.docx", 24)))
    avec = pages_estimees(serre)
    for p in serre.paragraphs:
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
    assert avec > 1.25 * pages_estimees(serre)


def test_une_page_ne_se_redemande_pas_a_chaque_message():
    arguments = {"format": "docx", "content": "# Bon"}
    poser_la_demande(arguments, ["Mets la caution à 300 €", "Fais tenir ça sur une page"])
    assert arguments["_une_page"] is True and not (arguments.get("_demande_comprise") or {}).get("une_page")
