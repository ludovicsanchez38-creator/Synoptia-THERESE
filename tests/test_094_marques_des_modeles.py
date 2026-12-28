"""Ce que les modèles écrivent en plus du Markdown attendu ne s'imprime jamais chez le client, et rien de ce qu'ils écrivent ne se perd.

Fabrique du 28/12/2026, 120 tirages par format, avant : 8 Word sur 109 sans marque restée en clair, 11 refusés après l'accord, neuf
présentations avec un paragraphe ou un tableau disparu. Données inventées."""
import collections
import io
import re

import pytest
from app.services.skills import SkillExecuteRequest, get_skills_registry, init_skills
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.formules_tableur import valeurs_des_formules
from app.services.skills.marques_document import remettre_au_propre
from app.services.skills.pdf_generator import PdfSkill
from app.services.skills.pptx_generator import PptxSkill
from app.services.skills.xlsx_generator import XlsxSkill
from docx import Document
from docx.oxml.ns import qn
from pptx import Presentation
from pypdf import PdfReader

from tests.documents_094.fabrique import fabriquer

MARQUES = re.compile(r"\*\*|(?<!\w)__(?=\w)|(?m:^\s*#{1,6}\s)|\|\s*:?-{3,}|\[[ x]\]|<br|\]\(http|```|~~|(?<![\w*])\*(?=[^\s*])[^*\n]{1,60}(?<=\S)\*(?![\w*])")


def _lire(chemin, fmt):
    if fmt == "pdf":
        return "\n".join(p.extract_text() for p in PdfReader(str(chemin)).pages)
    if fmt == "docx":
        return "\n".join("".join(t.text or "" for t in p.iter(qn("w:t"))) for p in Document(str(chemin)).element.body.iter(qn("w:p")))
    lu = []
    for diapo in Presentation(str(chemin)).slides:
        for forme in diapo.shapes:
            if forme.has_text_frame:
                lu.append(forme.text_frame.text)
            if getattr(forme, "has_table", False) and forme.has_table:
                lu += [c.text for rang in forme.table.rows for c in rang.cells]
    return "\n".join(lu)


@pytest.mark.parametrize("graine", range(200, 230))
@pytest.mark.parametrize("fmt", ["docx", "pdf", "pptx"])
async def test_tout_s_y_lit_et_rien_ne_reste_en_clair(fmt, graine):
    await init_skills()
    titre, contenu, jetons = fabriquer(graine, fmt)
    registre = get_skills_registry()
    rendu = await registre.execute(f"{fmt}-pro", SkillExecuteRequest(prompt=titre, title=titre, context={"_demande_lue": True}), contenu)
    assert rendu.success, (rendu.error, contenu)
    texte = _lire(registre.output_dir / rendu.file_name, fmt)
    lus = collections.Counter(x.lower() for x in re.findall(r"zq\d{3}x", texte, re.IGNORECASE))
    assert [j for j in jetons if not lus[j]] == [], contenu
    if fmt == "docx":
        assert max(lus.values()) == 1, contenu
    reste = MARQUES.search(texte)
    assert reste is None, texte[max(0, reste.start() - 60):reste.end() + 60]


@pytest.mark.parametrize(("ecrit", "lu"), [
    ("Écrivez à [contact@atelier.test](mailto:contact@atelier.test)", "Écrivez à contact@atelier.test"),
    ("[06 12 34 56 78](tel:+33612345678)", "06 12 34 56 78"),
    ("Écrivez à [Ada](mailto:ada@atelier.test)", "Écrivez à Ada (ada@atelier.test)"),
    ("Voir [notre site](https://www.atelier.test/)", "Voir notre site (atelier.test)"),
    ("Voir [atelier.test](https://atelier.test)", "Voir atelier.test"),
    ("![Logo](logo.png)Atelier", "Atelier"),
    ("__Important__ et _à lire_, ***vraiment***", "**Important** et *à lire*, **vraiment**"),
    ("jean_paul_roux@atelier.test, dossier_client_2026", "jean_paul_roux@atelier.test, dossier_client_2026"),
    ("Nom : ____________", "Nom : ____________"),
    ("<b>Prix</b> : 3 < 4 &amp; <u>net</u>", "**Prix** : 3 < 4 & net"),
    ("```markdown\n# Contrat\n\nArticle 1\n```", "# Contrat\n\nArticle 1"),
    ("Le SMS :\n```\nBonjour, votre voiture est prête.\n```\nMerci", "Le SMS :\nBonjour, votre voiture est prête.\nMerci"),
    ("Voici le document demandé :\n\n# Contrat\n\nArticle 1", "# Contrat\n\nArticle 1"),
    ("Voici nos tarifs :\n\n- Coupe : 38 €", "Voici nos tarifs :\n\n- Coupe : 38 €"),
    ("1\\. Pose \\- finition", "1. Pose - finition"),
])
def test_chaque_marque_se_lit(ecrit, lu):
    assert remettre_au_propre(ecrit, "docx").strip() == lu


@pytest.mark.parametrize(("ecrit", "lu"), [
    ("```markdown\n# Contrat\n\nArticle 1\n```", "# Contrat\n\nArticle 1"),
    ("```\n# Contrat\n\nArticle 1\n```", "# Contrat\n\nArticle 1"),
    ("Le SMS :\n```\nBonjour, votre voiture est prête.\n```\nMerci", "Le SMS :\nBonjour, votre voiture est prête.\nMerci"),
    *[(bloc, bloc) for bloc in ("Les cotes :\n```\nporte     210 x 90\nfenêtre   120 x 60\n```", "```text\n| Lot | Prix |\n|---|---|\n```", "```\n<p>Atelier</p>\n```")],
])
def test_dans_un_pdf_un_bloc_mis_en_page_garde_sa_forme(ecrit, lu):
    """Le message à recopier sort de sa police de machine à écrire. Des colonnes alignées, elles, se liraient de travers (B-1242)."""
    assert remettre_au_propre(ecrit, "pdf").strip() == lu


def test_un_ancien_prix_reste_barre(tmp_path):
    """« ~~45 €~~ 35 € » sans son trait se lirait « 45 € 35 € »."""
    doc, _ = DocxSkill(tmp_path).composer(SkillParams(title="Promo", content="# Promo\n\nCoupe : ~~45 €~~ 35 €"))
    barres = [r.text for p in doc.paragraphs for r in p.runs if r.font.strike]
    assert barres == ["45\u00a0€"] or barres == ["45 €"]
    assert "~~" not in PdfReader(io.BytesIO(PdfSkill(tmp_path)._construire(SkillParams(title="Promo", content="Coupe : ~~45 €~~ 35 €")))).pages[0].extract_text()


async def _diapos(tmp_path, contenu, **meta):
    rendu = await PptxSkill(tmp_path).execute(SkillParams(title="Tarifs", content=contenu, metadata=meta))
    diapos = []
    for d in Presentation(str(rendu.file_path)).slides:
        diapos.append((" ".join(f.text_frame.text for f in d.shapes if f.has_text_frame), sum(bool(getattr(f, "has_table", False) and f.has_table) for f in d.shapes),
                       sum(bool(getattr(f, "has_chart", False) and f.has_chart) for f in d.shapes)))
    return diapos


async def test_un_bloc_sans_titre_ne_disparait_pas(tmp_path):
    """Le tableau des tarifs, puis les coordonnées, écrits après « --- » sans titre : absents de la présentation, sans un mot."""
    diapos = await _diapos(tmp_path, "## Atelier Fictif\nTapisserie\n\n---\n\n## Nos tarifs\n\n---\n\n| Fauteuil | Prix |\n|---|---|\n| Crapaud | 420 € |\n\n---\n\n## Délais\n- Trois semaines\n\n---\n\nAppelez-nous au 06 12 34 56 78\nLe matin de préférence")
    assert len(diapos) == 4 and "Nos tarifs" in diapos[1][0] and diapos[1][1] == 1
    assert "06 12 34 56 78" in diapos[3][0].replace("\u00a0", " ")


async def test_un_tableau_suivi_de_cinq_puces_reste_un_tableau(tmp_path):
    points = "\n".join(f"- Point {i}" for i in range(1, 6))
    diapos = await _diapos(tmp_path, f"## Atelier\nTarifs\n\n---\n\n## Formules\n\n| Formule | Prix |\n|---|---|\n| Petite | 45 € |\n\n{points}\n\n---\n\n## Deux tableaux\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n| C | D |\n|---|---|\n| 3 | 4 |")
    assert [d[1] for d in diapos] == [0, 1, 0, 1, 1] and not any("|" in d[0] for d in diapos)
    assert "Formules (suite)" in diapos[2][0] and all(f"Point {i}" in diapos[2][0] for i in range(1, 6))


async def test_le_chiffre_d_affaires_par_annee_se_trace(tmp_path):
    """« Un graphique prévu n'a pas été posé, faute de chiffres à tracer », sous trois années chiffrées."""
    diapos = await _diapos(tmp_path, "## Bilan\nPour la banque\n\n---\n\n## Chiffre d'affaires\n- 2024 : 48 200 €\n- 2025 : 61 500 €\n- 2026 : 74 900 €\n\nGraphique : courbe ; X = Année ; Y = CA")
    assert sum(d[2] for d in diapos) == 1


def test_une_formule_entre_accents_graves_se_calcule(tmp_path):
    wb = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Achats", content="| Poste | Prix (€) | Qui |\n|---|---|---|\n| *Bois* | 12 | [Ada](mailto:ada@atelier.test) |\n| Colle | `3` | |\n| Total | `=SUM(B2:B3)` | |"))
    assert valeurs_des_formules(wb)["Données", 6, 2] == 15
    assert wb.active["A4"].value == "Bois" and wb.active["C4"].value == "Ada (ada@atelier.test)"
