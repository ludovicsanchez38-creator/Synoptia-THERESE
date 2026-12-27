"""Une convention retouchée garde ses dessins et la place pour signer."""

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from docx import Document
from docx.shared import Cm


def _convention():
    document = Document()
    for texte in ("Accord de location", "Le local est prêté pour 5 jours.", "La caution s’élève à 320 €.",
                  "Cette somme sera rendue en fin de location.", "Plan de circulation"):
        document.add_paragraph(texte)
    return document


def _prolonger(document, tmp_path):
    source, sortie = tmp_path / "convention.docx", tmp_path / "copie.docx"
    document.add_paragraph("Fait en double exemplaire à Melun.")
    document.save(source)
    attendu = extract_text(source).replace("5 jours", "7 jours")
    bilan = retoucher("docx", source, attendu, sortie, message="passe à 7 jours")
    assert extract_text(sortie) == attendu
    assert bilan.modifies == [("Le local est prêté pour 5 jours.", "Le local est prêté pour 7 jours.")]
    assert not (bilan.gardes or bilan.retires or bilan.ajoutes or bilan.perdus)
    return Document(sortie)


@pytest.mark.parametrize("lignes", [
    ["  |", "  | → Presse", "  | → Stock"],
    ["| Entrée → Accueil |", "| Sortie → Jardin |"],
    ["Dépôt | → | Atelier", "Sortie | ← | Jardin"],
    ["|---|", "|   |", "|---|"],
    ["\t| Entrée\t→\tPorte", "\t| Sortie\t→\tCour"],
    ["|----> Pesée", "|----> Caisse"],
])
@pytest.mark.parametrize("retours", [True, False])
def test_un_schema_en_texte_reste_dans_ses_paragraphes(tmp_path, lignes, retours):
    document = _convention()
    for ligne in ["\n".join(lignes)] if retours else lignes:
        document.add_paragraph(ligne).paragraph_format.left_indent = Cm(1)
    copie = _prolonger(document, tmp_path)
    assert not copie.tables
    assert [p._p.xml for p in copie.paragraphs[5:]] == [p._p.xml for p in document.paragraphs[5:]]


@pytest.mark.timeout(5)
@pytest.mark.parametrize("gauche,droite", [
    ("Pour l’atelier\n\nLéa Tamier\nGérante", "Pour la maison\nClara Porte\nDirectrice"),
    ("Pour A\nMia L.\n\nLe :\t.. / ..", "Pour B\nJean B.\n\nLe :\t.. / .."),
    ("Pour la société | Nom\nAgathe", "Pour l’association | Nom\nJustine"),
    ("Pour l’atelier\n\nLéa Tamier\nGérante", "Pour l’école\nClara Porte"),
])
def test_les_cases_restent_cote_a_cote(tmp_path, gauche, droite):
    document = _convention()
    ligne = document.add_table(1, 2).rows[0]
    ligne.cells[0].text, ligne.cells[1].text = gauche, droite
    copie = _prolonger(document, tmp_path)
    assert len(copie.tables) == 1
    assert copie.tables[0]._tbl.xml == document.tables[0]._tbl.xml


def test_un_nom_change_sans_combler_le_blanc_pour_signer(tmp_path):
    document = _convention()
    ligne = document.add_table(1, 2).rows[0]
    ligne.cells[0].text = "Pour l’atelier\n\nLéa Tamier\nGérante"
    ligne.cells[1].text = "Pour la maison\n\nClara Porte\nDirectrice"
    source, sortie = tmp_path / "convention.docx", tmp_path / "copie.docx"
    document.save(source)
    attendu = extract_text(source).replace("Clara Porte", "Zoé Delmas")
    bilan = retoucher("docx", source, attendu, sortie, message="remplace Clara Porte par Zoé Delmas")
    copie = Document(sortie)
    assert copie.tables[0].cell(0, 1).text == "Pour la maison\n\nZoé Delmas\nDirectrice"
    assert copie.tables[0].cell(0, 0)._tc.xml == ligne.cells[0]._tc.xml
    assert extract_text(sortie) == attendu
    assert len(bilan.modifies) == 1 and not (bilan.ajoutes or bilan.retires or bilan.perdus)


def test_le_tableau_des_tarifs_reste_un_tableau_sous_le_schema(tmp_path):
    document = _convention()
    document.add_paragraph("Entrée | → | Atelier")
    document.add_paragraph("Sortie | → | Cour")
    tableau = document.add_table(2, 2)
    for ligne, textes in zip(tableau.rows, [("Salle", "Prix"), ("Atelier", "90 €")], strict=True):
        ligne.cells[0].text, ligne.cells[1].text = textes
    document.save(tmp_path / "salle.docx")
    attendu = extract_text(tmp_path / "salle.docx").replace("90 €", "95 €")
    contenu = attendu.replace("Salle\tPrix\n\nAtelier\t95 €", "| Salle | Prix |\n| --- | --- |\n| Atelier | 95 € |")
    retoucher("docx", tmp_path / "salle.docx", contenu, tmp_path / "copie.docx", message="passe à 95 €")
    assert extract_text(tmp_path / "copie.docx") == attendu
    assert len(Document(tmp_path / "copie.docx").tables) == 1
