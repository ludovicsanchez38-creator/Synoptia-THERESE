"""Le second en-tête ouvre un nouveau tableau même sans ligne blanche."""
from app.services.skills.markdown_docx import render_markdown_docx
from docx import Document


def test_tableaux_accoles(tmp_path):
    chemin = tmp_path / "pose.docx"
    render_markdown_docx("| Article | Prix |\n| --- | --- |\n| Vis | 2 |\n| Jour | Heure |\n| --- | --- |\n| Mardi | 14 h |", chemin)
    un, deux = Document(chemin).tables
    assert [[cell.text for cell in ligne.cells] for ligne in un.rows] == [["Article", "Prix"], ["Vis", "2"]]
    assert [[cell.text for cell in ligne.cells] for ligne in deux.rows] == [["Jour", "Heure"], ["Mardi", "14 h"]]
