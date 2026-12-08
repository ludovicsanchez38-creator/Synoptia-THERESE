"""Cinquième vague de personas (08/12/2026), PowerPoint.

Karim (Mistral, essai 1) : 10 diapositives pour 8, deux « (suite) » nées d'un
débordement, « Sources : » seul en bas de la diapositive 4, aucune adresse
cliquable (0 `hlinkClick`). Karim (Kimi, essai 2) : 9 pour 8, « 7. Décisions
attendues… (suite) ». Camille (Kimi) : cinq adresses en clair sous chaque
source, aucune cliquable.

Entrées reconstruites depuis les fichiers des personas (le moteur ne garde pas
l'argument `content`) ; rejouées sur la base `62b7e8bd65`, elles redonnent
exactement les fichiers observés (10, 9 et 6 diapositives, mêmes coupes, 0 lien).
Débordement mesuré avec les vraies polices de la machine, adresses coupées au
caractère comme au rendu.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from functools import cache
from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.pptx_generator import PptxSkill
from PIL import ImageFont
from pptx import Presentation

DONNEES = json.loads(
    (Path(__file__).parent / "data_091_ppt5_cinquieme_vague.json").read_text(encoding="utf-8")
)
EMU_PAR_PT = 12700
REJOINTES = {
    "karim_mistral_1": ("ADEME : études", "Calendrier type 2026"),
    "karim_kimi_2": ("7. Décisions attendues",),
}
MENTION = "Rédigé avec l’IA de THÉRÈSE"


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
        for caractere in mot:  # une adresse plus large que la zone se coupe au caractère
            if police.getlength(courante + caractere) / 100 * taille > largeur and courante:
                lignes, courante = lignes + 1, caractere
            else:
                courante += caractere
    return lignes


def _debordements(prs) -> list[str]:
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


async def _fichier(tmp_path: Path, cle: str):
    cas = DONNEES[cle]
    resultat = await PptxSkill(output_dir=tmp_path).execute(
        SkillParams(title=cas["titre"], content=cas["contenu"])
    )
    return Presentation(str(resultat.file_path))


def _titres(prs) -> list[str]:
    return [next(f.text_frame.text for f in s.shapes if f.has_text_frame) for s in prs.slides]


def _corps(slide) -> list:
    """Paragraphes du corps (hors titre et mention)."""
    formes = [f for f in slide.shapes if f.has_text_frame and f.text_frame.text.strip()]
    return [
        p for f in formes[1:] for p in f.text_frame.paragraphs
        if "".join(r.text for r in p.runs).strip() and f.text_frame.text.strip() != MENTION
    ]


def _liens(prs) -> list[tuple[str, str]]:
    return [
        (r.text.strip(), r.hyperlink.address)
        for s in prs.slides for f in s.shapes if f.has_text_frame
        for p in f.text_frame.paragraphs for r in p.runs if r.hyperlink.address
    ]


def _texte_du_fichier(prs) -> str:
    return " ".join(
        "".join(r.text for r in p.runs)
        for s in prs.slides for f in s.shapes if f.has_text_frame for p in f.text_frame.paragraphs
    )


def _orphelins(prs) -> list[str]:
    """Diapositives dont le corps finit par un libellé « … : »."""
    sortie = []
    for rang, slide in enumerate(list(prs.slides)[1:], start=2):
        corps = _corps(slide)
        if len(corps) > 1 and "".join(r.text for r in corps[-1].runs).strip().endswith(":"):
            sortie.append(f"diapositive {rang}")
    return sortie


# --- 3. Les « (suite) » qui tiennent sur une diapositive lisible --------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("cle", ["karim_mistral_1", "karim_kimi_2"])
async def test_huit_diapositives_pour_huit_sans_suite(tmp_path: Path, cle: str):
    prs = await _fichier(tmp_path, cle)
    titres = _titres(prs)
    assert [t for t in titres if t.endswith("(suite)")] == []
    assert len(titres) == 8, titres
    # Les diapositives qui étaient coupées en « (suite) » tiennent sans déborder.
    rejointes = [rang for rang, titre in enumerate(titres, start=1) if titre.startswith(REJOINTES[cle])]
    assert rejointes
    assert [d for d in _debordements(prs) if int(d.split()[1]) in rejointes] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("cle", ["karim_mistral_1", "karim_kimi_2", "camille_kimi"])
async def test_rien_n_est_coupe_et_tout_reste_lisible(tmp_path: Path, cle: str):
    prs = await _fichier(tmp_path, cle)
    texte = re.sub(r"\s+", " ", _texte_du_fichier(prs)).casefold()
    for ligne in DONNEES[cle]["contenu"].split("\n"):
        ligne = re.sub(r"^[-#*\s]+|\*\*", "", ligne).strip()
        if ligne and ligne != "---" and not ligne.startswith("Diapositive 1"):
            assert re.sub(r"\s+", " ", ligne).casefold() in texte, ligne
    # Limite de taille : 14 pt pour le texte ; 12 pt pour une ligne qui n'est
    # qu'une adresse et pour la diapositive des Sources.
    for titre, slide in list(zip(_titres(prs), prs.slides, strict=True))[1:]:
        for p in _corps(slide):
            texte_p = "".join(r.text for r in p.runs).strip()
            plancher = 12 if re.fullmatch(r"https?://\S+", texte_p) or titre.startswith("Sources") else 14
            assert p.font.size.pt >= plancher, (texte_p[:40], p.font.size.pt)


# --- 2. Un libellé d'introduction suit ce qu'il introduit ---------------------------


@pytest.mark.asyncio
async def test_sources_ne_reste_plus_seul_en_bas(tmp_path: Path):
    prs = await _fichier(tmp_path, "karim_mistral_1")
    assert _orphelins(prs) == []


@pytest.mark.asyncio
async def test_une_coupe_inevitable_emporte_son_libelle(tmp_path: Path):
    """Trop long même à 14 pt resserré : la coupe tombe devant « Sources : »."""
    longue = ("Paragraphe de contenu assez long pour remplir la diapositive, avec des mots "
              "ordinaires et une idée par ligne, comme en écrivent les modèles. ")
    # Quatorze paragraphes : la coupe au milieu tombait juste après « Sources : ».
    points = [f"- {i}. {longue * 2}" for i in range(6)]
    points.append("- Sources :")
    points += [f"- https://www.exemple.fr/page/{i}" for i in range(7)]
    contenu = "# Couverture\n\n---\n\n## Une diapositive trop longue\n\n" + "\n".join(points) + "\n"
    resultat = await PptxSkill(output_dir=tmp_path).execute(SkillParams(title="Couverture", content=contenu))
    prs = Presentation(str(resultat.file_path))
    assert len(prs.slides) == 3
    assert _orphelins(prs) == []
    suite = [s for s in prs.slides if _titres(prs)[list(prs.slides).index(s)].endswith("(suite)")]
    assert any("".join(r.text for r in _corps(s)[0].runs).strip() == "Sources :" for s in suite)
    assert _debordements(prs) == []


# --- 1. Les adresses deviennent des liens -------------------------------------------


@pytest.mark.asyncio
async def test_karim_mistral_chaque_adresse_est_cliquable(tmp_path: Path):
    prs = await _fichier(tmp_path, "karim_mistral_1")
    liens = _liens(prs)
    # 17 adresses dans le corps (une ligne en porte deux) ; celle de la
    # couverture reste du texte (voir test suivant).
    assert len(liens) == 18, liens
    for texte, adresse in liens:
        assert texte == adresse and adresse.startswith("https://"), (texte, adresse)
    assert not any(a.endswith((".", ",", ")", ";")) for _, a in liens)


@pytest.mark.asyncio
async def test_camille_kimi_les_cinq_adresses_des_sources(tmp_path: Path):
    prs = await _fichier(tmp_path, "camille_kimi")
    sources = list(prs.slides)[-1]
    corps = _corps(sources)
    adresses = [r.hyperlink.address for p in corps for r in p.runs if r.hyperlink.address]
    assert "https://entreprendre.service-public.gouv.fr/vosdroits/F23556" in adresses
    assert "https://www.constructys.fr/aides-embauche-alternance-1-jeune-1-solution/" in adresses
    assert len([a for a in adresses if "service-public" not in a or "vosdroits" in a]) == 5
    note = [p for p in corps if "".join(r.text for r in p.runs).strip().startswith("Les montants")]
    assert note and not any(r.hyperlink.address for r in note[0].runs)
    asp = [p for p in corps if "".join(r.text for r in p.runs).strip().startswith("ASP")]
    assert asp and not any(r.hyperlink.address for p in asp for r in p.runs)


@pytest.mark.asyncio
async def test_adresses_sans_https_d_une_liste_de_liens(tmp_path: Path):
    contenu = "\n".join([
        "# Couverture", "", "---", "",
        "## Financer le projet", "",
        "- Le prêt vert finance la transition ; voir economie.gouv.fr pour le détail.",
        "- Sources :",
        "- bpifrance.fr/catalogue-offres/pret-vert",
        "- ademe.fr / Catalogue des aides",
        "- Une phrase qui cite https://www.exemple.fr/page. au milieu.",
        "",
    ])
    resultat = await PptxSkill(output_dir=tmp_path).execute(SkillParams(title="Couverture", content=contenu))
    prs = Presentation(str(resultat.file_path))
    liens = dict((t, a) for t, a in _liens(prs))
    assert liens.get("bpifrance.fr/catalogue-offres/pret-vert") == "https://bpifrance.fr/catalogue-offres/pret-vert"
    assert liens.get("ademe.fr / Catalogue des aides") == "https://ademe.fr"
    assert liens.get("https://www.exemple.fr/page") == "https://www.exemple.fr/page"
    # Une adresse au milieu d'une phrase sans « https:// » reste du texte.
    assert not any("economie.gouv.fr" in a for a in liens.values())
