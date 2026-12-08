"""0.91, section C (PowerPoint), constats des testeurs du 06/12.

Le PowerPoint de Ludo (« l'élevage des vaches au Brésil ») sortait en trois
diapositives : le titre, une seule diapositive intitulée « Slide » qui
entassait six points et débordait en bas, puis « Merci » ; le contenu riche
(« Slide 2 — Le Brésil, premier troupeau du monde »...) était resté dans la
conversation. Ces tests figent : préfixe « Diapo N » retiré, aucune
diapositive « Slide », puces au-delà de six reportées en « (suite) » au lieu
d'être jetées, diapositive de titre non doublée, trait sous les titres de
deux lignes, texte ajusté sans débordement, fichier construit depuis le plan
que l'utilisateur a vu.
"""

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.pptx_generator import PptxSkill, reprendre_plan_vu
from pptx import Presentation


def _params(titre: str, contenu: str) -> SkillParams:
    return SkillParams(title=titre, content=contenu)


def _textes(prs) -> list[list[str]]:
    return [
        [s.text_frame.text for s in slide.shapes if s.has_text_frame]
        for slide in prs.slides
    ]


# --- Découpage ---------------------------------------------------------------


def test_prefixe_diapo_retire(tmp_path: Path):
    skill = PptxSkill(output_dir=tmp_path)
    diapos = skill._parse_content(
        "## Diapo 3 — Contexte\n- A\n\n---\n\n"
        "## Slide 2 - Offre\n- B\n\n---\n\n"
        "**Diapositive 4 : Prix**\n- C"
    )
    assert [d["title"] for d in diapos] == ["Contexte", "Offre", "Prix"]


def test_une_ligne_slide_n_sans_diese_ouvre_une_diapositive(tmp_path: Path):
    """Mistral écrit « Slide 2 — Titre » en texte simple : c'était un point."""
    skill = PptxSkill(output_dir=tmp_path)
    diapos = skill._parse_content(
        "Slide 2 — Le Brésil, premier troupeau du monde\n"
        "- 230 millions de têtes\n"
        "Slide 3 — Les races\n"
        "- Nelore\n- Gir"
    )
    assert diapos == [
        {"title": "Le Brésil, premier troupeau du monde", "points": ["230 millions de têtes"]},
        {"title": "Les races", "points": ["Nelore", "Gir"]},
    ]


@pytest.mark.asyncio
async def test_aucune_diapositive_intitulee_slide(tmp_path: Path):
    skill = PptxSkill(output_dir=tmp_path)
    contenu = "\n".join(f"- Point numéro {i} sur l'élevage" for i in range(1, 6))
    result = await skill.execute(_params("Élevage au Brésil", contenu))
    titres = [t for diapo in _textes(Presentation(str(result.file_path))) for t in diapo]
    assert "Slide" not in titres, titres


def test_huit_puces_courtes_restent_sur_une_diapositive(tmp_path: Path):
    """Seconde vague (07/12) : la coupe à six puces faisait une « (suite) »
    d'une ligne non annoncée ; seule la hauteur coupe. Aucune puce perdue."""
    skill = PptxSkill(output_dir=tmp_path)
    points = [f"Point {i}" for i in range(1, 9)]
    diapos = skill._parse_content("## Chiffres\n" + "\n".join(f"- {p}" for p in points))
    assert [d["title"] for d in diapos] == ["Chiffres"]
    assert [p for d in diapos for p in d["points"]] == points


@pytest.mark.asyncio
async def test_la_diapositive_de_titre_n_est_pas_doublee(tmp_path: Path):
    skill = PptxSkill(output_dir=tmp_path)
    contenu = (
        "## Élevage au Brésil\n*Panorama 2026*\n\n---\n\n"
        "## Contexte\n- Premier troupeau\n- Exportations\n\n---\n\n"
        "## Enjeux\n- Déforestation\n"
    )
    result = await skill.execute(_params("Élevage au Brésil", contenu))
    diapos = _textes(Presentation(str(result.file_path)))
    assert len(diapos) == 3, diapos  # 0.91 (07/12) : plus de « Merci » ajouté d'office
    assert sum("Élevage au Brésil" in t for d in diapos for t in d) == 1, diapos
    assert any("Panorama 2026" in t for t in diapos[0]), diapos[0]
    assert "Contexte" in diapos[1][0]


# --- Fichier construit depuis le plan vu ---------------------------------------

PLAN_VU = (
    "Voici le plan de la présentation :\n\n"
    "## Slide 1 — L'élevage bovin au Brésil\n*Panorama 2026*\n\n"
    "## Slide 2 — Le Brésil, premier troupeau du monde\n"
    "- Environ 230 millions de têtes de bétail\n"
    "- Premier exportateur mondial de viande bovine\n\n"
    "## Slide 3 — Les races élevées\n"
    "- Nelore, adaptée à la chaleur\n- Gir et Guzerá pour le lait\n\n"
    "## Slide 4 — Les régions d'élevage\n"
    "- Mato Grosso, premier État producteur\n- Goiás et Pará\n\n"
    "## Slide 5 — Les enjeux\n"
    "- Déforestation en Amazonie\n- Traçabilité des troupeaux\n\n"
    "Veux-tu que je génère le fichier PowerPoint ?"
)
CONTENU_MAIGRE = (
    "- 230 millions de têtes de bétail au Brésil\n"
    "- Races Nelore et Gir\n- Mato Grosso premier État\n"
    "- Déforestation en Amazonie"
)


def _args(contenu: str) -> dict:
    return {"format": "pptx", "title": "Élevage bovin au Brésil", "content": contenu}


def test_le_plan_vu_remplace_un_contenu_plus_maigre():
    args = reprendre_plan_vu(_args(CONTENU_MAIGRE), "", [PLAN_VU], "fais le PowerPoint")
    assert "Slide 3 — Les races élevées" in args["content"]
    assert "Gir et Guzerá pour le lait" in args["content"]
    assert "Veux-tu" not in args["content"]


def test_un_contenu_aussi_riche_reste_tel_quel():
    args = reprendre_plan_vu(_args(PLAN_VU.replace("Veux-tu", "")), "", [PLAN_VU], "vas-y")
    assert args["content"] == PLAN_VU.replace("Veux-tu", "")


def test_un_plan_d_un_autre_sujet_n_est_pas_repris():
    autre = PLAN_VU.replace("Brésil", "Japon").replace("bovin", "du riz")
    maigre = "- Tourisme en Islande\n- Aurores boréales\n- Geysers"
    args = reprendre_plan_vu(_args(maigre), "", [autre], "fais un PowerPoint sur l'Islande")
    assert args["content"] == maigre


def test_une_version_courte_demandee_n_est_pas_remplacee():
    args = reprendre_plan_vu(
        _args(CONTENU_MAIGRE), "", [PLAN_VU], "fais-en une version courte en une diapo"
    )
    assert args["content"] == CONTENU_MAIGRE


def test_un_autre_format_n_est_pas_touche():
    args = {"format": "docx", "content": CONTENU_MAIGRE}
    assert reprendre_plan_vu(args, "", [PLAN_VU], "fais le document")["content"] == CONTENU_MAIGRE


def test_au_moins_huit_diapositives_n_est_pas_une_version_courte():
    args = reprendre_plan_vu(
        _args(CONTENU_MAIGRE), "", [PLAN_VU], "fais le PowerPoint, au moins 8 diapositives"
    )
    assert "Les races élevées" in args["content"]


# --- Le chat passe bien le plan vu à la carte de confirmation -----------------


class _Provider:
    value = "mistral"


class _Config:
    provider = _Provider()
    model = "mistral-large"


class _ToolCall:
    def __init__(self, name, arguments):
        self.id = "call-pptx"
        self.name = name
        self.arguments = arguments


class _LLMQuiResume:
    """Le plan riche est dans la conversation ; l'appel d'outil en passe un résumé."""

    config = _Config()

    def prepare_context(self, messages, memory_context=None):
        from app.services.context import ContextWindow
        from app.services.providers.base import Message

        return ContextWindow(messages=[
            Message(role="user", content="Fais-moi un PPT sur l'élevage des vaches au Brésil"),
            Message(role="assistant", content=PLAN_VU),
            Message(role="user", content="Oui, fais le PowerPoint"),
        ], system_prompt="")

    def __init__(self):
        self.tours = 0

    async def stream_response_with_tools(self, context, tools=None):
        from app.services.providers.base import StreamEvent

        self.tours += 1
        if self.tours == 1:
            yield StreamEvent(type="tool_call", tool_call=_ToolCall(
                "generate_document", _args(CONTENU_MAIGRE),
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")
        else:
            yield StreamEvent(type="text", content="Je prépare le PowerPoint.")
            yield StreamEvent(type="done", stop_reason="end_turn")

    async def continue_with_tool_results(self, *a, **k):
        from app.services.providers.base import StreamEvent

        yield StreamEvent(type="text", content="Je prépare le PowerPoint.")
        yield StreamEvent(type="done", stop_reason="end_turn")


@pytest.mark.asyncio
async def test_la_carte_du_powerpoint_porte_le_plan_vu(db_session):
    import json
    from unittest.mock import AsyncMock, patch

    from app.models.entities import Conversation
    from app.routers.chat import _do_stream_response

    conv = Conversation(id="conv-pptx-plan-vu", title="vaches")
    db_session.add(conv)
    await db_session.commit()
    brut = ""
    with patch("app.routers.chat.get_llm_service", return_value=_LLMQuiResume()), \
         patch("app.routers.chat._get_memory_context", AsyncMock(return_value="")), \
         patch("app.routers.chat.WORKSPACE_TOOL_NAMES", {"generate_document"}):
        async for morceau in _do_stream_response(conv.id, "Oui, fais le PowerPoint", db_session):
            brut += morceau
    cartes = [
        json.loads(bloc.strip()[len("data: "):])
        for bloc in brut.split("\n\n")
        if bloc.strip().startswith("data: ")
    ]
    cartes = [c for c in cartes if c.get("type") == "confirmation_required"]
    assert cartes, brut[-800:]
    contenu = cartes[0]["confirmation"]["arguments"]["content"]
    assert "Les races élevées" in contenu and "Mato Grosso" in contenu, contenu


# --- Mise en page : trait sous le titre, texte ajusté ---------------------------

_POUCE = 914400


def _formes_de_contenu(diapo):
    """(boîte de titre, trait, boîte des puces) d'une diapositive de contenu."""
    boites = [f for f in diapo.shapes if f.has_text_frame and f.text_frame.text.strip()]
    trait = next(f for f in diapo.shapes if f.height < 0.1 * _POUCE)
    return boites[0], trait, boites[1]


def _taille(cadre) -> float:
    tailles = [r.font.size.pt for p in cadre.paragraphs for r in p.runs if r.font.size]
    tailles += [p.font.size.pt for p in cadre.paragraphs if p.font.size]
    return max(tailles)


def _hauteur_estimee_pt(cadre, largeur_pt: float) -> float:
    """Estimation indépendante, moins prudente que le générateur :
    chasse moyenne 0,5 em, interligne 1,2, espace avant compté."""
    total = 0.0
    for p in cadre.paragraphs:
        taille = p.font.size.pt
        par_ligne = max(1, int(largeur_pt / (taille * 0.5)))
        total += max(1, -(-len(p.text) // par_ligne)) * taille * 1.2
        total += p.space_before.pt if p.space_before is not None else 0
    return total


@pytest.mark.asyncio
async def test_le_trait_est_sous_le_titre_de_deux_lignes(tmp_path: Path):
    titre = (
        "Le Brésil, premier troupeau du monde et premier exportateur "
        "de viande bovine de la planète"
    )
    skill = PptxSkill(output_dir=tmp_path)
    result = await skill.execute(_params("Élevage", f"## {titre}\n- A\n- B\n\n---\n\n## Suite\n- C"))
    diapo = Presentation(str(result.file_path)).slides[1]
    boite, trait, corps = _formes_de_contenu(diapo)
    assert boite.text_frame.text == titre
    assert boite.text_frame.word_wrap is True
    taille = _taille(boite.text_frame)
    assert boite.height >= 2 * taille * 1.2 * 12700, "la boîte doit loger deux lignes"
    assert trait.top >= boite.top + boite.height, "le trait barre le titre"
    assert corps.top >= trait.top + trait.height


@pytest.mark.asyncio
async def test_un_titre_court_garde_sa_taille_et_son_trait(tmp_path: Path):
    skill = PptxSkill(output_dir=tmp_path)
    result = await skill.execute(_params("Élevage", "## Contexte\n- A\n\n---\n\n## Enjeux\n- B"))
    boite, trait, _ = _formes_de_contenu(Presentation(str(result.file_path)).slides[1])
    assert _taille(boite.text_frame) == 36
    assert trait.top == int(1.4 * _POUCE)
    assert trait.top >= boite.top + boite.height


@pytest.mark.asyncio
async def test_un_texte_long_est_ajuste_sans_deborder(tmp_path: Path):
    points = [
        f"Point {i} : le Mato Grosso, le Goiás et le Pará concentrent l'essentiel "
        "des troupeaux, avec des fermes de plusieurs milliers d'hectares et une "
        "traçabilité encore inégale selon les États"
        for i in range(1, 7)
    ]
    skill = PptxSkill(output_dir=tmp_path)
    contenu = "## Régions\n" + "\n".join(f"- {p}" for p in points) + "\n\n---\n\n## Fin\n- Z"
    result = await skill.execute(_params("Élevage", contenu))
    prs = Presentation(str(result.file_path))
    tout = "\n".join(t for d in _textes(prs) for t in d)
    for point in points:
        assert point in tout, "aucun texte coupé"
    for diapo in list(prs.slides)[1:-1]:
        _, _, corps = _formes_de_contenu(diapo)
        assert corps.top + corps.height <= prs.slide_height
        largeur_pt = (corps.width - corps.text_frame.margin_left - corps.text_frame.margin_right) / 12700
        assert _hauteur_estimee_pt(corps.text_frame, largeur_pt) <= corps.height / 12700, (
            "le texte déborde de sa boîte"
        )
    assert _taille(_formes_de_contenu(prs.slides[1])[2].text_frame) < 24


@pytest.mark.asyncio
async def test_trop_de_texte_pour_une_diapositive_ouvre_une_suite(tmp_path: Path):
    phrase = "Une phrase longue sur l'élevage extensif dans le Cerrado brésilien. " * 5
    # Cinquième vague : six points tiennent à 14 pt resserré ; dix ne tiennent pas.
    points = [f"{i}. {phrase}" for i in range(1, 11)]
    skill = PptxSkill(output_dir=tmp_path)
    contenu = "## Cerrado\n" + "\n".join(f"- {p}" for p in points) + "\n\n---\n\n## Fin\n- Z"
    result = await skill.execute(_params("Élevage", contenu))
    prs = Presentation(str(result.file_path))
    titres = [d[0] for d in _textes(prs)[1:-1]]
    assert titres[0] == "Cerrado" and "Cerrado (suite)" in titres, titres
    tout = "\n".join(t for d in _textes(prs) for t in d)
    assert all(p.strip() in tout for p in points)


# --- Chemin « code » (python-pptx, macOS et Windows) ----------------------------


def test_un_pptx_du_code_perd_son_prefixe_diapo(tmp_path: Path):
    from pptx.util import Inches

    chemin = tmp_path / "code.pptx"
    prs = Presentation()
    for texte in ("Slide 2 — Le Brésil, premier troupeau", "Diapo 3 : Les races", "Slide de fin"):
        diapo = prs.slides.add_slide(prs.slide_layouts[6])
        boite = diapo.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1))
        boite.text_frame.paragraphs[0].add_run().text = texte
    prs.save(str(chemin))

    assert PptxSkill(output_dir=tmp_path).controler_livrable(chemin, du_code=True) == []
    textes = [t for d in _textes(Presentation(str(chemin))) for t in d]
    assert textes == ["Le Brésil, premier troupeau", "Les races", "Slide de fin"]


def test_le_prompt_de_code_pose_le_trait_sous_le_titre():
    prompt = PptxSkill(output_dir=Path("/tmp")).get_system_prompt_addition()
    assert "Inches(1.4)" not in prompt, "le prompt dictait un trait dans la boîte du titre"
    assert "word_wrap" in prompt
    assert "(suite)" in prompt
    assert "Diapo" in prompt and "Diapo" in PptxSkill(output_dir=Path("/tmp")).get_markdown_prompt_addition()


def test_le_plan_ecrit_dans_le_meme_tour_est_repris():
    args = reprendre_plan_vu(_args(CONTENU_MAIGRE), PLAN_VU, [], "fais le PowerPoint")
    assert "Les régions d'élevage" in args["content"]


# --- Relance 19h40 : diapositive « Sources » ----------------------------------

REPONSE_DE_RECHERCHE = PLAN_VU.replace(
    "Veux-tu que je génère le fichier PowerPoint ?",
    "Sources : [IBGE, recensement agricole](https://www.ibge.gov.br/pecuaria) et "
    "[FAO](https://www.fao.org/brasil). Voir aussi https://www.embrapa.br/gado\n\n"
    "Veux-tu que je génère le fichier PowerPoint ?",
)
URLS_VUES = {
    "https://www.ibge.gov.br/pecuaria", "https://www.fao.org/brasil", "https://www.embrapa.br/gado",
}


def _urls(texte: str) -> set[str]:
    import re

    return set(re.findall(r"https?://[^\s)\]]+", texte))


def test_une_diapositive_sources_reprend_les_liens_vus():
    args = reprendre_plan_vu(_args(CONTENU_MAIGRE), "", [REPONSE_DE_RECHERCHE], "fais le PowerPoint")
    contenu = args["content"]
    assert "## Sources" in contenu
    assert _urls(contenu) == URLS_VUES, "toutes les sources vues, aucune inventée"
    avant_sources = contenu.split("## Sources")[0]
    assert "ibge" not in avant_sources, "la ligne « Sources : » ne reste pas en puce"


def test_les_sources_vues_s_ajoutent_aussi_au_contenu_passe():
    riche = PLAN_VU.replace("Veux-tu que je génère le fichier PowerPoint ?", "")
    args = reprendre_plan_vu(_args(riche), "", [REPONSE_DE_RECHERCHE], "vas-y")
    assert args["content"].startswith(riche.strip()[:40])
    assert _urls(args["content"]) == URLS_VUES


def test_pas_de_diapositive_sources_sans_lien_vu():
    args = reprendre_plan_vu(_args(CONTENU_MAIGRE), "", [PLAN_VU], "fais le PowerPoint")
    assert "Sources" not in args["content"]
    assert not _urls(args["content"])


def test_un_lien_absent_de_la_conversation_n_est_jamais_ajoute():
    passe = CONTENU_MAIGRE + "\n- Selon [Wikipédia](https://fr.wikipedia.org/wiki/Brésil)"
    args = reprendre_plan_vu(_args(passe), "", [PLAN_VU], "fais-en une version courte")
    assert "## Sources" not in args["content"]


@pytest.mark.asyncio
async def test_le_powerpoint_finit_par_ses_sources_cliquables(tmp_path: Path):
    args = reprendre_plan_vu(_args(CONTENU_MAIGRE), "", [REPONSE_DE_RECHERCHE], "fais le PowerPoint")
    skill = PptxSkill(output_dir=tmp_path)
    result = await skill.execute(_params(args["title"], args["content"]))
    prs = Presentation(str(result.file_path))
    derniere = list(prs.slides)[-1]  # 0.91 (07/12) : plus de « Merci » après les sources
    boites = [f for f in derniere.shapes if f.has_text_frame and f.text_frame.text.strip()]
    assert boites[0].text_frame.text == "Sources"
    adresses = {
        r.hyperlink.address for p in boites[1].text_frame.paragraphs for r in p.runs if r.hyperlink.address
    }
    assert adresses == URLS_VUES


@pytest.mark.asyncio
async def test_les_liens_sont_lisibles_sur_le_fond_sombre(tmp_path: Path):
    """Rendu du 07/12 : bleu des liens par défaut, illisible sur le fond marine."""
    from app.services.skills.pptx_generator import SYNOPTIA_COLORS

    skill = PptxSkill(output_dir=tmp_path)
    contenu = "## Sources\n- [FAO](https://www.fao.org/brasil)\n\n---\n\n## Fin\n- Z"
    result = await skill.execute(_params("Élevage", contenu))
    diapo = Presentation(str(result.file_path)).slides[1]
    liens = [r for f in diapo.shapes if f.has_text_frame for p in f.text_frame.paragraphs
             for r in p.runs if r.hyperlink.address]
    assert liens and all(r.font.color.rgb == SYNOPTIA_COLORS["accent_cyan"] for r in liens)


@pytest.mark.asyncio
async def test_le_theme_donne_aux_liens_le_cyan_de_la_palette(tmp_path: Path):
    """PowerPoint colore un lien d'après le thème (`a:hlink`), pas le run."""
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    skill = PptxSkill(output_dir=tmp_path)
    result = await skill.execute(_params("Élevage", "## Sources\n- [FAO](https://www.fao.org)\n\n---\n\n## Fin\n- Z"))
    prs = Presentation(str(result.file_path))
    theme = prs.slide_master.part.part_related_by(RT.THEME).blob.decode("utf-8")
    assert '<a:hlink><a:srgbClr val="22D3EE"/></a:hlink>' in theme, theme[:300]
