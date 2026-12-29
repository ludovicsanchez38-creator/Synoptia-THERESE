"""Le modèle joint au tableau du formulaire une ligne qui, sur le papier, vient après."""
import pytest
from app.services.retouche.geste import retoucher
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn


@pytest.mark.parametrize(("titre", "choix", "colonne", "variante"), [
    ("Prêt de costumes", "Usage", "Pièces empruntées", "Article"),
    ("Tissage", "Expédition", "Toiles fournies", "Libellé"),
    ("Facture instrumentale", "Réglage", "Travaux convenus", "Opération"),
])
@pytest.mark.parametrize("coches", ["☒ matin　☐ soir", "☐ matin  ☒ soir"])
def test_la_rubrique_revient_a_sa_place(tmp_path, titre, choix, colonne, variante, coches):
    d = Document()
    d.add_heading(titre, 1)
    t = d.add_table(1, 3)
    for i, (k, v) in enumerate([("Nom", "Mélodie"), ("Ville", "Nantes"), ("Code", "D793")]):
        t.cell(0, i).text = k
        t.cell(0, i).add_paragraph(v)
    p = d.add_paragraph(choix + " : ")
    for coche, libelle in [("☒", "matin"), ("☐", "soir")]:
        p._p.append(parse_xml(
            f'<w:sdt {nsdecls("w", "w14")}><w:sdtPr><w14:checkbox><w14:checked w14:val="{int(coche == "☒")}"/></w14:checkbox></w:sdtPr>'
            f'<w:sdtContent><w:r><w:t>{coche}</w:t></w:r></w:sdtContent></w:sdt>'))
        p.add_run(f" {libelle}   ")
    t = d.add_table(2, 3)
    for i, valeurs in enumerate([[colonne, "Nombre", "Dépôt"], ["Provisoire", "8", "Lundi"]]):
        for j, v in enumerate(valeurs):
            t.cell(i, j).text = v
    d.add_paragraph("Le matériel est remis au guichet central.")
    source = tmp_path / "piece.docx"
    sortie = tmp_path / "neuve.docx"
    d.save(source)
    contenu = f"""# {titre}

| | |
| --- | --- |
| Nom | Myriam |
| Ville | Blois |
| Code | ........ |
| {choix} | {coches} |

## {colonne}

| {variante} | Nombre | Dépôt |
| --- | --- | --- |
| Série | 3 | Mardi |

Le matériel est remis au guichet central."""
    bilan = retoucher("docx", source, contenu, sortie, message="Un autre exemplaire", comprise={"reprise": "autre_destinataire"})
    copie = Document(sortie)
    grille, liste = copie.tables
    assert [c.text for c in grille.rows[0].cells] == ["Nom\nMyriam", "Ville\nBlois", "Code\n"]
    assert liste.cell(0, 0).text == colonne and liste.cell(1, 0).text == "Série"
    corps = copie.element.body
    assert corps.xml.count(colonne) == 1 and variante not in corps.xml and not bilan.gardes
    assert [c.get(qn("w14:val")) for c in corps.iter(qn("w14:checked"))] == [str(int(c == "☒")) for c in coches if c in "☒☐"]
    assert [t.text for s in corps.iter(qn("w:sdtContent")) for t in s.iter(qn("w:t"))] == [c for c in coches if c in "☒☐"]
