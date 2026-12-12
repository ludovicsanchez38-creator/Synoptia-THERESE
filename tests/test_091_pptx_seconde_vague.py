"""0.91, seconde vague de personas (07/12) sur le PowerPoint après recherche.

Camille (Mistral) : titre repris en diapositive 2, 7 diapositives pour 6,
nom « …en 2026 —_8a875a27.pptx », dernière source sous le bas de la
diapositive. Karim (Synthetic) : titre de couverture sur trois lignes qui
recouvre le sous-titre. Premier essai Synthetic : une « (suite) » d'une ligne
née de la règle des six puces. Contenu de Camille reconstitué depuis sa
carte (capture 37) et son fichier (`data_091_pptx_seconde_vague.json`).

Les débordements se mesurent ici avec les vraies polices du poste (celles
que LibreOffice prend : Inter, et Noto Sans Bold à la place d'Outfit), pas
avec l'estimation du générateur.
"""

import json
import re
import shutil
import subprocess
from functools import cache
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.pptx_generator import PptxSkill
from PIL import ImageFont
from pptx import Presentation

DONNEES = json.loads((Path(__file__).parent / "data_091_pptx_seconde_vague.json").read_text(encoding="utf-8"))
ESSAIS = json.loads((Path(__file__).parent / "data_091_pptx_essais_reels.json").read_text(encoding="utf-8"))
EMU_PAR_PT = 12700


@cache
def _police(nom: str, gras: bool) -> ImageFont.FreeTypeFont:
    if shutil.which("fc-match") is None:
        pytest.skip("fc-match (fontconfig) absent : la mesure du texte de ces tests demande les polices du système")
    motif = f"{nom}:bold" if gras else nom
    chemin = subprocess.run(["fc-match", "-f", "%{file}", motif], capture_output=True, text=True).stdout
    return ImageFont.truetype(chemin, 100)


def _hauteur_mesuree_pt(forme) -> float:
    """Hauteur du texte d'une zone, mots coupés à la largeur réelle."""
    cadre = forme.text_frame
    largeur = (forme.width - cadre.margin_left - cadre.margin_right) / EMU_PAR_PT
    total = (cadre.margin_top + cadre.margin_bottom) / EMU_PAR_PT
    for p in cadre.paragraphs:
        taille = p.font.size.pt if p.font.size else 18.0
        police = _police(p.font.name or "Inter", bool(p.font.bold))
        ascent, descent = police.getmetrics()
        hauteur_ligne = (ascent + descent) / 100 * taille
        lignes, courante = 1, ""
        for mot in "".join(r.text for r in p.runs).split(" "):
            essai = f"{courante} {mot}" if courante else mot
            if police.getlength(essai) / 100 * taille > largeur and courante:
                lignes, courante = lignes + 1, mot
            else:
                courante = essai
        total += lignes * hauteur_ligne + (p.space_before.pt if p.space_before else 0)
    return total


def _aucun_debordement(prs) -> list[str]:
    defauts = []
    for rang, slide in enumerate(prs.slides, start=1):
        for forme in slide.shapes:
            if not forme.has_text_frame or not forme.text_frame.text.strip():
                continue
            mesure = _hauteur_mesuree_pt(forme)
            if mesure > forme.height / EMU_PAR_PT + 1:
                defauts.append(f"diapositive {rang}, « {forme.text_frame.text[:40]} » : {mesure:.0f} pt pour {forme.height / EMU_PAR_PT:.0f}")
            if forme.top + forme.height > prs.slide_height:
                defauts.append(f"diapositive {rang} : zone sous le bas")
    return defauts


async def _fichier(tmp_path: Path, title: str, content: str):
    result = await PptxSkill(output_dir=tmp_path).execute(SkillParams(title=title, content=content))
    return result, Presentation(str(result.file_path))


def _titres(prs) -> list[str]:
    return [next(f.text_frame.text for f in s.shapes if f.has_text_frame) for s in prs.slides]


@pytest.mark.asyncio
async def test_camille_le_titre_une_seule_fois_six_diapositives(tmp_path: Path):
    _, prs = await _fichier(tmp_path, **DONNEES["camille"])
    titres = _titres(prs)
    assert len(prs.slides) == 6, titres
    assert not any(t == "Aides nationales à l'embauche d'un apprenti en 2026" for t in titres[1:]), titres
    couverture = " ".join(f.text_frame.text for f in prs.slides[0].shapes if f.has_text_frame)
    assert "Synthèse pour la réunion de direction" in couverture


@pytest.mark.asyncio
async def test_camille_aucune_zone_ne_deborde_et_les_sources_sont_des_liens(tmp_path: Path):
    _, prs = await _fichier(tmp_path, **DONNEES["camille"])
    assert _aucun_debordement(prs) == []
    sources = [s for s in prs.slides if _titres(prs)[list(prs.slides).index(s)].startswith("Sources")]
    liens = {r.hyperlink.address for s in sources for f in s.shapes if f.has_text_frame
             for p in f.text_frame.paragraphs for r in p.runs if r.hyperlink.address}
    assert len(liens) == 9, liens


@pytest.mark.asyncio
async def test_vingt_cinq_sources_ne_debordent_jamais(tmp_path: Path):
    sources = "\n".join(
        f"- Ministère numéro {i} — Une page officielle au titre assez long pour passer sur deux lignes "
        f"de la diapositive des sources : https://www.exemple{i}.gouv.fr/une/adresse/longue/{i}"
        for i in range(25)
    )
    _, prs = await _fichier(tmp_path, "Essai", f"## Contexte\n- Un point\n\n---\n\n## Sources\n{sources}")
    assert _aucun_debordement(prs) == []
    titres = _titres(prs)
    assert sum(t.startswith("Sources") for t in titres) >= 2, titres


@pytest.mark.asyncio
async def test_synthetic_sept_lignes_ne_font_pas_de_suite(tmp_path: Path):
    """Neuf blocs écrits par le modèle : neuf diapositives, aucune « (suite) »."""
    essai = ESSAIS["synthetic"]
    _, prs = await _fichier(tmp_path, essai["title"], essai["content"])
    titres = _titres(prs)
    assert not any("(suite)" in t for t in titres), titres
    assert len(prs.slides) == essai["content"].count("\n---\n") + 1, titres
    assert _aucun_debordement(prs) == []


@pytest.mark.asyncio
async def test_karim_huit_pour_huit_et_couverture_sans_chevauchement(tmp_path: Path):
    sections = "".join(
        f"\n\n---\n\n## Section {i}\n" + "\n".join(f"- Point {j} de la section {i} sur le financement" for j in range(5))
        for i in range(6)
    )
    contenu = (
        "# France 2030 et modernisation des PME industrielles\n## Point d'étape pour le comité de direction\n"
        "Jeudi 10 décembre 2026\nSupport de travail — les montants signalés « à vérifier » doivent être confirmés"
        + sections + "\n\n---\n\n## Sources\n" + "\n".join(f"- [site {i}](https://site{i}.fr/page)" for i in range(7))
    )
    _, prs = await _fichier(tmp_path, "France 2030 et modernisation des PME industrielles - Point au codir", contenu)
    assert len(prs.slides) == 8, _titres(prs)
    assert _aucun_debordement(prs) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("longueur", [20, 40, 64, 80, 100, 120])
async def test_la_couverture_ne_se_chevauche_jamais(tmp_path: Path, longueur: int):
    mots = ["Modernisation", "industrielle", "des", "petites", "entreprises", "françaises", "et", "financement", "public", "de", "l'innovation"]
    titre = ""
    while len(titre) < longueur:
        titre = f"{titre} {mots[len(titre.split()) % len(mots)]}".strip()
    titre = titre[:longueur].rstrip()
    contenu = (f"## {titre}\n*Point d'étape pour le comité de direction*\nJeudi 10 décembre 2026\n"
               "Support de travail, montants à vérifier sur les pages officielles avant diffusion\n\n---\n\n## Suite\n- a\n- b")
    _, prs = await _fichier(tmp_path, titre, contenu)
    zones = sorted((f for f in prs.slides[0].shapes if f.has_text_frame), key=lambda f: f.top)
    assert len(zones) == 3, [f.text_frame.text for f in zones]
    for haut, bas in zip(zones, zones[1:], strict=False):
        assert haut.top + haut.height <= bas.top, (haut.text_frame.text, bas.text_frame.text)
    assert _aucun_debordement(prs) == []


@pytest.mark.parametrize("titre", [
    "Aides nationales à l'embauche d'un apprenti en 2026 — Réunion de direction du jeudi 10 décembre 2026",
    "Aides nationales à l'embauche d'un apprenti en 2026 – Réunion de direction du jeudi 10 décembre",
    "Aides nationales à l'embauche d'un apprenti dans le BTP en 2026 - Réunion de direction",
    "Aides nationales à l'embauche d'un apprenti en l'an 2026 : Réunion de direction du jeudi",
])
def test_le_nom_ne_finit_ni_par_un_tiret_ni_par_une_espace(tmp_path: Path, titre: str):
    nom = PptxSkill(output_dir=tmp_path).get_output_path("8a875a27-0000", titre).name
    assert re.fullmatch(r"[^<>:\"/\\|?*\x00-\x1f]+[^\s\-–—.,;:]_8a875a27\.pptx", nom), nom


def test_le_nom_de_camille(tmp_path: Path):
    nom = PptxSkill(output_dir=tmp_path).get_output_path("8a875a27-0000", DONNEES["camille"]["title"]).name
    assert nom == "Aides nationales à l'embauche d'un apprenti en 2026_8a875a27.pptx"


@pytest.mark.asyncio
async def test_la_phrase_de_fin_donne_le_nombre_du_fichier(tmp_path: Path, monkeypatch):
    from app.services import workspace_tools
    from app.services.skills import registry as registre

    skill = PptxSkill(output_dir=tmp_path)

    async def executer(skill_id, requete, contenu):
        result = await skill.execute(SkillParams(title=requete.title, content=contenu))
        return SimpleNamespace(success=True, file_id=result.file_id, file_name=result.file_name,
                               file_size=result.file_size, download_url="", gabarit_standard=False, error=None)

    faux = SimpleNamespace(output_dir=tmp_path, execute=executer)
    monkeypatch.setattr(registre, "get_skills_registry", lambda: faux, raising=False)
    monkeypatch.setattr("app.services.skills.get_skills_registry", lambda: faux)
    texte = await workspace_tools._generate_document(
        {"format": "pptx", "title": DONNEES["camille"]["title"], "content": DONNEES["camille"]["content"]}, None,
    )
    nombre = len(Presentation(str(next(tmp_path.glob("*.pptx")))).slides)
    assert f"({nombre} diapositives)" in texte, texte
    assert f"({nombre} diapositives)." in workspace_tools.texte_du_document_pour_l_ecran(texte)


@pytest.mark.asyncio
async def test_synthetic_banc_sans_separateurs_le_sous_titre_reste_sur_la_couverture(tmp_path: Path):
    """Arguments réels de la carte (banc Synthetic du 07/12, « 6 diapositives ») :
    « # titre », « ## sous-titre » et trois lignes, sections en « # », aucun
    `---`. Le modèle annonçait une page de titre et six pages ; le fichier en
    comptait huit, le sous-titre faisant une diapositive à lui seul."""
    _, prs = await _fichier(tmp_path, **DONNEES["synthetic_banc"])
    titres = _titres(prs)
    assert len(prs.slides) == 7, titres
    couverture = " ".join(f.text_frame.text for f in prs.slides[0].shapes if f.has_text_frame)
    assert "Ce qu'il faut savoir avant de signer" in couverture
    assert not any(t.startswith("Ce qu'il faut savoir") for t in titres[1:]), titres
    assert "> " not in couverture
    assert not any(t.startswith(">") for d in prs.slides for f in d.shapes if f.has_text_frame
                   for t in (p.text.strip() for p in f.text_frame.paragraphs))
    assert _aucun_debordement(prs) == []


@pytest.mark.asyncio
async def test_la_ligne_de_sources_de_karim_reste_sur_la_couverture(tmp_path: Path):
    """j-tour-079. LibreOffice rogne un lien centré quand la ligne déborde."""
    from pptx.enum.text import PP_ALIGN

    titre = "Choisir en 2026 les aides publiques qui financent la transformation des PME industrielles françaises"
    libelles = [
        "Bpifrance et le plan Industrie",
        "Ministère de l’Économie et France 2030",
        "ADEME et la décarbonation de l’industrie",
    ]
    adresses = [f"https://exemple.fr/sources/financement/{i}/industrie" for i in range(3)]
    sources = " • ".join(f"[{libelle}]({url})" for libelle, url in zip(libelles, adresses, strict=True))
    contenu = (
        f"# {titre}\nPanorama opérationnel et méthode de sélection\n"
        "PME industrielles • France • Situation des sources consultées au 11 décembre 2026\n"
        "Partir du projet industriel et vérifier les conditions avant tout chiffrage.\n"
        f"Sources institutionnelles : {sources}\n\n---\n\n## Préparer son projet\n- Choisir une aide"
    )
    _, prs = await _fichier(tmp_path, titre, contenu)
    assert len(prs.slides) == 2
    sous_titre = prs.slides[0].shapes[1].text_frame
    assert sous_titre.paragraphs[0].alignment == PP_ALIGN.CENTER
    liens = [(r.text, r.hyperlink.address) for p in sous_titre.paragraphs for r in p.runs if r.hyperlink.address]
    assert liens == list(zip(libelles, adresses, strict=True))
    assert _aucun_debordement(prs) == []
    # Les retours entre liens sont explicites, sans couper les noms en deux.
    lignes = [p for p in sous_titre.paragraphs if any(r.hyperlink.address for r in p.runs)]
    assert len(lignes) == 2
    assert all(p.alignment == PP_ALIGN.CENTER for p in lignes)
    assert all(len(p.text) * p.font.size.pt * 0.55 < 12 * 72 for p in lignes)
    assert " ".join(p.text for p in lignes) == "Sources institutionnelles : " + " • ".join(libelles)


@pytest.mark.asyncio
async def test_un_lien_court_reste_centre_et_un_libelle_trop_long_reste_entier(tmp_path: Path):
    from pptx.enum.text import PP_ALIGN

    long = "Présentation de notre méthode " * 5 + "et des résultats"
    adresse = "https://exemple.fr/" + "dossier/" * 24
    contenu = f"# Rapport\n[Présentation]({adresse})\n[{long}]({adresse})\n\n---\n\n## Actions\n- Préparer le budget"
    _, prs = await _fichier(tmp_path, "Rapport", contenu)
    court, large = prs.slides[0].shapes[1].text_frame.paragraphs
    assert court.alignment == PP_ALIGN.CENTER
    assert large.alignment == PP_ALIGN.LEFT
    assert large.text == long
    assert court.runs[0].hyperlink.address == large.runs[0].hyperlink.address == adresse
