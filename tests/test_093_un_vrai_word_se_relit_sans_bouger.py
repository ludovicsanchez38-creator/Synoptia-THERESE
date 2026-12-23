"""0.93 (Plateau, passe 11) : relus avec leur propre texte, vingt vrais Word sur quarante-trois bougeaient. Les barres d'un pied de page disparaissaient, un encadré,
une fiche à remplir et une liste encadrée s'imprimaient deux fois, « # » en tête de colonne passait pour un titre, « > » tapé à la main s'effaçait."""
import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from docx import Document

PIED = "Tél : 04 92 00 00 01  |  SIRET : 918 599 671  |  contact@roux.test"
ENCADRE = "ASTUCE\nQuinze minutes suffisent :\n• Lundi matin\n• Avec un café"


def _document(tmp_path):
    d = Document()
    d.add_paragraph("> Installation chez le client")
    t = d.add_table(3, 3)
    for r, rang in enumerate((("#", "Livrable", "Format"), ("1", "Le plan de masse", "PDF"), ("2", "Le devis signé", "Word"))):
        for c, dit in enumerate(rang):
            t.cell(r, c).text = dit
    d.add_paragraph("À retenir")
    d.add_table(1, 1).cell(0, 0).text = ENCADRE
    d.add_paragraph("Vos coordonnées")
    f = d.add_table(3, 2)
    for r, dit in enumerate(("Nom", "Prénom", "Téléphone")):
        f.cell(r, 0).text = dit
    d.add_paragraph("Compétences validées")
    u = d.add_table(3, 1)
    for r, dit in enumerate(("Lire un plan de menuiserie", "Poser une fenêtre en rénovation", "Régler une porte ancienne")):
        u.cell(r, 0).text = dit
    d.add_paragraph("Délai : 15 jours.")
    d.sections[0].footer.paragraphs[0].text = PIED
    d.save(tmp_path / "f.docx")
    return tmp_path / "f.docx"


def _en_markdown(texte):
    """Ce qu'un modèle rend du même document."""
    return (texte.replace("ASTUCE<br>", "**ASTUCE**\n").replace("<br>", "\n").replace("• ", "- ").replace("Nom\t", "Nom :").replace("Prénom\t", "Prénom : ........").replace("Téléphone\t", "Téléphone")
            .replace("#\tLivrable\tFormat\n\n1\tLe plan de masse\tPDF\n\n2\tLe devis signé\tWord", "| # | Livrable | Format |\n|---|---|---|\n| 1 | Le plan de masse | PDF |\n| 2 | Le devis signé | Word |")
            .replace("Lire un plan", "- Lire un plan").replace("Poser une", "- Poser une").replace("Régler une", "- Régler une").replace("  |  ", " | "))


@pytest.mark.parametrize("facon", [lambda t: t, _en_markdown], ids=["tel quel", "en markdown"])
def test_rien_ne_bouge_sauf_ce_qui_est_demande(tmp_path, facon):
    source = _document(tmp_path)
    lu = extract_text(source)
    bilan = retoucher("docx", source, facon(lu).replace("15 jours", "21 jours"), tmp_path / "s.docx", message="le délai passe à 21 jours")
    assert extract_text(tmp_path / "s.docx") == lu.replace("15 jours", "21 jours")
    assert len(bilan.modifies) == 1 and not (bilan.ajoutes or bilan.retires or bilan.gardes)


def test_une_fiche_remplie_se_remplit_dans_ses_cases(tmp_path):
    source = _document(tmp_path)
    contenu = extract_text(source).replace("Nom\t", "Nom : Vial").replace("Prénom\t", "Prénom : Paulette").replace("Téléphone\t", "Téléphone :")
    retoucher("docx", source, contenu, tmp_path / "s.docx", message="remplis pour Paulette Vial")
    d = Document(str(tmp_path / "s.docx"))
    assert [[c.text for c in r.cells] for r in d.tables[2].rows] == [["Nom", "Vial"], ["Prénom", "Paulette"], ["Téléphone", ""]]


def test_un_pied_change_garde_ses_barres(tmp_path):
    source = _document(tmp_path)
    retoucher("docx", source, extract_text(source).replace("04 92 00 00 01", "04 92 00 00 02"), tmp_path / "s.docx", message="le téléphone finit par 02")
    pied = Document(str(tmp_path / "s.docx")).sections[0].footer.paragraphs[0].text
    assert pied.count("|") == 2 and "04 92 00 00 02" in pied
