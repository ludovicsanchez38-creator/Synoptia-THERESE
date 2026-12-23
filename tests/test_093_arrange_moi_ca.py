"""0.93 (Plateau, passe 10) : « il est moche, arrange-moi ça », « modernise », « c'est illisible, fais-moi quelque chose de propre ».

La copie revenait identique, ou un total s'y imprimait deux fois. Données inventées."""
import json
from datetime import datetime
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.file_parser import extract_text
from app.services.retouche import CLE_A_REVOIR, CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.geste import retoucher
from app.services.retouche.presentation_neuve import cartes_en_colonnes, ce_qui_manque, se_rhabille
from app.services.skills.demande_de_document import poser_la_demande
from docx import Document
from docx.shared import RGBColor
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

ORANGE = "C4560F"


@pytest.fixture(autouse=True)
def _chemins(monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))


async def _joint(session, chemin: Path, message: str) -> None:
    session.add(Conversation(id="fil", title="Ordre"))
    session.add(Message(conversation_id="fil", role="user", content=message, created_at=datetime(2027, 1, 4, 9), extra_data=json.dumps({"attachments": [{"path": str(chemin)}]})))
    await session.commit()


@pytest.fixture
def ordre(tmp_path) -> Path:
    d = Document()
    d.add_paragraph().add_run("Ordre de réparation").font.color.rgb = RGBColor.from_string(ORANGE)
    for ligne in ("Client : M. Paul Inventé", "Kit de freins, 142,00 €", "Batterie 70 Ah, 118,00 €", "Total TTC : 312,00 €", "Attention, pneus arrière à la limite"):
        d.add_paragraph(ligne)
    d.save(tmp_path / "ordre.docx")
    return tmp_path / "ordre.docx"


@pytest.mark.parametrize("message", ["il est moche, arrange-moi ça", "sa fé vieillot rafréchi le", "Rends-le plus présentable sans changer les prix"])
async def test_un_word_se_refait_dans_ses_couleurs(db_session, ordre, message):
    await _joint(db_session, ordre, message)
    arguments = {"format": "docx", "content": "# " + extract_text(ordre), "reprise": "refaire_la_presentation", "style": "sobre, accent bordeaux"}
    poser_la_demande(arguments, [message])
    note = await poser_la_retouche(arguments, db_session, "fil", message)
    assert CLE_RETOUCHE not in arguments and arguments["_style_demande"]["accents"] == [ORANGE], "sa couleur, pas celle que le modèle préfère"
    assert "« ordre.docx » est refait avec une nouvelle mise en page, dans ses couleurs. L'original est intact." in note and "corrige-toi" in note and "ne reprend pas" not in note and CLE_A_REVOIR not in arguments


async def test_une_couleur_nommee_passe_devant_la_sienne(db_session, ordre):
    await _joint(db_session, ordre, "plus joli, en vert")
    arguments = {"format": "docx", "content": extract_text(ordre), "reprise": "refaire_la_presentation", "couleur_generale": "vert"}
    poser_la_demande(arguments, ["plus joli, en vert"])
    await poser_la_retouche(arguments, db_session, "fil", "plus joli, en vert")
    assert ORANGE not in json.dumps(arguments.get("_style_demande"))


async def test_un_fichier_en_noir_et_blanc_prend_la_couleur_proposee_sans_dire_qu_elle_est_a_lui(db_session, tmp_path):
    d = Document()
    for ligne in ("Convention de prêt d'une machine", "Article premier, objet du prêt", "Un an à compter du 4 janvier 2027"):
        d.add_paragraph(ligne)
    d.save(tmp_path / "gris.docx")
    await _joint(db_session, tmp_path / "gris.docx", "rafraîchis-le")
    arguments = {"format": "docx", "content": extract_text(tmp_path / "gris.docx"), "reprise": "refaire_la_presentation", "style": "accent terracotta"}
    poser_la_demande(arguments, ["rafraîchis-le"])
    note = await poser_la_retouche(arguments, db_session, "fil", "rafraîchis-le")
    assert arguments["_style_demande"]["accents"] and "dans ses couleurs" not in note and "corrige-toi" not in note


async def test_ce_qui_s_est_perdu_en_route_revient_au_modele(db_session, ordre):
    await _joint(db_session, ordre, "arrange-moi ça")
    arguments = {"format": "docx", "content": "# Ordre de réparation\n\nClient : M. Paul Inventé\n\nKit de freins, 142,00 €\n\nTotal TTC : 312,00 €", "reprise": "refaire_la_presentation"}
    poser_la_demande(arguments, ["arrange-moi ça"])
    note = await poser_la_retouche(arguments, db_session, "fil", "arrange-moi ça")
    assert "Batterie 70 Ah, 118,00 €" in arguments[CLE_A_REVOIR] and "ne reprend pas « Batterie" in note
    assert ce_qui_manque(ordre, extract_text(ordre)) == (0.0, [])


def _releve(chemin: Path, *, colore: bool = True) -> Path:
    w = Workbook()
    f = w.active
    f.append(["Client", "Montant TTC", "Payé"])
    for k in range(70):
        f.append([f"Mme Inventée {k}", 68.4 + k, "non" if k % 4 else "oui"])
    f.append(["Total", "=SUM(B2:B71)"])
    w.create_sheet("Notes").append(["À garder", "Oui"])
    if colore:
        for case in f[1]:
            case.fill, case.font = PatternFill("solid", fgColor="7B1E3A"), Font(color="FFFFFF")
    w.save(chemin)
    return chemin


async def test_un_excel_se_rhabille_sur_place(db_session, tmp_path):
    """Soixante-dix lignes ne se recopient pas pour changer un en-tête : les valeurs, les formules et les feuilles restent."""
    chemin = _releve(tmp_path / "releve.xlsx")
    await _joint(db_session, chemin, "c'est illisible, fais-moi quelque chose de propre")
    arguments = {"format": "xlsx", "content": extract_text(chemin), "reprise": "refaire_la_presentation"}
    poser_la_demande(arguments, ["c'est illisible, fais-moi quelque chose de propre"])
    await poser_la_retouche(arguments, db_session, "fil", "c'est illisible, fais-moi quelque chose de propre")
    assert arguments["_retouche_ecran"]["bilan"] == "une nouvelle mise en forme"
    pose = arguments[CLE_RETOUCHE]
    retoucher("xlsx", chemin, pose["contenu"], tmp_path / "s.xlsx", message=pose["message"], comprise=pose["_demande_comprise"])
    avant, apres = load_workbook(chemin), load_workbook(tmp_path / "s.xlsx")
    assert [[[c.value for c in r] for r in f] for f in apres] == [[[c.value for c in r] for r in f] for f in avant]
    f = apres.worksheets[0]
    assert f["A1"].fill.fgColor.rgb.endswith("7B1E3A") and f["B2"].number_format == '#,##0.00" €"' and f.freeze_panes == "A2" and f["A72"].font.b
    assert f["B2"].fill.fill_type is None, "aucune case jaune à remplir, que personne n'a demandée"


def test_un_excel_a_graphique_passe_par_le_gabarit(tmp_path):
    from openpyxl.chart import BarChart, Reference

    w = Workbook()
    w.active.append(["Mois", "Ventes"])
    w.active.append(["Janvier", 12])
    graphique = BarChart()
    graphique.add_data(Reference(w.active, min_col=2, min_row=1, max_row=2), titles_from_data=True)
    w.active.add_chart(graphique, "D2")
    w.save(tmp_path / "g.xlsx")
    assert not se_rhabille(tmp_path / "g.xlsx") and se_rhabille(_releve(tmp_path / "r.xlsx"))


def test_trois_cartes_ne_deviennent_pas_une_liste_a_puces(tmp_path):
    """« 1, Découverte, Trois vins, 8 €, 2… » sortait en puces sur deux diapositives, numéros compris."""
    from tests.test_093_cartes_a_plusieurs_cadres import _presentation

    chemin = _presentation(tmp_path)
    contenu = "## Nos trois forfaits\nPneus hiver\nMontés et équilibrés\n440 €\nBatterie\nContrôle et remplacement\n178 €\nContrôle hiver\nFreins, balais, liquides\n59 €\n---\n## Contact\nLe matin"
    rendu = cartes_en_colonnes(chemin, contenu)
    assert rendu.count("**") == 6 and "**Batterie**\n- Contrôle et remplacement\n- 178 €" in rendu and rendu.endswith("## Contact\nLe matin")
    from app.services.skills.pptx_composition import composer

    points = [x.removeprefix("- ") for x in rendu.split("\n---")[0].split("\n")[1:] if x]
    assert composer("Nos trois forfaits", points).genre == "colonnes"


def test_une_liste_deroulante_qui_ne_suit_pas_se_dit(tmp_path):
    from zipfile import ZipFile

    source, etendu = _releve(tmp_path / "r.xlsx"), tmp_path / "e.xlsx"
    with ZipFile(source) as lu, ZipFile(etendu, "w") as ecrit:
        for nom in lu.namelist():
            octets = lu.read(nom)
            if nom == "xl/worksheets/sheet1.xml":
                octets = octets.replace(b"</worksheet>", b'<extLst><ext uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}" xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main">'
                                        b'<x14:dataValidations count="1"><x14:dataValidation type="list"/></x14:dataValidations></ext></extLst></worksheet>')
            ecrit.writestr(nom, octets)
    for chemin, dit in ((source, False), (etendu, True)):
        bilan = retoucher("xlsx", chemin, extract_text(chemin), tmp_path / "s.xlsx", message="plus propre", comprise={"reprise": "refaire_la_presentation"})
        assert bilan.habit and any("listes déroulantes" in a for a in bilan.avis) is dit
