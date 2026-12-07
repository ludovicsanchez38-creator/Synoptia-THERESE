"""17 octies (0.91) : le prompt système apprend au modèle le bloc ```questions.

L'interface (lib/questionsTherese.ts) transforme ce bloc en carte à boutons.
Le format montré au modèle doit donc être exactement celui que l'interface lit.
"""
import json
import re

import pytest
from app.services import llm, user_profile
from app.services.modeles_catalogue import CATALOGUE
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.user_profile import UserProfile


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(llm, 'load_therese_md', lambda: '')
    return llm.LLMService(LLMConfig(LLMProvider.MISTRAL, CATALOGUE['mistral'].modeles[0]))


@pytest.mark.parametrize('avec_profil', [False, True])
def test_le_prompt_systeme_enseigne_le_bloc_questions(service, monkeypatch, avec_profil):
    profil = UserProfile(name='Camille Fictive', context='Plomberie fictive.') if avec_profil else None
    monkeypatch.setattr(user_profile, 'get_cached_profile', lambda: profil)
    prompt = service._get_system_prompt_with_identity()
    assert service.QUESTIONS_BLOCK in prompt
    # Avant la date : le bloc reste dans le préfixe stable (cache Anthropic).
    assert prompt.index(service.QUESTIONS_BLOCK) < prompt.index('## Date et heure actuelles')


def test_l_exemple_du_bloc_est_au_format_lu_par_l_interface():
    bloc = llm.LLMService.QUESTIONS_BLOCK
    trouve = re.search(r'```questions[^\S\n]*\n([\s\S]*?)\n?```', bloc)
    assert trouve, 'le bloc doit montrer un exemple ```questions'
    donnees = json.loads(trouve.group(1))
    questions = donnees['questions']
    assert questions and all(isinstance(q['intitule'], str) and q['intitule'] for q in questions)
    assert any(q.get('choix') for q in questions)
    assert any('choix' not in q for q in questions)
