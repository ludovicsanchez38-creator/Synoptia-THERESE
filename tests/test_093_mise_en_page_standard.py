"""0.93 (décision de Ludo du 22/12) : « certaines options avancées peuvent manquer » ne se dit que si c'est vrai.

La phrase s'affichait sous chaque document, bon ou non : on finissait par douter d'un fichier complet.
"""

import json
from unittest.mock import AsyncMock, patch

import pytest
from app.services.skills import code_executor
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.pptx_generator import PptxSkill
from app.services.skills.xlsx_generator import XlsxSkill

TEXTE = "# Devis de nettoyage\n\nPassage chaque mardi, vitres comprises, produits fournis par nos soins."
TABLEAU = "| Produit | Ventes |\n|---|---|\n| Stylo | 120 |\n| Cahier | 80 |\n"
DIAPOS = "# Garage\n\n## Le bilan\n\n- Un chiffre en hausse\n- Deux embauches\n\n## La suite\n\n- Un second pont élévateur\n"
CODE = "```python\nfrom docx import Document\nd = Document()\nd.add_paragraph('Bonjour')\nd.save(output_path)\n```\n\n"


@pytest.mark.asyncio
@pytest.mark.parametrize(("genre", "contenu"), [(DocxSkill, TEXTE), (XlsxSkill, TABLEAU), (PptxSkill, DIAPOS)])
async def test_un_document_complet_n_annonce_rien_de_manquant(tmp_path, genre, contenu):
    resultat = await genre(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    assert resultat.gabarit_standard is True and resultat.avertissement is None
    assert resultat.rien_ne_manque is True


@pytest.mark.asyncio
async def test_un_code_ecarte_laisse_la_phrase(tmp_path, monkeypatch):
    async def echec(*_a, **_k):
        raise code_executor.CodeExecutionError("Timeout")

    monkeypatch.setattr(code_executor, "execute_sandboxed", echec)
    resultat = await DocxSkill(tmp_path).execute(SkillParams(title="Essai", content=CODE + TEXTE))
    assert resultat.gabarit_standard is True and resultat.rien_ne_manque is False


@pytest.mark.asyncio
async def test_une_reserve_laisse_la_phrase(tmp_path):
    """Un graphique demandé, et rien à y mettre."""
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(
        title="Essai", content="| Produit | Couleur |\n|---|---|\n| Stylo | bleu |\n", metadata={"_graphiques_demandes": True}))
    assert resultat.avertissement
    assert resultat.gabarit_standard is True and resultat.rien_ne_manque is False


@pytest.mark.asyncio
async def test_l_ecran_recoit_l_information(client, db_session):
    from app.models.entities import Conversation
    from app.routers.chat import _do_stream_response
    from app.services.skills import close_skills, init_skills

    from tests.test_chat_skill_file_stream import _FakeLLM

    db_session.add(Conversation(id="conv-standard", title="essai"))
    await db_session.commit()
    await init_skills()
    try:
        with patch("app.routers.chat.get_llm_service", return_value=_FakeLLM()), \
             patch("app.routers.chat._get_memory_context", AsyncMock(return_value="")):
            flux = "".join([morceau async for morceau in _do_stream_response(
                "conv-standard", "crée-moi un document word de test", db_session, skill_id="docx-pro", disable_tools=True)])
    finally:
        await close_skills()
    evenements = [json.loads(b[6:]) for b in flux.split("\n\n") if b.startswith("data: ")]
    fichier = next(e for e in evenements if e["type"] == "skill_file")["skill_file"]
    assert fichier["gabarit_standard"] is True and fichier["rien_ne_manque"] is True
