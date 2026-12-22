"""0.93 (Plateau, passe 6) : une carte de prix en deux tableaux, « Café | Prix » en tête des deux.

Changer un seul prix ajoutait une ligne « Café | Prix » au second tableau, deux fois sur deux.
"""
from pathlib import Path

from app.services.retouche.geste import retoucher
from docx import Document


def _carte(tmp_path: Path) -> Path:
    d = Document()
    d.add_paragraph().add_run("Carte des cafés").bold = True
    for nom, lignes in (("Origines", (("Sidamo", "24,90 €"), ("Huila", "23,50 €"))), ("Mélanges", (("Cimes", "22,40 €"), ("Décaféiné", "26,80 €")))):
        d.add_paragraph(nom)
        t = d.add_table(3, 2)
        for rang, textes in enumerate((("Café", "Prix"), *lignes)):
            t.rows[rang].cells[0].text, t.rows[rang].cells[1].text = textes
    d.add_paragraph("commande@exemple.test")
    d.save(str(tmp_path / "carte.docx"))
    return tmp_path / "carte.docx"


def test_deux_tableaux_au_meme_en_tete_ne_se_coupent_pas(tmp_path):
    """« Café, Prix » en tête des deux tableaux : l'en-tête du second sortait en double."""
    from app.services.file_parser import extract_text

    source = _carte(tmp_path)
    bilan = retoucher("docx", source, extract_text(source).replace("24,90 €", "26,00 €"), tmp_path / "a.docx", message="Passe le Sidamo à 26 €")
    lu = Document(str(tmp_path / "a.docx"))
    assert [len(t.rows) for t in lu.tables] == [3, 3] and not bilan.ajoutes and bilan.modifies == [("24,90 €", "26,00 €")]


def test_deux_tableaux_qui_se_suivent_recopies_en_un_seul(tmp_path):
    d = Document(str(_carte(tmp_path)))
    entre = next(p for p in d.paragraphs if p.text == "Mélanges")
    entre._p.getparent().remove(entre._p)
    d.save(str(tmp_path / "suite.docx"))
    contenu = ("**Carte des cafés**\n\nOrigines\n\n| Café | Prix |\n| --- | --- |\n| Sidamo | 26,00 € |\n| Huila | 23,50 € |\n| Café | Prix |\n| Cimes | 22,40 € |\n| Décaféiné | 26,80 € |\n\n"
               "commande@exemple.test")
    retoucher("docx", tmp_path / "suite.docx", contenu, tmp_path / "a.docx", message="Passe le Sidamo à 26 €")
    lu = Document(str(tmp_path / "a.docx"))
    assert [[c.text for c in r.cells] for t in lu.tables for r in t.rows] == [
        ["Café", "Prix"], ["Sidamo", "26,00 €"], ["Huila", "23,50 €"], ["Café", "Prix"], ["Cimes", "22,40 €"], ["Décaféiné", "26,80 €"]]
