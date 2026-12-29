"""Des paires dans une colonne de mise en page, indépendantes du corps du document."""
import pytest
from app.services.retouche.commun import NonRetouchable
from app.services.retouche.geste import retoucher
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn

CAS = [
    ("Reliure", "Dos", "Arrondi", "Refais le registre de reliure pour Maëlle."),
    ("Orfèvrerie", "Alliage", "Argent", "Pour Maëlle, reprends la présentation du bijou."),
    ("Sérigraphie", "Support", "Lin", "Je veux une copie pour Maëlle et son tirage."),
]


def _registre(tmp_path, activite, rubrique, champ):
    doc = Document()
    gauche, droite = doc.add_table(rows=1, cols=2).rows[0].cells
    gauche.paragraphs[0].text = "Atelier de création"
    for titre, valeur in (("Titulaire", "Ancien titulaire"), (rubrique, "Ancienne matière"), ("Dossier", "AB-152")):
        gauche.add_paragraph().add_run(titre).bold = True
        p = gauche.add_paragraph()
        if champ:
            p._p.append(parse_xml(f'<w:sdt {nsdecls("w")}><w:sdtPr><w:alias w:val="{titre}"/></w:sdtPr>'
                                  f'<w:sdtContent><w:r><w:t>{valeur}</w:t></w:r></w:sdtContent></w:sdt>'))
        else:
            p.text = valeur
    gauche.add_paragraph("Ouvert le samedi")
    droite.paragraphs[0].text = activite
    droite.add_paragraph("Exemplaire à conserver")
    table = droite.add_table(rows=2, cols=2)
    for ligne, cases in zip(table.rows, [("Pièce", "État"), ("Essai", "Prêt")], strict=True):
        for case, texte in zip(ligne.cells, cases, strict=True):
            case.text = texte
    droite.add_paragraph("Retrait à l’atelier sur présentation du reçu.")
    source = tmp_path / "registre.docx"
    doc.save(source)
    return source


@pytest.mark.parametrize(("activite", "rubrique", "valeur", "demande"), CAS)
@pytest.mark.parametrize("champ", [True, False])
@pytest.mark.parametrize("forme", ["titre", "gras", "ligne", "tableau"])
def test_une_colonne_recopiee_apres_le_titre(tmp_path, activite, rubrique, valeur, demande, champ, forme):
    source = _registre(tmp_path, activite, rubrique, champ)
    avant = source.read_bytes()
    sortie = tmp_path / "copie.docx"
    paires = [("Dossier", "ZY-349"), ("Titulaire", "Maëlle"), (rubrique, valeur)]
    formats = {"titre": "## {}\n\n{}", "gras": "**{}**\n{}", "ligne": "{} : {}", "tableau": "| {} | {} |"}
    lignes = [formats[forme].format(k, v) for k, v in paires]
    if forme == "tableau":
        lignes.insert(1, "|---|---|")
    bloc = "\n".join(lignes)
    texte = (f"Atelier de création\n\nOuvert le samedi\n\n# {activite}\n\nExemplaire à conserver\n\n{bloc}\n\n"
             "| Pièce | État |\n|---|---|\n| Essai | Prêt |\n\nRetrait à l’atelier sur présentation du reçu.")
    bilan = retoucher("docx", source, texte, sortie, message=demande, comprise={"reprise": "autre_destinataire"})
    gauche, droite = Document(sortie).tables[0].rows[0].cells
    assert ["".join(t.text or "" for t in p._p.iter(qn("w:t"))) for p in gauche.paragraphs] == [
        "Atelier de création", "Titulaire", "Maëlle", rubrique, valeur, "Dossier", "ZY-349", "Ouvert le samedi"]
    assert len(list(gauche._tc.iter(qn("w:sdt")))) == 3 * champ
    assert len(droite.tables) == 1 and droite.paragraphs[0].text == activite
    assert source.read_bytes() == avant and not bilan.gardes


def test_deux_valeurs_concurrentes_ne_sont_pas_departagees_par_le_rang(tmp_path):
    source = _registre(tmp_path, "Reliure", "Dos", True)
    with pytest.raises(NonRetouchable):
        retoucher("docx", source, "Atelier de création\n\nTitulaire\n\nMaëlle\n\nDos\n\nPlat\n\nDos\n\nRond\n\nDossier\n\nZY-349\n\n"
                  "Ouvert le samedi\n\nReliure\n\nExemplaire à conserver\n\nRetrait à l’atelier sur présentation du reçu.",
                  tmp_path / "copie.docx", comprise={"reprise": "autre_destinataire"})


@pytest.mark.parametrize(("activite", "rubrique", "valeur", "demande"), CAS)
def test_une_ligne_de_plus_dans_la_bonne_case(tmp_path, activite, rubrique, valeur, demande):
    source = _registre(tmp_path, activite, rubrique, True)
    sortie = tmp_path / "copie.docx"
    texte = (f"Atelier de création\n\nTitulaire\n\nMaëlle\n\n{rubrique}\n\n{valeur}\n\nDossier\n\nZY-349\n\n"
             f"Ouvert le samedi\n\n# {activite}\n\nExemplaire à conserver\n\n| Pièce | État |\n|---|---|\n| Essai | Prêt |\n\n"
             "## Précautions\n\nTenir au sec.\n\nRetrait à l’atelier sur présentation du reçu.")
    retoucher("docx", source, texte, sortie, message=demande, comprise={"reprise": "autre_destinataire"})
    gauche, droite = Document(sortie).tables[0].rows[0].cells
    assert "Précautions" not in gauche.text and "Tenir au sec." not in gauche.text
    assert [p.text for p in droite.paragraphs if p.text][-3:] == [
        "Précautions", "Tenir au sec.", "Retrait à l’atelier sur présentation du reçu."]
    assert not list(droite._tc.iter(qn("w:sdt")))
    assert "Ancien" not in gauche._tc.xml and "Maëlle" in gauche._tc.xml


@pytest.mark.parametrize("champ", [True, False])
def test_un_dossier_omis_ne_revient_pas_chez_un_autre_titulaire(tmp_path, champ):
    source = _registre(tmp_path, "Reliure", "Dos", champ)
    with pytest.raises(NonRetouchable):
        retoucher("docx", source, "Atelier de création\n\nTitulaire\n\nMaëlle\n\nDos\n\nRond\n\n"
                  "Ouvert le samedi\n\nReliure\n\nExemplaire à conserver\n\n| Pièce | État |\n|---|---|\n| Essai | Prêt |\n\n"
                  "Retrait à l’atelier sur présentation du reçu.", tmp_path / "copie.docx", comprise={"reprise": "autre_destinataire"})


@pytest.mark.parametrize(("activite", "rubrique", "valeur", "demande"), CAS)
def test_les_pointilles_explicites_remplacent_aussi_une_note_libre(tmp_path, activite, rubrique, valeur, demande):
    source = _registre(tmp_path, activite, rubrique, False)
    doc = Document(source)
    droite = doc.tables[0].cell(0, 1)
    droite.add_paragraph().add_run("Observations").bold = True
    droite.add_paragraph("Le titulaire précédent a laissé son double au dépôt.")
    doc.save(source)
    sortie = tmp_path / "copie.docx"
    texte = (f"Atelier de création\n\nTitulaire\n\nMaëlle\n\n{rubrique}\n\n{valeur}\n\nDossier\n\nZY-349\n\n"
             f"Ouvert le samedi\n\n# {activite}\n\nExemplaire à conserver\n\n| Pièce | État |\n|---|---|\n| Essai | Prêt |\n\n"
             "Retrait à l’atelier sur présentation du reçu.\n\n## Observations\n\n..............")
    retoucher("docx", source, texte, sortie, message=demande)
    corps = Document(sortie).tables[0].cell(0, 1)
    assert corps.paragraphs[-1].text == ".............."
    assert "précédent" not in corps.text
