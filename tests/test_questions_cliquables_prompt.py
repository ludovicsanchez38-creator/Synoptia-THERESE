"""17 octies (0.91) : le chat apprend au modèle le bloc ```questions.

L'interface (lib/questionsTherese.ts) transforme ce bloc en carte à boutons.
Le format montré au modèle doit donc être exactement celui que l'interface lit.
La consigne ne vaut que pour le chat : le prompt par défaut sert aussi à
produire des documents (generate_content, documents.py), où un bloc de
questions finirait dans le fichier sans carte pour le lire.
"""
import json
import re
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import llm, user_profile
from app.services.modeles_catalogue import CATALOGUE
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent
from app.services.user_profile import UserProfile

from tests.test_p159_contexte_transmis import _fil

BLOC = llm.LLMService.QUESTIONS_BLOCK


def test_export_des_questions_de_camille_avec_accolade_en_trop():
    from app.services.questions_cliquables import questions_en_texte

    contenu = (
        'Quelques précisions.\n```questions\n'
        '{"questions": [{"intitule":"Quel format ?", "choix":["Word","Excel"}]}, {"intitule":"Quel titre ?"}]}\n```'
    )
    assert questions_en_texte(contenu) == 'Quelques précisions.\n\n- Quel format ? (Word, Excel)\n- Quel titre ?'


def test_export_des_questions_preserve_les_libelles_et_les_autres_blocs_invalides():
    from app.services.questions_cliquables import questions_en_texte

    choix = ['Avec "titre"', 'Valeur }] et virgule, ici']
    contenu = '```questions\n' + json.dumps([{'intitule': 'Forme', 'choix': choix}]) + '\n```'
    assert questions_en_texte(contenu) == '- Forme (Avec "titre", Valeur }] et virgule, ici)'
    invalide = '```questions\n[{"intitule":"Forme", "choix":["Word"}]}, {}]\n```'
    assert questions_en_texte(invalide) == invalide


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(llm, 'load_therese_md', lambda: '')
    return llm.LLMService(LLMConfig(LLMProvider.MISTRAL, CATALOGUE['mistral'].modeles[0]))


@pytest.mark.parametrize('avec_profil', [False, True])
def test_le_prompt_par_defaut_ne_porte_pas_le_bloc(service, monkeypatch, avec_profil):
    profil = UserProfile(name='Camille Fictive', context='Plomberie fictive.') if avec_profil else None
    monkeypatch.setattr(user_profile, 'get_cached_profile', lambda: profil)
    prompt = service._get_system_prompt_with_identity()
    assert BLOC not in prompt
    avec = llm.LLMService.avec_questions_cliquables(prompt)
    # Avant la date : le bloc reste dans le préfixe stable (cache Anthropic).
    assert avec.index(BLOC) < avec.index('## Date et heure actuelles')
    assert llm.LLMService.avec_questions_cliquables(avec) == avec
    assert llm.LLMService.avec_questions_cliquables(None) is None


def test_l_exemple_du_bloc_est_au_format_lu_par_l_interface():
    trouve = re.search(r'```questions[^\S\n]*\n([\s\S]*?)\n?```', BLOC)
    assert trouve, 'le bloc doit montrer un exemple ```questions'
    questions = json.loads(trouve.group(1))['questions']
    assert questions and all(isinstance(q['intitule'], str) and q['intitule'] for q in questions)
    assert any(q.get('choix') for q in questions)
    assert any('choix' not in q for q in questions)


@pytest.mark.asyncio
async def test_le_chat_transmet_le_bloc_au_modele(client, db_session, monkeypatch):
    from app.routers import chat

    conv = await _fil(db_session, 1)
    prompts = []

    class Fournisseur:
        async def stream(self, system_prompt, messages, tools, **kwargs):
            prompts.append(system_prompt)
            yield StreamEvent(type='text', content='Quel format ?')
            yield StreamEvent(type='done', stop_reason='end_turn')

    monkeypatch.setattr(llm, '_cle_depuis_environnement', lambda _: None)
    monkeypatch.setattr(llm.LLMService, '_get_system_prompt_with_identity',
                        lambda _: 'Tu es Thérèse.\n\n## Date et heure actuelles\nlundi')
    monkeypatch.setattr(llm.LLMService, '_resolve_with_circuit_breaker', lambda self: self.config)
    mcp = MagicMock()
    mcp.get_tools_for_llm.return_value = []
    monkeypatch.setattr(chat, 'get_mcp_service', lambda: mcp)
    monkeypatch.setattr(chat, '_extract_entities_background', AsyncMock())
    monkeypatch.setattr(chat, 'web_tools', lambda: [])
    monkeypatch.setattr(llm, '_llm_service', None)
    selection = await client.post('/api/config/llm', json={'provider': 'ollama', 'model': 'modele-factice'})
    assert selection.status_code == 200, selection.text
    llm.get_llm_service()._provider = Fournisseur()
    reponse = await client.post('/api/chat/send', json={
        'conversation_id': conv, 'message': 'Aide-moi à produire un document', 'stream': True,
        'include_memory': False, 'disable_tools': True,
    })
    assert reponse.status_code == 200, reponse.text
    assert len(prompts) == 1, reponse.text
    assert BLOC in prompts[0]


def test_l_export_rend_les_questions_en_texte_lisible():
    """Relance 19h40 : l'export Markdown/Word ne montre jamais le JSON du bloc."""
    from datetime import datetime
    from types import SimpleNamespace

    from app.routers.chat import _conversation_to_markdown

    instant = datetime(2026, 12, 7, 19, 40)
    conversation = SimpleNamespace(title='Document', created_at=instant)
    contenu = ('Il me faut une précision.\n\n```questions\n'
               '[{"intitule": "Quel format ?", "choix": ["Word", "PowerPoint", "Excel"]}, {"intitule": "Quel titre ?"}]\n```')
    messages = [
        SimpleNamespace(role='user', content='Aide-moi à produire un document', created_at=instant, model=None),
        SimpleNamespace(role='assistant', content=contenu, created_at=instant, model='mistral-large'),
        SimpleNamespace(role='assistant', content='```questions\n{pas du json}\n```', created_at=instant, model=None),
    ]
    markdown = _conversation_to_markdown(conversation, messages)
    assert '"intitule"' not in markdown
    assert 'Il me faut une précision.\n\n- Quel format ? (Word, PowerPoint, Excel)\n- Quel titre ?' in markdown
    # Bloc invalide : rendu tel quel, comme dans la conversation.
    assert '```questions\n{pas du json}\n```' in markdown


def test_export_du_briefing_avec_six_questions_dans_une_balise_json():
    from app.services.questions_cliquables import questions_en_texte

    bilan = 'Décisions et points à préciser\n\n- Emplacement réservé [sources/marche-de-noel.md]'
    questions = [
        {'intitule': 'Quelles fournitures ?', 'choix': ['Liste détaillée', 'Type d’usage']},
        {'intitule': 'Où est l’emplacement réservé ?', 'choix': ['Adresse', 'Nom du lieu']},
        {'intitule': 'Qui sont les participants ?', 'choix': ['Nom, Prénom']},
        {'intitule': 'Qui est le responsable ?', 'choix': ['Nom, Prénom']},
        {'intitule': 'Pour quel événement ?', 'choix': ['Marché de Noël', 'Autre']},
        {'intitule': 'Pour qui sont les fournitures ?', 'choix': ['Interne', 'Externe']},
    ]
    code = '```json\n' + json.dumps({'questions': questions}, ensure_ascii=False) + '\n```'
    lignes = [f"- {q['intitule']} ({', '.join(q['choix'])})" for q in questions]
    assert questions_en_texte(f'{bilan}\n\n{code}') == '\n'.join([bilan, '', *lignes])


def test_export_preserve_les_exemples_json_et_les_donnees_du_briefing():
    from app.services.questions_cliquables import questions_en_texte

    bilan = '- Emplacement réservé [sources/marche-de-noel.md]'
    questions = [{'intitule': 'Quel lieu ?', 'choix': ['Interne', 'Externe']}]

    def bloc(objet):
        return '```json\n' + json.dumps(objet) + '\n```'

    code = bloc({'questions': questions})
    for contenu in (
        code,
        'Voici un exemple JSON.\n\n' + code,
        bilan + '\n\nVoici le code demandé.\n' + code,
        bilan + '\n' + code + '\nSuite du tutoriel',
        bilan + '\n' + code + '\n' + code,
        bilan + '\n' + bloc({'questions': []}),
        bilan + '\n' + bloc(questions),
        bilan + '\n' + bloc({'questions': questions, 'total': 1}),
        bilan + '\n' + bloc({'questions': [{**questions[0], 'exemple': True}]}),
        bilan + '\n' + bloc({'questions': [{'intitule': 'Montant ?', 'choix': [42]}]}),
        bilan + '\n' + code.replace('"Externe"]', '"Externe"}]'),
    ):
        assert questions_en_texte(contenu) == contenu


def test_export_de_la_question_de_jeanne_suivie_d_un_objet_vide():
    from app.services.questions_cliquables import questions_en_texte

    question = {
        'intitule': 'Qui utilisera le résultat ?',
        'choix': ['Moi seule', 'Moi et mon équipe', 'Moi et des partenaires', 'Autre'],
    }
    prefixe = 'Je vous pose mes questions une par une.\n\n'

    def bloc(questions, langue='questions'):
        return prefixe + '```' + langue + '\n' + json.dumps({'questions': questions}) + '\n```'

    assert questions_en_texte(bloc([question, {}])) == (
        prefixe + '- Qui utilisera le résultat ? (Moi seule, Moi et mon équipe, Moi et des partenaires, Autre)'
    )
    for contenu in (
        bloc([{}]), bloc([{}, question]), bloc([question, {}, question]), bloc([question, {}, {}]),
        bloc([question, {'choix': ['Non']}]), bloc([question, []]), bloc([question, None]),
        bloc([question, {}], 'json'), bloc([question] * 6 + [{}]),
    ):
        assert questions_en_texte(contenu) == contenu


def test_export_question_eric_avec_faute_dans_intitule():
    from app.services.questions_cliquables import questions_en_texte

    question = {"intitute": "Quel format ?", "choix": ["PDF", "Word"]}

    def bloc(questions, langue="questions"):
        return "- Source [bilan.md]\n```" + langue + "\n" + json.dumps({"questions": questions}) + "\n```"

    assert questions_en_texte(bloc([question])) == "- Source [bilan.md]\n\n- Quel format ? (PDF, Word)"
    for contenu in (
        bloc([question], "json"), bloc([question, {}]), bloc([question, question]),
        bloc([{**question, "intitule": ""}]), bloc([{**question, "choix": []}]),
        bloc([{**question, "choix": ["PDF", 2]}]), bloc([{**question, "intitute": "Simple exemple"}]),
        bloc([{**question, "autre": "à conserver"}]),
    ):
        assert questions_en_texte(contenu) == contenu


def test_export_questions_de_camille_avec_intitue_systematique():
    from app.services.questions_cliquables import questions_en_texte

    format_ = {"intitue": "Quel format ?", "choix": ["Word", "Excel"]}
    sujet = {"intitue": "Quel sujet ? (contenu, objectif)"}
    titre = {"intitue": "Quel titre ?"}

    def bloc(questions, langue="questions", **autres):
        donnees = json.dumps({"questions": questions, **autres})
        return "- Source [bilan.md]\n```" + langue + "\n" + donnees + "\n```"

    assert questions_en_texte(bloc([format_, sujet, titre])) == (
        "- Source [bilan.md]\n\n- Quel format ? (Word, Excel)\n- Quel sujet ? (contenu, objectif)\n- Quel titre ?"
    )
    for contenu in (
        bloc([format_], "json"), bloc([format_, {}]), bloc([format_, {"intitule": "Titre ?"}]),
        bloc([format_], commentaire="À conserver"), bloc([{**format_, "autre": "À conserver"}]),
        bloc([{**format_, "choix": ["Word", "Word"]}]), bloc([{**format_, "choix": "Word"}]),
        bloc([{**format_, "choix": []}]), bloc([{**format_, "choix": ["Word", 2]}]),
        bloc([{"intitue": "Simple exemple"}]), bloc([{"intitue": 12}]),
        bloc([format_]).replace('"Excel"]', '"Excel"}]'),
    ):
        assert questions_en_texte(contenu) == contenu


def test_export_question_jeanne_avec_virgule_finale():
    from app.services.questions_cliquables import questions_en_texte

    intitule = "Qui utilisera le résultat ?"
    choix = ["Vous seule", "L'équipe (Camille, Inès, Hugo)", "Toute la boutique"]
    question = {"intitule": intitule, "choix": choix}

    def bloc(liste, langue="questions"):
        corps = ", ".join(json.dumps(q, ensure_ascii=False) for q in liste)
        return 'Avant\n\n```' + langue + '\n{"questions": [' + corps + ', ]}\n```\n\nAprès'

    assert questions_en_texte(bloc([question])) == f"Avant\n\nAprès\n\n- {intitule} ({', '.join(choix)})"
    special = {"intitule": intitule, "choix": ["Garder }, ]} dans le texte", "Autre"]}
    assert "Garder }, ]} dans le texte, Autre" in questions_en_texte(bloc([special]))
    for contenu in (
        bloc([question], "json"), bloc([{"intitute": intitule, "choix": choix}]), bloc([question, {}]),
        bloc([{**question, "autre": "à conserver"}]), bloc([{"intitule": intitule, "choix": ["A", "A"]}]),
        bloc([{"intitule": intitule, "choix": ["A", 42]}]), bloc([question]).replace("}, ]}", "},, ]}"),
        bloc([question]).replace("}, ]}", "}, ]"), bloc([question] * 7),
    ):
        assert questions_en_texte(contenu) == contenu


@pytest.mark.parametrize(
    ("intitule", "choix", "precision"),
    [
        ("Approuvez-vous ce plan ?", ["Oui, créez le fichier Excel", "Je veux modifier le plan", "Changer le format"],
         "Si vous modifiez le plan ou le format, précisez."),
        ("Approuvez-vous ce CLAUDE.md ?", ["Oui, il est bon", "Je veux le modifier"],
         "Si vous le modifiez, précisez quoi."),
    ],
)
def test_export_question_de_jeanne_et_precision_libre(intitule, choix, precision):
    from app.services.questions_cliquables import questions_en_texte

    accord = {"intitute": intitule, "choix": choix}
    suite = {"intitute": precision}
    prefixe = "Proposition à copier\n\n```markdown\n# Projet\n```\n\n"

    def bloc(liste, langue="questions", **autres):
        return prefixe + "```" + langue + "\n" + json.dumps({"questions": liste, **autres}) + "\n```"

    assert questions_en_texte(bloc([accord, suite])) == (
        f"{prefixe}- {intitule} ({', '.join(choix)})\n- {precision}"
    )
    for contenu in (
        bloc([accord, suite], "json"), bloc([accord, suite], exemple=True),
        bloc([accord, {**suite, "libre": False}]), bloc([accord, {"intitute": "Le plan est validé."}]),
        bloc([accord, {"intitule": precision}]), bloc([suite, accord]), bloc([accord, suite, {}]),
        bloc([{**accord, "choix": ["Oui", 2]}, suite]), bloc([{**accord, "intitute": "Accord reçu."}, suite]),
    ):
        assert questions_en_texte(contenu) == contenu


def test_export_sept_questions_completes_de_camille():
    from app.services.questions_cliquables import questions_en_texte

    questions = [
        {"intitule": "Quel format ?", "choix": ["Word", "Excel"]},
        {"intitule": "Quel titre ?"},
        {"intitule": "Quel contenu ? (points clés, données)"},
        {"intitule": "Pour qui ?", "choix": ["Interne", "Client"]},
        {"intitule": "Quelle longueur ?", "choix": ["Court", "Moyen"]},
        {"intitule": "Quel ton ?", "choix": ["Formel", "Neutre"]},
        {"intitule": "Des éléments obligatoires ? (logo, chiffres)"},
    ]

    def bloc(liste, langue="questions"):
        return "Précisions\n\n```" + langue + "\n" + json.dumps({"questions": liste}) + "\n```"

    contenu = bloc(questions)
    assert questions_en_texte(contenu) == (
        "Précisions\n\n- Quel format ? (Word, Excel)\n- Quel titre ?\n- Quel contenu ? (points clés, données)\n"
        "- Pour qui ? (Interne, Client)\n- Quelle longueur ? (Court, Moyen)\n- Quel ton ? (Formel, Neutre)\n"
        "- Des éléments obligatoires ? (logo, chiffres)"
    )
    for autre in (
        bloc([*questions, {"intitule": "Quand ?"}]), bloc(questions, "json"),
        bloc([*questions[:6], {}]), bloc([{"intitule": "Titre ?", "choix": ["Oui", 1]}, *questions[1:]]),
        bloc([{"intitule": "Titre ?", "note": "à conserver"}, *questions[1:]]),
        contenu.replace("]}\n```", ",]}\n```"),
    ):
        assert questions_en_texte(autre) == autre
