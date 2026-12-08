"""Sixième vague de personas (08/12/2026), PowerPoint, Karim.

Kimi : la ligne en gras sous le titre de couverture (« **KB Conseil — 8
décembre 2026** », « **Trame provisoire — … ** ») devenait la diapositive 2
(11 puis 9 pour 8) ; à l'essai 1, deux sous-titres sans numéro sous « 5.
France 2030 » faisaient deux diapositives de plus. Mistral : 9 pour 8 ; à
l'essai 2, la neuvième est la diapositive « Sources » ajoutée par le moteur
alors que les liens sont déjà sur les diapositives ; à l'essai 1, c'est la
diapositive « Sources principales » écrite par le modèle (elle reste), tenue
à 12 pt, illisible projetée.

Entrées reconstruites depuis les fichiers du persona (le moteur ne garde pas
l'argument `content`) ; rejouées sur la base `e779051018`, elles redonnent les
fichiers observés (Kimi 11 et 9, Mistral 9 et 9, mêmes titres et liens).
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from functools import cache
from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.pptx_generator import PptxSkill, reprendre_plan_vu
from PIL import ImageFont
from pptx import Presentation

DONNEES = json.loads(
    (Path(__file__).parent / "data_091_ppt6_sixieme_vague.json").read_text(encoding="utf-8")
)
EMU_PAR_PT = 12700
MENTION = "Rédigé avec l’IA de THÉRÈSE"


def _fichier(tmp_path: Path, cle: str, avec_vus: bool = True):
    cas = DONNEES[cle]
    arguments = {"format": "pptx", "title": cas["titre"], "content": cas["contenu"]}
    if avec_vus and cas.get("vus"):
        arguments = reprendre_plan_vu(arguments, cas["vus"][0], cas["vus"][1:], "")
    resultat = asyncio.run(
        PptxSkill(output_dir=tmp_path).execute(SkillParams(title=arguments["title"], content=arguments["content"]))
    )
    return Presentation(str(resultat.file_path))


def _titres(prs) -> list[str]:
    return [next(f.text_frame.text for f in s.shapes if f.has_text_frame) for s in prs.slides]


def _paragraphes_du_corps(slide) -> list:
    formes = [f for f in slide.shapes if f.has_text_frame and f.text_frame.text.strip()]
    return [
        p for f in formes[1:] if f.text_frame.text.strip() != MENTION
        for p in f.text_frame.paragraphs if "".join(r.text for r in p.runs).strip()
    ]


def _texte(prs) -> str:
    return re.sub(r"\s+", " ", " ".join(
        "".join(r.text for r in p.runs)
        for s in prs.slides for f in s.shapes if f.has_text_frame for p in f.text_frame.paragraphs
    ))


@cache
def _police(nom: str, gras: bool) -> ImageFont.FreeTypeFont:
    if shutil.which("fc-match") is None:
        pytest.skip("fc-match (fontconfig) absent : la mesure du texte de ces tests demande les polices du système")
    motif = f"{nom}:bold" if gras else nom
    chemin = subprocess.run(["fc-match", "-f", "%{file}", motif], capture_output=True, text=True).stdout
    return ImageFont.truetype(chemin, 100)


def _lignes(texte: str, police, taille: float, largeur: float) -> int:
    lignes, courante = 1, ""
    for mot in texte.split(" "):
        essai = f"{courante} {mot}" if courante else mot
        if police.getlength(essai) / 100 * taille <= largeur:
            courante = essai
            continue
        if courante:
            lignes += 1
        courante = ""
        for caractere in mot:
            if police.getlength(courante + caractere) / 100 * taille > largeur and courante:
                lignes, courante = lignes + 1, caractere
            else:
                courante += caractere
    return lignes


def _debordements(prs) -> list[str]:
    """Mesure avec les vraies polices de la machine (méthode du lot ppt5)."""
    defauts = []
    for rang, slide in enumerate(prs.slides, start=1):
        for forme in slide.shapes:
            if not forme.has_text_frame or not forme.text_frame.text.strip():
                continue
            cadre = forme.text_frame
            largeur = (forme.width - cadre.margin_left - cadre.margin_right) / EMU_PAR_PT
            hauteur = (cadre.margin_top + cadre.margin_bottom) / EMU_PAR_PT
            for p in cadre.paragraphs:
                taille = p.font.size.pt if p.font.size else 18.0
                police = _police(p.font.name or "Inter", bool(p.font.bold))
                montee, descente = police.getmetrics()
                texte = "".join(r.text for r in p.runs)
                hauteur += _lignes(texte, police, taille, largeur) * (montee + descente) / 100 * taille
                hauteur += p.space_before.pt if p.space_before else 0
            if hauteur > forme.height / EMU_PAR_PT + 1:
                defauts.append(f"diapositive {rang} : {hauteur:.0f} pt pour {forme.height / EMU_PAR_PT:.0f}")
    return defauts


# --- 1. La ligne en gras sous le titre appartient à la couverture --------------------


@pytest.mark.parametrize(("cle", "ligne"), [
    ("kimi_1", "KB Conseil — 8 décembre 2026"),
    ("kimi_2", "Trame provisoire — informations 2026 non vérifiées"),
])
def test_la_ligne_en_gras_sous_le_titre_est_le_sous_titre(tmp_path: Path, cle: str, ligne: str):
    prs = _fichier(tmp_path, cle)
    titres = _titres(prs)
    assert ligne not in titres, titres
    couverture = " ".join(f.text_frame.text for f in prs.slides[0].shapes if f.has_text_frame)
    assert ligne in couverture
    # Les deux lignes qui la suivent restent sur la couverture, rien n'est perdu.
    premieres = [x for x in DONNEES[cle]["contenu"].split("\n")[3:8] if x.strip()][:1]
    assert premieres and premieres[0].replace("**", "")[:40] in couverture


def test_kimi_2_tient_huit_pour_huit(tmp_path: Path):
    assert len(_fichier(tmp_path, "kimi_2").slides) == 8


def test_une_ligne_en_gras_qui_ouvre_une_diapositive_reste_une_diapositive(tmp_path: Path):
    """Garde : sans titre « # » ensuite, la ligne en gras n'est pas avalée."""
    contenu = "# Ma présentation\n\n**Introduction**\n\n- premier point\n- second point\n"
    resultat = asyncio.run(PptxSkill(output_dir=tmp_path).execute(
        SkillParams(title="Ma présentation", content=contenu)))
    texte = _texte(Presentation(str(resultat.file_path)))
    assert "premier point" in texte and "second point" in texte


# --- 3. Sous-titres plus profonds sous un titre numéroté ----------------------------


def test_kimi_1_les_sous_titres_de_la_partie_5_restent_dans_son_corps(tmp_path: Path):
    prs = _fichier(tmp_path, "kimi_1")
    titres = _titres(prs)
    assert len(titres) == 8, titres
    assert "Dossier à préparer sans attendre" not in titres
    assert "Vérifications préalables" not in titres
    rang = next(i for i, t in enumerate(titres) if t.startswith("5. France 2030"))
    corps = " ".join("".join(r.text for r in p.runs) for p in _paragraphes_du_corps(prs.slides[rang]))
    assert "Dossier à préparer sans attendre" in corps and "Vérifications préalables" in corps
    assert _debordements(prs) == []


def test_kimi_1_meme_niveau_que_les_diapositives_reste_le_choix_du_modele(tmp_path: Path):
    """Écrits au même niveau que les diapositives (« ## »), ce sont des
    diapositives du modèle : on ne les fusionne pas (rien n'est amputé)."""
    titres = _titres(_fichier(tmp_path, "kimi_1_meme_niveau"))
    assert "Dossier à préparer sans attendre" in titres
    assert "KB Conseil — 8 décembre 2026" not in titres


# --- 2a. Pas de diapositive Sources ajoutée quand les liens sont sur les diapositives --


def test_mistral_2_pas_de_sources_ajoutee_quand_les_liens_sont_deja_la(tmp_path: Path):
    prs = _fichier(tmp_path, "mistral_2")
    titres = _titres(prs)
    assert len(titres) == 8, titres
    assert not any(t.startswith("Sources") for t in titres)
    liens = {r.hyperlink.address for s in prs.slides for f in s.shapes if f.has_text_frame
             for p in f.text_frame.paragraphs for r in p.runs if r.hyperlink.address}
    # Chaque page montrée que le plan cite reste cliquable sur sa diapositive.
    for url in ("https://www.bpifrance.fr/catalogue-offres/pret-vert",
                "https://www.auvergnerhonealpes.fr/aides",
                "https://www.ecologie.gouv.fr/politiques-publiques/operations-standardisees-deconomies-denergie"):
        assert url in liens


def test_sans_aucune_adresse_dans_le_plan_la_diapositive_des_liens_vus_reste(tmp_path: Path):
    """Garde (cas des vaches au Brésil) : un plan sans lien garde ses Sources."""
    vus = "Résultats : [Embrapa](https://www.embrapa.br/gado) et [FAO](https://www.fao.org/brasil)."
    plan = "# Vaches au Brésil\n\n---\n\n## Cheptel\n\n- 230 millions de têtes\n\n---\n\n## Export\n\n- premier exportateur\n"
    arguments = reprendre_plan_vu({"format": "pptx", "title": "Vaches", "content": plan}, vus, [], "")
    assert "## Sources" in arguments["content"]
    assert "https://www.embrapa.br/gado" in arguments["content"]


# --- 2b. Une diapositive Sources reste lisible ----------------------------------------


def test_mistral_1_sources_du_modele_gardee_et_lisible(tmp_path: Path):
    prs = _fichier(tmp_path, "mistral_1")
    titres = _titres(prs)
    assert titres[-1] == "Sources principales"  # écrite et annoncée par le modèle : elle reste
    sources = prs.slides[len(titres) - 1]
    tailles = [p.font.size.pt for p in _paragraphes_du_corps(sources)]
    assert tailles and min(tailles) >= 14, tailles
    assert _debordements(prs) == []
    # Rien n'est perdu : les treize liens sont là, sur une ou deux diapositives.
    liens = [r for s in list(prs.slides)[len(titres) - 1:] for f in s.shapes if f.has_text_frame
             for p in f.text_frame.paragraphs for r in p.runs if r.hyperlink.address]
    assert len(liens) >= 13


def test_une_adresse_longue_dans_une_entree_s_affiche_par_son_site(tmp_path: Path):
    prs = _fichier(tmp_path, "mistral_1")
    texte = _texte(prs)
    assert "Relance des appels à projets décarbonation" in texte
    assert "https://www.ademe.fr/presse/communique-national" not in texte


def test_une_longue_liste_de_sources_passe_en_deux_colonnes_plutot_qu_en_petit_corps(tmp_path: Path):
    """Vingt sources : plus de corps à 12 pt ; deux colonnes à 14 pt au moins, sans débordement."""
    puces = "\n".join(
        f"- [Ministère, fiche pratique numéro {i} sur les aides]"
        f"(https://www.exemple.gouv.fr/aides/fiche-{i})" for i in range(20)
    )
    contenu = f"# Couverture\n\n---\n\n## Contenu\n\n- Un point\n\n---\n\n## Sources\n\n{puces}\n"
    resultat = asyncio.run(PptxSkill(output_dir=tmp_path).execute(SkillParams(title="Couverture", content=contenu)))
    prs = Presentation(str(resultat.file_path))
    sources = [s for t, s in zip(_titres(prs), prs.slides, strict=True) if t.startswith("Sources")]
    assert len(sources) == 1
    tailles = [p.font.size.pt for p in _paragraphes_du_corps(sources[0])]
    assert len(tailles) == 20 and min(tailles) >= 14, tailles
    boites = [f for f in sources[0].shapes if f.has_text_frame and "fiche-" not in f.text_frame.text
              and "numéro" in f.text_frame.text]
    assert len(boites) == 2
    assert _debordements(prs) == []
