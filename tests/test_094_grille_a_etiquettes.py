"""Des étiquettes en haut de chaque case, les valeurs dessous, même après une nouvelle saisie."""

import pytest
from app.services.retouche.geste import retoucher
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn

_DATE = '<w:date w:fullDate="2023-08-12T00:00:00Z"><w:dateFormat w:val="dd/MM/yyyy"/></w:date>'
_LISTE = '<w:dropDownList><w:listItem w:value="Soie"/><w:listItem w:value="Lin"/></w:dropDownList>'
_COCHE = '<w14:checkbox><w14:checked w14:val="1"/></w14:checkbox>'


def _champ(p, nom, valeur, genre):
    p._p.append(parse_xml(
        f'<w:sdt {nsdecls("w", "w14")}><w:sdtPr><w:alias w:val="{nom}"/>{genre}</w:sdtPr>'
        f'<w:sdtContent><w:r><w:rPr><w:b/></w:rPr><w:t>{valeur}</w:t></w:r></w:sdtContent></w:sdt>'))


def _fiche(tmp_path):
    d = Document()
    d.add_heading("Essayage", 1)
    t = d.add_table(2, 4)
    for r, ligne in enumerate([
        [("Maison", "Couture Blanc", "<w:text/>"), ("Collection", "Soie", _LISTE), ("Retrait", "12/08/2023", _DATE)],
        [("Coupe", "Cintrée", "<w:text/>"), ("Manche", "35 cm", "<w:text/>"), ("Doublure", "☒", _COCHE)],
    ]):
        t.cell(r, 0).merge(t.cell(r, 1))
        for c, (nom, valeur, genre) in zip((0, 2, 3), ligne, strict=True):
            case = t.cell(r, c)
            case.paragraphs[0].add_run(nom).italic = True
            _champ(case.add_paragraph(), nom, valeur, genre)
    d.add_table(1, 2).rows[0].cells[0].text = "Finitions"
    d.tables[1].cell(0, 1).text = "Durée"
    d.add_paragraph("Retouches")
    _champ(d.add_table(1, 1).cell(0, 0).paragraphs[0], "Retouches", "Broder le col", "<w:text/>")
    d.sections[0].footer.paragraphs[0].text = "Atelier de la rive"
    source = tmp_path / "essayage.docx"
    d.save(source)
    return source


def _lire(case):
    return ["".join(t.text or "" for t in p._p.iter(qn("w:t"))) for p in case.paragraphs]


@pytest.mark.parametrize(("demande", "suite", "manche"), [
    ("Une fiche pour la maison Mauve", "| Coupe | Manche | Doublure |\n|---|---|---|\n| Droite | ........ | ☐ |", ""),
    ("Voici les mesures de la prochaine série", "| Doublure | Coupe |\n|---|---|\n| ☐ | Droite |", ""),
    ("Repars de celle-ci pour Mauve", "| Coupe | Manche | Doublure |\n|---|---|---|\n| Droite | 41 cm | ☐ |", "41 cm"),
])
def test_valeurs_et_controles_retrouvent_leur_case(tmp_path, demande, suite, manche):
    source = _fiche(tmp_path)
    contenu = f"""# Essayage

| Maison | Retrait | Collection |
|---|---|---|
| Mauve | 05/09/2027 | Lin |

{suite}

## Finitions

| Finitions | Durée |
|---|---|

## Retouches

........
........"""
    sortie = tmp_path / "nouveau.docx"
    bilan = retoucher("docx", source, contenu, sortie, message=demande, comprise={"reprise": "autre_destinataire"})
    d = Document(sortie)
    t, finitions, cadre = d.tables
    assert len(t.rows) == 2 and t.cell(0, 0)._tc is t.cell(0, 1)._tc
    assert _lire(t.cell(0, 0)) == ["Maison", "Mauve"]
    assert t.cell(0, 0).paragraphs[0].runs[0].italic
    assert _lire(t.cell(0, 2)) == ["Collection", "Lin"]
    assert _lire(t.cell(0, 3)) == ["Retrait", "05/09/2027"]
    assert _lire(t.cell(1, 0)) == ["Coupe", "Droite"]
    assert _lire(t.cell(1, 2)) == ["Manche", manche]
    assert _lire(t.cell(1, 3)) == ["Doublure", "☐"]
    assert _lire(cadre.cell(0, 0)) == [""]
    assert [p.text for p in d.paragraphs if p.text] == ["Essayage", "Retouches"]
    assert finitions.cell(0, 0).text == "Finitions"
    assert d.sections[0].footer.paragraphs[0].text == "Atelier de la rive"
    corps = d.element.body
    assert len(corps.xpath(".//w:sdt")) == len(corps.xpath(".//w:sdtContent/w:r/w:rPr/w:b")) == 7
    assert len(corps.xpath(".//w:dropDownList/w:listItem")) == 2
    assert corps.xpath(".//w:date")[0].get(qn("w:fullDate"), "").split("T")[0] in ("", "2027-09-05")
    assert next(corps.iter(qn("w14:checked"))).get(qn("w14:val")) == "0"
    assert not bilan.gardes


def test_correction_partielle_sans_changement_de_personne(tmp_path):
    source = _fiche(tmp_path)
    sortie = tmp_path / "nouveau.docx"
    texte = "# Essayage\n\n| Maison | Collection | Retrait |\n|---|---|---|\n| Lune | Lin | 12/08/2023 |\n\nRetouches\n\nBroder le col"
    bilan = retoucher("docx", source, texte, sortie, message="Modifie seulement la première rangée", comprise={"reprise": "corriger"})
    t = Document(sortie).tables[0]
    assert _lire(t.cell(0, 0)) == ["Maison", "Lune"]
    assert _lire(t.cell(1, 2)) == ["Manche", "35 cm"]
    assert "35 cm" in " ".join(bilan.gardes)


@pytest.mark.parametrize(("demande", "metier", "produit"), [
    ("Prépare le prochain lot", "Poterie", "Bol"),
    ("Fais un autre bordereau", "Fleuriste", "Lys"),
    ("Reprends la fiche pour la série suivante", "Couture", "Jupe"),
])
def test_sans_controle_les_lignes_vides_restent_disponibles(tmp_path, demande, metier, produit):
    d = Document()
    d.add_heading(metier, 1)
    t = d.add_table(1, 2)
    for c, (nom, valeur) in enumerate([("Série", "AZ654"), ("Atelier", "Riom")]):
        t.cell(0, c).text = nom
        t.cell(0, c).add_paragraph(valeur)
    t = d.add_table(4, 2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Pièce", "Nombre"
    t.cell(1, 0).text, t.cell(1, 1).text = "Autre", "42"
    source, sortie = tmp_path / "serie.docx", tmp_path / "suivante.docx"
    d.save(source)
    contenu = f"# {metier}\n\n| Atelier | Série |\n|---|---|\n| Lyon | AZ675 |\n\n| Pièce | Nombre |\n|---|---|\n| {produit} | 5 |"
    retoucher("docx", source, contenu, sortie, message=demande, comprise={"reprise": "autre_destinataire"})
    grille, lignes = Document(sortie).tables
    assert grille.cell(0, 0).text == "Série\nAZ675"
    assert grille.cell(0, 1).text == "Atelier\nLyon"
    assert lignes.cell(1, 0).text == produit
    assert len(lignes.rows) == 4 and all(c.text == "" for r in lignes.rows[2:] for c in r.cells)


@pytest.mark.parametrize("mode", ["texte", "paires"])
def test_une_valeur_par_ligne_rejoint_aussi_la_grille(tmp_path, mode):
    source = _fiche(tmp_path)
    sortie = tmp_path / "rempli.docx"
    paires = [("Maison", "Mauve"), ("Collection", "Lin"), ("Retrait", "05/09/2027"),
              ("Manche", "48 cm"), ("Coupe", "Droite"), ("Doublure", "☐")]
    champs = "\n".join(f"{n} : {v}" for n, v in paires) if mode == "texte" else (
        "| | |\n|---|---|\n" + "\n".join(f"| {n} | {v} |" for n, v in paires))
    contenu = f"# Essayage\n\n{champs}\n\n## Retouches\n\n........"
    retoucher("docx", source, contenu, sortie, message="Une fiche pour Mauve", comprise={"reprise": "autre_destinataire"})
    grille, _, cadre = Document(sortie).tables
    assert _lire(grille.cell(0, 0)) == ["Maison", "Mauve"]
    assert _lire(grille.cell(1, 2)) == ["Manche", "48 cm"]
    assert _lire(cadre.cell(0, 0)) == [""]
