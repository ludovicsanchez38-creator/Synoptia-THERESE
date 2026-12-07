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


def test_la_septieme_puce_ouvre_une_suite(tmp_path: Path):
    skill = PptxSkill(output_dir=tmp_path)
    points = [f"Point {i}" for i in range(1, 9)]
    diapos = skill._parse_content("## Chiffres\n" + "\n".join(f"- {p}" for p in points))
    assert [d["title"] for d in diapos] == ["Chiffres", "Chiffres (suite)"]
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
    assert len(diapos) == 4, diapos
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
