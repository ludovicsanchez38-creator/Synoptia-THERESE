"""Le titre et le contrôle peuvent partager une ligne ou occuper deux cellules."""
from zipfile import ZipFile

import pytest
from app.services.retouche.geste import retoucher
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn

TITRES = ["Adhérent", "Retrait", "Code", "Payé"]
VALEURS = ["Maison Abélia", "11/04/2025", "AX554", "☒"]
CONTROLES = ["<w:text/>", '<w:date w:fullDate="2025-04-11T00:00:00Z"/>', "<w:text/>", '<w14:checkbox><w14:checked w14:val="1"/></w14:checkbox>']
DESTINATAIRE = {"reprise": "autre_destinataire"}


def _faire(dossier, genre, titre):
    d = Document()
    d.add_heading(titre, 1)
    if genre != "gras":
        tableau = d.add_table(4 if genre == "voisine" else 2, 2)
    for i, (k, valeur) in enumerate(zip(TITRES, VALEURS, strict=True)):
        if genre == "gras":
            p = d.add_paragraph()
            p.add_run(k + " : ").bold = True
            p.add_run(valeur)
            continue
        p = tableau.cell(i, 0).paragraphs[0] if genre == "voisine" else tableau.cell(i // 2, i % 2).paragraphs[0]
        r = p.add_run(k + (" : " if genre == "suite" else ""))
        r.bold = True
        if genre == "voisine":
            p = tableau.cell(i, 1).paragraphs[0]
        if genre == "saut":
            r.add_break()
        p._p.append(parse_xml(
            f'<w:sdt {nsdecls("w", "w14")}><w:sdtPr><w:alias w:val="{k}"/>{CONTROLES[i]}</w:sdtPr>'
            f'<w:sdtContent><w:r><w:t>{valeur}</w:t></w:r></w:sdtContent></w:sdt>'))
    d.add_paragraph("La remise se fait uniquement sur rendez-vous dans nos locaux.")
    source = dossier / "exemplaire.docx"
    d.save(source)
    return source


@pytest.mark.parametrize("genre", ["suite", "saut", "voisine", "gras"])
@pytest.mark.parametrize(("metier", "message", "grille"), [
    ("Bibliothèque", "Une nouvelle inscription", "| Adhérent | Retrait |\n|---|---|\n| Lis | 21/08/2027 |"),
    ("Cerf-volant", "Le même contrat pour Lis", "**Adhérent :** Lis\n**Retrait :** 21/08/2027\nCode : .......\nPayé : ☐"),
    ("Fonderie", "Refais la fiche au nom de Lis", "| Adhérent | Lis |\n|---|---|\n| Retrait | 21/08/2027 |\n| Code | |\n| Payé | ☐ |"),
])
def test_valeurs_absentes_et_internes(tmp_path, genre, metier, message, grille):
    source = _faire(tmp_path, genre, metier)
    avant = source.read_bytes()
    sortie = tmp_path / "copie.docx"
    texte = f"# {metier}\n\n{grille}\n\nLa remise se fait uniquement sur rendez-vous dans nos locaux."
    bilan = retoucher("docx", source, texte, sortie, message=message, comprise=DESTINATAIRE)
    assert source.read_bytes() == avant and not bilan.gardes
    with ZipFile(sortie) as archive:
        lu = archive.read("word/document.xml").decode()
    assert all(v not in lu for v in VALEURS) and "2025-04-11" not in lu
    d = Document(sortie)
    assert len(d.tables) == int(genre != "gras")
    assert len(d.element.body.xpath(".//w:b")) == 4
    if genre == "gras":
        assert [p.text.strip() for p in d.paragraphs[1:4]] == ["Adhérent : Lis", "Retrait : 21/08/2027", "Code :"]
        return
    assert len(d.tables[0].rows) == (4 if genre == "voisine" else 2)
    assert ["".join(t.text or "" for t in s.iter(qn("w:t"))) for s in d.element.body.xpath(".//w:sdtContent")] == ["Lis", "21/08/2027", "", "☐"]
    assert next(d.element.body.iter(qn("w14:checked"))).get(qn("w14:val")) == "0"
    assert d.element.body.xpath(".//w:date")[0].get(qn("w:fullDate"), "").startswith("2027-08-21")
    assert len(d.element.body.xpath(".//w:br")) == (4 if genre == "saut" else 0)


@pytest.mark.parametrize("genre", ["suite", "saut", "voisine"])
def test_modification_sans_changement_de_personne(tmp_path, genre):
    source = _faire(tmp_path, genre, "Perles")
    sortie = tmp_path / "copie.docx"
    texte = "# Perles\n\n| Adhérent | Retrait |\n|---|---|\n| Lis | 21/08/2027 |\n\nLa remise se fait uniquement sur rendez-vous dans nos locaux."
    retoucher("docx", source, texte, sortie, message="Change deux valeurs", comprise={"reprise": "corriger"})
    doc = Document(sortie)
    assert ["".join(t.text or "" for t in s.iter(qn("w:t"))) for s in doc.element.body.xpath(".//w:sdtContent")] == ["Lis", "21/08/2027", "AX554", "☒"]
