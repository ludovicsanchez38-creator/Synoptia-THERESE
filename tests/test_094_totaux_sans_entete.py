"""Sur une copie Word, les montants peuvent commencer dès la première ligne."""
import pytest
from app.services.file_parser import extract_text
from app.services.retouche import retoucher
from docx import Document


@pytest.mark.parametrize(("metier", "demande", "lignes"), [
    ("Céramique", "Actualise le lot de bols.", [
        ("Bols", "40 €"), ("Émail", "30 €"), ("Cuisson", "10 €"), ("Total HT", "80 €"),
    ]),
    ("Traduction", "Modifie le récapitulatif des traductions.", [
        ("Total HT", "40 €"), ("TVA 10 %", "2 €"), ("TVA 20 %", "4 €"), ("Total TTC", "46 €"),
    ]),
    ("Accord de pianos", "Reprends le montant du dernier accord.", [
        ("Service", "Montant"), ("Accord", "40 €"), ("Trajet", "10 €"),
        ("Total de l’année HT", "50 €"), ("TVA 20 %", "10 €"), ("Total de l’année TTC", "60 €"),
    ]),
])
@pytest.mark.parametrize("faux", [False, True])
def test_la_premiere_somme_et_la_base_de_taxe(tmp_path, metier, demande, lignes, faux):
    doc = Document()
    doc.add_heading(metier, 1)
    tableau = doc.add_table(len(lignes), 2)
    for ligne, valeurs in zip(tableau.rows, lignes, strict=True):
        for case, valeur in zip(ligne.cells, valeurs, strict=True):
            case.text = valeur.replace("40 €", "35 €")
    source, copie = tmp_path / "source.docx", tmp_path / "nouveau.docx"
    doc.save(source)
    texte = extract_text(source).replace("35 €", "42 €" if faux else "40 €")
    bilan = retoucher("docx", source, texte, copie, message=demande, comprise={"reprise": "corriger"})
    assert bilan.modifies
    assert bool(bilan.erreurs_de_calcul) is faux

