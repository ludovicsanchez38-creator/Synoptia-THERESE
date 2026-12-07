"""0.91, PowerPoint après recherche : constats des personas du 07/12.

Camille (Mistral) et Karim (Synthetic) ont ouvert un PowerPoint qu'ils ne
pouvaient pas montrer tel quel : titre doublé sur les diapositives 1 et 2,
12 et 11 diapositives pour 9 et 8 annoncées (« Sources (suite) », « Merci »),
une diapositive Sources sans aucune adresse alors que la conversation en
montrait, un nom de fichier abîmé (« l_embauche », coupé en plein mot).
Chaque test ouvre le fichier produit et compte.
"""

import re
from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.pptx_generator import PptxSkill, reprendre_plan_vu
from pptx import Presentation

TITRE_CAMILLE = "Aides à l'embauche d'un apprenti en 2026 — Réunion des associés"
CONTENU_CAMILLE = (
    "## Aides à l'embauche d'un apprenti en 2026\n"
    "Réunion des associés — Cabinet Fabre & Associés, Aix-en-Provence\n"
    "Décembre 2026 — préparé par Camille Roux\n\n---\n\n"
    "## Cadre légal 2026\n- Décret du 6 mars 2026\n- Contrats conclus à partir du 8 mars\n\n---\n\n"
    "## Aide exceptionnelle\n- De 750 € à 6 000 €\n- Versée par l'ASP\n\n---\n\n"
    "## Démarches\n- Signer le CERFA\n- Déposer la demande\n\n---\n\n"
    "## Sources\n"
    + "".join(
        f"- [Source {i}](https://exemple-{i}.gouv.fr/page-assez-longue-pour-tenir-deux-lignes/{i})\n"
        for i in range(1, 9)
    )
)

PLAN_KARIM = (
    "## France 2030 et la modernisation des PME industrielles\n*Codir du jeudi 10 décembre 2026*\n\n---\n\n"
    "## Objectif de la présentation\n- Situer l'opportunité\n- Identifier les guichets\n\n---\n\n"
    "## Le cadre du dispositif\n- France 2030 régionalisé\n- Nouvel axe modernisation\n\n---\n\n"
    "## Les guichets à surveiller\n- Première Usine\n- Projets de Modernisation\n\n---\n\n"
    "## Montants et intensités d'aide\n- [Montant à vérifier]\n- [Taux à vérifier]\n\n---\n\n"
    "## Critères d'éligibilité\n- Taille de l'entreprise\n- Nature du projet\n\n---\n\n"
    "## Calendrier et suites à donner\n- Étape 1\n- Étape 2\n\n---\n\n"
    "## Sources\n- info.gouv.fr, France 2030 régionalisé\n- Bpifrance, Première Usine\n"
    "- Innovation Avenir Grand Est, Projets de Modernisation\n"
)
TEXTE_KARIM = (
    "Voici ce que la recherche a donné.\n"
    "- France 2030 régionalisé ([info.gouv.fr](https://www.info.gouv.fr/actualite/france-2030-regionalise)).\n"
    "- « Première Usine » ([Bpifrance](https://www.bpifrance.fr/nos-appels-a-projets-concours/premiere-usine)).\n"
    "- Grand Est ([Innovation Avenir Grand Est](https://innovationavenir.grandest.fr/projets-de-modernisation/)).\n"
)
URLS_KARIM = {
    "https://www.info.gouv.fr/actualite/france-2030-regionalise",
    "https://www.bpifrance.fr/nos-appels-a-projets-concours/premiere-usine",
    "https://innovationavenir.grandest.fr/projets-de-modernisation/",
}


def _textes(prs) -> list[list[str]]:
    return [[s.text_frame.text for s in slide.shapes if s.has_text_frame] for slide in prs.slides]


def _liens(slide) -> set[str]:
    return {
        r.hyperlink.address
        for f in slide.shapes if f.has_text_frame
        for p in f.text_frame.paragraphs for r in p.runs if r.hyperlink.address
    }


async def _pptx(tmp_path: Path, titre: str, contenu: str):
    result = await PptxSkill(output_dir=tmp_path).execute(SkillParams(title=titre, content=contenu))
    return result, Presentation(str(result.file_path))


@pytest.mark.asyncio
async def test_camille_le_titre_n_apparait_qu_une_fois(tmp_path: Path):
    _, prs = await _pptx(tmp_path, TITRE_CAMILLE, CONTENU_CAMILLE)
    diapos = _textes(prs)
    occurrences = sum("Aides à l'embauche d'un apprenti en 2026" in t for d in diapos for t in d)
    assert occurrences == 1, diapos[:2]
    assert any("Cabinet Fabre" in t for t in diapos[0]), "les lignes de couverture restent sur la page de titre"
    assert diapos[1][0] == "Cadre légal 2026"


@pytest.mark.asyncio
async def test_karim_le_sous_titre_ne_repete_pas_le_titre(tmp_path: Path):
    contenu = "## France 2030 et la modernisation des PME industrielles\n\n---\n\n" + PLAN_KARIM.split("---\n\n", 1)[1]
    _, prs = await _pptx(tmp_path, "France 2030 et la modernisation des PME industrielles - état 2026", contenu)
    couverture = _textes(prs)[0]
    assert sum("France 2030 et la modernisation" in t for t in couverture) == 1, couverture


@pytest.mark.asyncio
async def test_le_fichier_a_le_nombre_de_diapositives_du_plan(tmp_path: Path):
    """8 diapositives annoncées (titre … sources) : 8 dans le fichier, sans « Merci » ni « (suite) »."""
    args = reprendre_plan_vu(
        {"format": "pptx", "title": "France 2030", "content": PLAN_KARIM}, TEXTE_KARIM, [], "fais le PowerPoint",
    )
    _, prs = await _pptx(tmp_path, args["title"], args["content"])
    titres = [d[0] for d in _textes(prs)]
    assert len(prs.slides) == 8, titres
    assert not any(t.startswith("Merci") or "(suite)" in t for t in titres), titres
    assert any("Rédigé avec l’IA de THÉRÈSE" in t for t in _textes(prs)[0])


@pytest.mark.asyncio
async def test_huit_sources_tiennent_sur_une_diapositive(tmp_path: Path):
    _, prs = await _pptx(tmp_path, TITRE_CAMILLE, CONTENU_CAMILLE)
    titres = [d[0] for d in _textes(prs)]
    assert titres.count("Sources") == 1 and "Sources (suite)" not in titres, titres
    assert len(prs.slides) == 5, titres
    assert len(_liens(list(prs.slides)[-1])) == 8


@pytest.mark.asyncio
async def test_la_diapositive_sources_porte_les_liens_vus(tmp_path: Path):
    """Karim : la diapositive Sources du modèle (« site, titre ») n'avait aucune adresse."""
    args = reprendre_plan_vu(
        {"format": "pptx", "title": "France 2030", "content": PLAN_KARIM}, TEXTE_KARIM, [], "fais le PowerPoint",
    )
    _, prs = await _pptx(tmp_path, args["title"], args["content"])
    derniere = list(prs.slides)[-1]
    assert _textes(prs)[-1][0] == "Sources"
    assert _liens(derniere) == URLS_KARIM


@pytest.mark.parametrize("skill", [PptxSkill, DocxSkill])
def test_le_nom_du_fichier_est_celui_qu_un_humain_donnerait(tmp_path: Path, skill):
    nom = skill(output_dir=tmp_path).get_output_path("af170425-891b", TITRE_CAMILLE).name
    assert nom.startswith("Aides à l'embauche d'un apprenti en 2026 — Réunion des"), nom
    assert "l_embauche" not in nom and "d_un" not in nom
    assert nom.endswith("_af170425.pptx" if skill is PptxSkill else "_af170425.docx")


def test_le_nom_ne_coupe_pas_un_mot_ni_ne_garde_de_caractere_interdit(tmp_path: Path):
    titre = 'France 2030 et la modernisation des PME industrielles : état 2026 / "codir"?'
    nom = PptxSkill(output_dir=tmp_path).get_output_path("af170425", titre).name
    base = nom.rsplit("_", 1)[0]
    assert not re.search(r'[<>:"/\\|?*]', nom), nom
    assert base.endswith(("industrielles", "état", "2026", "codir")), base
    assert not base.endswith((" ", ".")), base
