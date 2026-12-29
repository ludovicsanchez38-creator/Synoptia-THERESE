"""Le libellé en gras d'une clause ne suffit pas à en faire une case à vider."""

import pytest
from app.services.retouche.geste import retoucher
from docx import Document


@pytest.mark.parametrize(("objet", "rubrique", "disposition", "demande"), [
    ("Montre", "Conditions", "Le règlement doit être fait au retrait.", "Pour la montre de Romy, garde les conditions."),
    ("Selle", "Clause de garantie", "Les réparations sont couvertes pendant un an.", "La selle est pour Romy, même clause de garantie."),
    ("Plan", "Modalités de livraison", "Expédition en recommandé.", "Recopie le bon de Romy sans changer les modalités de livraison."),
])
@pytest.mark.parametrize("action", ["garder", "remplacer", "retirer"])
def test_clause_au_bas_des_champs(tmp_path, poste_a_paris, objet, rubrique, disposition, demande, action):
    doc = Document()
    doc.add_heading(objet, 1)
    for cle, valeur in (("Titulaire", "Marie Delorme"), ("Retrait", "02/01/2027"), ("Code", "M456"), (rubrique, disposition)):
        p = doc.add_paragraph()
        p.add_run(cle + " : ").bold = True
        p.add_run(valeur)
    doc.add_paragraph("La pièce est visible à l’atelier.")
    src, dst = tmp_path / "exemplaire.docx", tmp_path / "copie.docx"
    doc.save(src)
    avant = src.read_bytes()
    texte = f"# {objet}\n\n| Titulaire | Retrait |\n|---|---|\n| Romy | 21/08/2027 |\n\n"
    comprise = {"reprise": "autre_destinataire"}
    if action == "retirer":
        comprise["a_retirer"] = [rubrique + " : " + disposition]
        demande = f"Refais pour Romy et retire la ligne « {rubrique} »."
    if action == "remplacer":
        texte += rubrique + " : À définir.\n\n"
        demande = f"Refais pour Romy et mets À définir à la rubrique {rubrique}."
    texte += "La pièce est visible à l’atelier."
    bilan = retoucher("docx", src, texte, dst, message=demande, comprise=comprise)
    copie = Document(dst)
    lu = [p.text.strip() for p in copie.paragraphs]
    assert src.read_bytes() == avant
    assert "Titulaire : Romy" in lu and "Retrait : 21/08/2027" in lu
    assert "M456" not in str(lu) and "Marie Delorme" not in str(lu)
    assert (disposition in str(lu)) == (action == "garder")
    assert ("À définir." in str(lu)) == (action == "remplacer")
    assert (rubrique in str(lu)) == (action != "retirer")
    assert (rubrique + " : " + disposition in bilan.gardes) == (action == "garder")
