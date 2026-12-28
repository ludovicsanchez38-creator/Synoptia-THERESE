"""La taille et la couleur se lisent dans les champs que le modèle remplit. Ces mots, dans la phrase, faisaient refaire le document au gabarit :
« plus gros » dit autrement n'était pas reconnu, et une colonne « Couleur » passait pour une demande de couleur. Données inventées."""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
from app.services.skills.demande_de_document import poser_la_demande
from docx import Document
from docx.shared import Pt


@pytest.mark.parametrize("message", ["On n’arrive pas à lire.", "C’est pour la salle d’attente.", "Mamie n’y voit plus rien."])
async def test_plus_gros_se_lit_dans_le_champ_pas_dans_la_phrase(tmp_path, db_session, monkeypatch, message):
    """Le modèle a coché « texte plus grand » ; faute de mots connus dans la phrase, le fichier se refaisait au gabarit."""
    from tests.test_093_sur_une_page_dit_autrement import _joint

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    d = Document()
    d.add_heading("Tarifs du cabinet", 1)
    for x in ("Première consultation : 65 €", "Consultation de suivi : 55 €", "Sportif, avec bilan : 70 €"):
        d.add_paragraph(x).runs[0].font.size = Pt(11)
    d.save(tmp_path / "tarifs.docx")
    await _joint(db_session, tmp_path / "tarifs.docx", message)
    arguments = {"format": "docx", "content": extract_text(tmp_path / "tarifs.docx"), "reprise": "corriger", "texte_plus_grand": True}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    assert arguments[CLE_RETOUCHE]["couleurs"]["grand"] and "agrandi" in arguments["_retouche_ecran"]["bilan"]


async def test_une_colonne_nommee_couleur_n_est_pas_une_demande_de_couleur(tmp_path, db_session, monkeypatch):
    """« Blanc partout, sauf l'arche en vert », dans le tableau d'une fleuriste : le document entier se refaisait au gabarit."""
    from tests.test_093_sur_une_page_dit_autrement import _joint

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    d = Document()
    d.add_heading("Les fleurs du mariage", 1)
    t = d.add_table(3, 2)
    for r, rang in enumerate((("Pièce", "Prix"), ("Bouquet", "120 €"), ("Arche", "390 €"))):
        t.cell(r, 0).text, t.cell(r, 1).text = rang
    d.save(tmp_path / "fleurs.docx")
    message = "Ajoute une colonne avec la couleur : blanc partout, sauf l’arche en vert."
    await _joint(db_session, tmp_path / "fleurs.docx", message)
    neuf = "# Les fleurs du mariage\n\n| Pièce | Prix | Couleur |\n| --- | --- | --- |\n| Bouquet | 120 € | blanc |\n| Arche | 390 € | vert |"
    arguments = {"format": "docx", "content": neuf, "reprise": "corriger"}
    poser_la_demande(arguments, [message])
    note = await poser_la_retouche(arguments, db_session, "fil", message)
    assert arguments["_retouche_ecran"]["ajouts"] == ["colonne Couleur"] and CLE_RETOUCHE in arguments
    assert "aucune couleur du fichier ne change" in note


async def test_une_police_demandee_reste_une_demande_d_aspect(tmp_path, db_session, monkeypatch):
    """« En Arial » : la copie ne sait pas changer la police. Le gabarit la porte, et la réponse le dit."""
    from tests.test_093_sur_une_page_dit_autrement import _joint

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    d = Document()
    d.add_heading("Conditions de l’atelier", 1)
    d.add_paragraph("Les pièces confiées sont assurées pendant tout le chantier.")
    d.save(tmp_path / "conditions.docx")
    message = "Mets tout en police Arial et ajoute que le devis est gratuit."
    await _joint(db_session, tmp_path / "conditions.docx", message)
    arguments = {"format": "docx", "content": extract_text(tmp_path / "conditions.docx") + "\n\nLe devis est gratuit.", "reprise": "corriger"}
    poser_la_demande(arguments, [message])
    note = await poser_la_retouche(arguments, db_session, "fil", message)
    assert CLE_RETOUCHE not in arguments and "est refait avec la mise en page de THÉRÈSE" in note
