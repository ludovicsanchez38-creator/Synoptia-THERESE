"""0.93 : ce que la personne demande suit le document jusqu'au fichier.

Le style et le nombre de diapositives se lisent dans ses messages, jamais dans
ce que le modèle écrit sous une clé interne. Un compte qui n'y est pas ne
retire jamais la carte : le gabarit l'ajuste.
"""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from app.models.entities import Conversation
from app.routers.chat import _do_stream_response
from app.services.context import ContextWindow
from app.services.providers.base import Message, StreamEvent
from app.services.skills.demande_de_document import poser_la_demande
from app.services.skills.guides_de_format import (
    GUIDE_EXCEL,
    GUIDE_POWERPOINT,
    GUIDE_WORD,
    guide_pour,
)
from app.services.tool_confirmations import refus_de_document

DEMANDE = "Fais un PowerPoint de 3 diapositives sur le garage, fond blanc, accent terracotta"
DEUX = "## Garage\n\n---\n\n## Bilan\n- Une bonne année\n- Merci"
TROIS = DEUX + "\n\n---\n\n## Cap\n- Une embauche\n- Zéro retour"


def test_les_cles_internes_sont_celles_du_moteur():
    arguments = {"format": "pptx", "content": "x", "_style_demande": {"fond": "000000"}, "_nb_diapositives": 40}
    poser_la_demande(arguments, ["un powerpoint sur le garage"])
    assert "_style_demande" not in arguments and "_nb_diapositives" not in arguments
    poser_la_demande(arguments, [DEMANDE])
    assert arguments["_style_demande"] == {"fond": "FFFFFF", "accents": ["B8532F"]} and arguments["_nb_diapositives"] == 3


def test_un_excel_ne_recoit_pas_de_nombre_de_diapositives():
    arguments = {"format": "xlsx", "content": "x"}
    poser_la_demande(arguments, ["un excel de 3 diapositives"])
    assert "_nb_diapositives" not in arguments


def test_le_style_du_modele_a_sa_place_dans_l_appel():
    assert refus_de_document({"format": "pptx", "title": "T", "content": "x", "style": "fond blanc"}) is None
    assert refus_de_document({"format": "pptx", "title": "T", "content": "x", "theme": "x"}) is not None


@pytest.mark.parametrize(("messages", "attendu"), [
    (["fais-moi un powerpoint"], [GUIDE_POWERPOINT]),
    (["un tableau Excel de mes ventes"], [GUIDE_EXCEL]),
    (["un courrier Word à mon propriétaire"], [GUIDE_WORD]),
    (["vas-y", "fais-moi 5 diapos"], [GUIDE_POWERPOINT]),
    (["un excel et un word"], [GUIDE_EXCEL, GUIDE_WORD]),
    (["quel temps fait-il ?"], []),
    (["crée la fiche de Paul"], []),
])
def test_le_guide_ne_part_que_pour_le_format_demande(messages, attendu):
    guide = guide_pour(messages)
    assert [g for g in (GUIDE_POWERPOINT, GUIDE_EXCEL, GUIDE_WORD) if g in guide] == attendu
    assert bool(guide) == bool(attendu)


def test_les_guides_ne_citent_aucune_demande_du_banc():
    for guide in (GUIDE_POWERPOINT, GUIDE_EXCEL, GUIDE_WORD):
        assert not any(mot in guide.lower() for mot in ("forcalquier", "boulangerie", "terracotta", "coiffure", "gîte", "banon"))


class _Modele:
    """Appelle l'outil une fois, puis conclut."""

    config = SimpleNamespace(provider=SimpleNamespace(value="mistral"), model="mistral-large-4-0")

    def __init__(self, contenu: str, demande: str = DEMANDE):
        self.contenu, self.consigne, self.demande = contenu, "", demande

    def prepare_context(self, messages, memory_context=None):
        return ContextWindow(messages=[Message(role="user", content=self.demande)], system_prompt="")

    async def stream_response_with_tools(self, context, tools=None):
        self.consigne = context.system_prompt
        yield StreamEvent(type="tool_call", tool_call=SimpleNamespace(
            id="c1", name="generate_document", arguments={"format": "pptx", "title": "Garage", "content": self.contenu}))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def continue_with_tool_results(self, *a, **k):
        yield StreamEvent(type="text", content="Le PowerPoint est prêt à confirmer.")
        yield StreamEvent(type="done", stop_reason="end_turn")


async def _jouer(db_session, modele) -> list[dict]:
    conv = Conversation(id=f"conv-093-{id(modele)}", title="garage")
    db_session.add(conv)
    await db_session.commit()
    brut = ""
    with patch("app.routers.chat.get_llm_service", return_value=modele), \
         patch("app.routers.chat._get_memory_context", AsyncMock(return_value="")):
        async for morceau in _do_stream_response(conv.id, modele.demande, db_session):
            brut += morceau
    evenements = [json.loads(b.strip()[6:]) for b in brut.split("\n\n") if b.strip().startswith("data: ")]
    return [e["confirmation"]["arguments"] for e in evenements if e.get("type") == "confirmation_required"]


@pytest.mark.asyncio
@pytest.mark.parametrize("contenu", [DEUX, TROIS])
async def test_la_carte_porte_la_demande_meme_si_le_compte_n_y_est_pas(db_session, contenu):
    modele = _Modele(contenu)
    cartes = await _jouer(db_session, modele)
    assert len(cartes) == 1 and cartes[0]["content"] == contenu
    assert cartes[0]["_nb_diapositives"] == 3 and cartes[0]["_style_demande"]["fond"] == "FFFFFF"
    assert GUIDE_POWERPOINT in modele.consigne


@pytest.mark.asyncio
async def test_l_accord_produit_le_fichier_demande(db_session, tmp_path):
    from app.services.skills import get_skills_registry, init_skills
    from app.services.workspace_tools import execute_workspace_tool
    from pptx import Presentation

    await init_skills()
    arguments = (await _jouer(db_session, _Modele(DEUX.replace("- Merci", "- Une embauche\n- Merci"))))[0]
    retour = await execute_workspace_tool("generate_document", arguments, db_session)
    assert "(3 diapositives)" in retour, retour
    fichier = max(get_skills_registry().output_dir.glob("Garage_*.pptx"), key=lambda f: f.stat().st_mtime)
    assert {str(s.background.fill.fore_color.rgb) for s in Presentation(str(fichier)).slides} == {"FFFFFF"}


@pytest.mark.asyncio
async def test_une_competence_lancee_directement_lit_aussi_la_demande(tmp_path):
    from app.services.skills import SkillExecuteRequest, get_skills_registry, init_skills
    from pptx import Presentation

    await init_skills()
    reponse = await get_skills_registry().execute("pptx-pro", SkillExecuteRequest(prompt=DEMANDE), TROIS)
    prs = Presentation(str(get_skills_registry().output_dir / reponse.file_name))
    assert len(prs.slides) == 3 and str(prs.slides[0].background.fill.fore_color.rgb) == "FFFFFF"
