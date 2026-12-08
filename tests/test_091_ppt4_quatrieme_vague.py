"""0.91, quatrième vague de personas (08/12) : PowerPoint de Karim et de Camille.

Entrées : `data_091_ppt4_quatrieme_vague.json`. Le moteur ne garde pas
l'argument `content` de generate_document (ni journal, ni base : vérifié sur
les quatre bases chiffrées des bancs). Chaque contenu est reconstruit depuis
le .pptx produit chez le persona, dans la forme lue sur la carte (captures 24
et 25 de Karim) et sur le Word né de N1 ; le rejeu sur la candidate
`09e28e21` redonne exactement le fichier observé : Kimi 21 diapositives dont
7 au titre seul, Mistral 12 dont la 2 qui redit la couverture et la 9 au
titre seul, Camille Mistral 7 (« Sources (suite) »), Camille Synthetic 6 dont
les Sources sans aucun lien. Les textes vus (`vus`) sont les réponses du
modèle lues dans les bases, la plus récente d'abord.

Compte : le produit compte la couverture et la diapositive Sources (le reçu
« (N diapositives) » lit le fichier).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.pptx_generator import PptxSkill, reprendre_plan_vu
from pptx import Presentation

DONNEES = json.loads((Path(__file__).parent / "data_091_ppt4_quatrieme_vague.json").read_text(encoding="utf-8"))
MENTION = "Rédigé avec l’IA de THÉRÈSE"


async def _produire(nom: str, dossier: Path, contenu: str | None = None) -> list[dict]:
    cas = DONNEES[nom]
    args = {"format": "pptx", "title": cas["titre"], "content": contenu or cas["contenu"]}
    args = reprendre_plan_vu(args, cas["vus"][0], cas["vus"][1:], "")
    resultat = await PptxSkill(output_dir=dossier).execute(
        SkillParams(title=args["title"], content=args["content"]))
    diapositives = []
    for slide in Presentation(str(resultat.file_path)).slides:
        boites = [sh for sh in slide.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        corps = [sh.text_frame.text for sh in boites[1:] if sh.text_frame.text.strip() != MENTION]
        liens = [r.hyperlink.address for sh in boites for p in sh.text_frame.paragraphs
                 for r in p.runs if r.hyperlink and r.hyperlink.address]
        diapositives.append({"titre": boites[0].text_frame.text.strip(), "corps": corps, "liens": liens})
    return diapositives


def _sans_corps(diapositives: list[dict]) -> list[str]:
    return [d["titre"] for d in diapositives[1:] if not d["corps"]]


@pytest.mark.asyncio
async def test_kimi_un_titre_de_partie_ne_fait_plus_une_diapositive(tmp_path):
    d = await _produire("karim-kimi", tmp_path)
    assert _sans_corps(d) == []
    # Huit demandées : couverture et sept parties (21 avant). Cinquième vague :
    # la partie 3, coupée en « (suite) » à 14 pt, tient à 14 pt resserré
    # (planche lot-ppt5, rien ne déborde) ; huit pour huit.
    assert len(d) == 8
    titres = [x["titre"] for x in d]
    assert titres[1] == "1. L’essentiel pour le CODIR"
    assert not any(t.endswith("(suite)") for t in titres)
    # Les sous-titres de la partie sont dans son corps, rien n'est perdu.
    assert "Trois messages" in d[1]["corps"][0] and "Décision recommandée" in d[1]["corps"][0]
    assert sum(len(x["liens"]) for x in d) == 17


@pytest.mark.asyncio
async def test_kimi_la_coupe_tombe_entre_deux_sous_titres(tmp_path):
    # Cinquième vague : la partie 3 de Karim tient désormais sur une
    # diapositive ; la règle de coupe se vérifie sur une partie deux fois plus
    # longue (la sienne, sous-titres répétés), qui ne tient pas.
    cas = DONNEES["karim-kimi"]
    debut = cas["contenu"].index("# 3. ADEME")
    fin = cas["contenu"].index("\n---", debut)
    partie = cas["contenu"][debut:fin]
    sous_parties = partie.split("\n", 1)[1]
    contenu = cas["contenu"][:fin] + "\n" + sous_parties.replace("## ", "## Bis : ") + cas["contenu"][fin:]
    d = await _produire("karim-kimi", tmp_path, contenu)
    suite = next(x for x in d if x["titre"].endswith("(suite)"))
    assert re.sub(r"\s+", " ", suite["corps"][0]).lstrip().startswith(("Pour une PME", "Bis : "))


@pytest.mark.asyncio
async def test_mistral_ni_couverture_redite_ni_partie_vide(tmp_path):
    d = await _produire("karim-mistral", tmp_path)
    titres = [x["titre"] for x in d]
    assert _sans_corps(d) == []
    assert "Titre et contexte" not in titres
    # Le titre de la présentation n'apparaît qu'une fois, le contexte va sur la couverture.
    tout = " ".join([x["titre"] for x in d] + [c for x in d for c in x["corps"]])
    assert tout.count("Décarbonation des PME industrielles en 2026 : aides publiques") == 1
    assert "Stratégie nationale bas-carbone" in " ".join(d[0]["corps"])
    # « Calendrier indicatif 2026 et recommandations » porte ses deux sous-parties.
    calendrier = next(x for x in d if x["titre"] == "Calendrier indicatif 2026 et recommandations")
    assert "Recommandations pour le comité de direction" in calendrier["corps"][0]
    # Huit diapositives écrites par le modèle, plus les Sources qu'il annonçait « en fin de deck ».
    assert len(d) == 9 and titres[-1] == "Sources" and len(d[-1]["liens"]) == 8


@pytest.mark.asyncio
async def test_camille_mistral_les_sources_tiennent_sur_une_diapositive(tmp_path):
    d = await _produire("camille-mistral", tmp_path)
    assert len(d) == 6
    assert [x["titre"] for x in d][-1] == "Sources"
    assert len(d[-1]["liens"]) == 13


@pytest.mark.asyncio
async def test_camille_synthetic_les_adresses_sans_https_restent_cliquables(tmp_path):
    d = await _produire("camille-synthetic", tmp_path)
    assert len(d) == 6
    assert d[-1]["liens"] == [
        "https://apprentissagealternance.fr",
        "https://entreprendre.service-public.gouv.fr/vosdroits/F23556",
        "https://economie.gouv.fr",
        "https://travail-emploi.gouv.fr",
    ]


def test_une_entree_sans_adresse_reste_du_texte():
    from app.services.skills.pptx_generator import _adresse_nue_en_lien

    assert _adresse_nue_en_lien("Décret n° 2025-174 — Légifrance") == "Décret n° 2025-174 — Légifrance"
    assert _adresse_nue_en_lien("contact@exemple.fr") == "contact@exemple.fr"


def test_une_vraie_premiere_partie_n_avale_pas_la_couverture():
    from app.services.skills.pptx_generator import _diapositives_de

    d = _diapositives_de("# Mon titre\n\n---\n\n## Contexte\n- a\n\n---\n\n## Offre\n- b\n")
    assert [x["title"] for x in d] == ["Mon titre", "Contexte", "Offre"]


@pytest.mark.asyncio
async def test_banc_kimi_la_couverture_du_modele_n_est_pas_doublee(tmp_path):
    """Entrée exacte (carte du banc du lot, 08/12) : « # Diapositive 1 — Décarbonation… »,
    son « ## » et cinq lignes sortaient en diapositive 2 sous le titre de la couverture."""
    d = await _produire("banc-kimi", tmp_path)
    titres = [x["titre"] for x in d]
    assert "Décarbonation des PME industrielles en 2026" not in titres
    assert titres[1] == "Le message clé pour le comité de direction"
    assert "Objectif" in " ".join(d[0]["corps"])
    assert _sans_corps(d) == []


@pytest.mark.asyncio
async def test_banc_mistral_huit_diapositives_et_les_sources(tmp_path):
    d = await _produire("banc-mistral", tmp_path)
    assert _sans_corps(d) == []
    assert [x["titre"] for x in d][-1] == "Sources" and len(d) == 9
