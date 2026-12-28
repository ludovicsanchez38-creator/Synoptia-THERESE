"""Changer les prix d’un document n’autorise pas à le recomposer."""

from pathlib import Path

import pytest
from app.services.retouche.geste import retoucher
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Cm
from lxml.etree import tostring


def _sans_texte(doc):
    for morceau in doc.element.body.iter(qn("w:t")):
        morceau.text = ""
    return tostring(doc.element.body)


@pytest.mark.parametrize("separateur", ["\t", "  ", " | "])
def test_garde_les_deux_pages_et_les_morceaux_de_texte(tmp_path, separateur):
    source, sortie = tmp_path / "travaux.docx", tmp_path / "copie.docx"
    doc = Document()
    doc.sections[0].top_margin = Cm(4)
    doc.sections[0].footer.paragraphs[0].text = "Signatures"
    doc.add_heading("Offre de pose", 1)
    tableau = doc.add_table(rows=2, cols=2)
    tableau.cell(0, 0).text = "Deux étagères à 55,00 €"
    tableau.cell(0, 1).text = "110,00 €"
    tableau.cell(1, 0).text = "Déplacement"
    tableau.cell(1, 1).text = "30,00 €"
    doc.add_page_break()
    p = doc.add_paragraph("Total à payer ")
    p.add_run("14").bold = True
    p.add_run("0,00 €")
    doc.save(source)
    neuf = "\n".join(["# Offre de pose", f"Deux étagères à 65,00 €{separateur}130,00 €",
                       f"Déplacement{separateur}30,00 €", "Total à payer 160,00 €"])
    bilan = retoucher("docx", source, neuf, sortie, message="Recalcule à 65 € l’unité.",
                      comprise={"reprise": "corriger", "une_page": True})
    copie = Document(sortie)
    assert not bilan.page and not bilan.ajoutes and not bilan.gardes and not bilan.perdus
    assert len(bilan.modifies) == 3
    assert copie.tables[0].cell(0, 0).text == "Deux étagères à 65,00 €"
    assert copie.tables[0].cell(0, 1).text == "130,00 €"
    assert copie.paragraphs[-1].text == "Total à payer 160,00 €"
    assert copie.paragraphs[-1].runs[1].text == "16"
    assert copie.sections[0].footer.paragraphs[0].text == "Signatures"
    assert _sans_texte(copie) == _sans_texte(doc)


@pytest.mark.parametrize("message", [
    "L’intervention revient maintenant à 72 euros. Le reste est bon.",
    "On s’est entendus sur soixante-douze, tu mets le total à jour avec ça ?",
    "Passe la visite à 72 €, laisse mes deux feuilles comme elles sont.",
    "Change le montant et fais tenir le tout sur une page.",
])
async def test_carte_et_copie_de_deux_pages_avec_tableau_imbrique(tmp_path, db_session, monkeypatch, message):
    from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
    from app.services.skills.demande_de_document import poser_la_demande

    from tests.test_093_sur_une_page_dit_autrement import _joint

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    source, sortie = tmp_path / "visite.docx", tmp_path / "nouveau.docx"
    doc = Document()
    parties = doc.add_table(rows=1, cols=2)
    parties.cell(0, 0).text = "Atelier"
    parties.cell(0, 0).add_paragraph("Colmar")
    parties.cell(0, 1).text = "Client"
    parties.cell(0, 1).add_paragraph("Strasbourg")
    doc.add_page_break()
    frais = doc.add_table(rows=1, cols=1).cell(0, 0).add_table(rows=2, cols=2)
    for ligne, valeurs in zip(frais.rows, [("Visite", "68 €"), ("Trois visites", "204 €")], strict=True):
        for case, valeur in zip(ligne.cells, valeurs, strict=True):
            case.text = valeur
    doc.save(source)
    await _joint(db_session, source, message)
    contenu = "Atelier\tClient\nColmar\tStrasbourg\nVisite\t72 €\nTrois visites\t216 €"
    arguments = {"format": "docx", "content": contenu, "une_page": True, "reprise": "corriger"}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    carte = arguments["_retouche_ecran"]
    assert carte["changements"] == [["68 €", "72 €"], ["204 €", "216 €"]]
    assert not carte["ajouts"] and not carte["retires"]
    pose = arguments[CLE_RETOUCHE]
    bilan = retoucher("docx", source, pose["contenu"], sortie, message=message, comprise=pose["_demande_comprise"])
    assert not bilan.page and not bilan.perdus
    copie = Document(sortie)
    cases = copie.tables[1].cell(0, 0).tables[0].column_cells(1)
    assert [c.text for c in cases] == ["72 €", "216 €"]
    assert _sans_texte(copie) == _sans_texte(doc)
