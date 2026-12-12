"""R2-3 : HTTP/SSE et vrai service LLM, fournisseur intégralement factice."""
import json
from copy import deepcopy
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.models.entities import Message
from app.services import llm
from app.services.providers.base import LLMProvider, StreamEvent, ToolCall
from sqlmodel import select

from tests.test_p159_contexte_transmis import _evenements


@pytest.fixture
def fournisseur(monkeypatch):
    from app.routers import chat
    from app.services.memory_card_tools import MEMORY_CARD_TOOL
    captures = []
    actions = []

    class Factice:
        async def stream(self, system_prompt, messages, tools=None, **kwargs):
            captures.append(deepcopy({'system': system_prompt, 'messages': messages, 'tools': tools}))
            if actions:
                action = actions.pop(0)
                yield StreamEvent(type='tool_call', tool_call=ToolCall(id='appel-factice', name='upsert_memory_card', arguments=action))
                yield StreamEvent(type='done', stop_reason='tool_calls')
            else:
                yield StreamEvent(type='text', content='Réponse factice.')
                yield StreamEvent(type='done', stop_reason='end_turn')

        async def continue_with_tool_results(self, *args, **kwargs):
            captures.append({'resultats': deepcopy(args[4])})
            yield StreamEvent(type='text', content='Réponse après outil.')
            yield StreamEvent(type='done', stop_reason='end_turn')

    service = llm.LLMService(llm.LLMConfig(LLMProvider.OLLAMA, 'modele-factice', context_window=128000))
    service._provider = Factice()
    monkeypatch.setattr(llm, '_llm_service', service)
    monkeypatch.setattr(llm.LLMService, '_resolve_with_circuit_breaker', lambda self: self.config)
    mcp = MagicMock()
    mcp.get_tools_for_llm.return_value = []
    monkeypatch.setattr(chat, 'get_mcp_service', lambda: mcp)
    monkeypatch.setattr(chat, '_extract_entities_background', AsyncMock())
    monkeypatch.setattr(chat, 'web_tools', lambda: [])
    monkeypatch.setattr(chat, 'MEMORY_TOOLS', [MEMORY_CARD_TOOL])
    return service, actions, captures


def action(**kwargs):
    return {'kind': 'preference', 'subject': 'rédaction', 'title': 'Rédaction',
            'content': 'Préfère des phrases courtes.'} | kwargs


@pytest.mark.asyncio
async def test_outil_autonome_recu_durable_identifiants(client, db_session, fournisseur):
    from app.services.memory_cards import lister
    from app.services.tool_confirmations import requires_confirmation
    assert not requires_confirmation('upsert_memory_card')
    assert requires_confirmation('serveur__upsert_memory_card')
    assert requires_confirmation('create_contact')
    fournisseur[1].append(action())
    rep = await client.post('/api/chat/send', json={'message': 'Préfère des phrases courtes.', 'stream': True})
    evenements = _evenements(rep.text)
    assert not any(e['type'] == 'confirmation_required' for e in evenements)
    recu = next(e['receipt'] for e in evenements if e['type'] == 'memory_receipt')
    assert set(recu) == {'id', 'version', 'operation'}
    assert (await lister())['items'][0]['id'] == recu['id']
    messages = (await db_session.execute(select(Message))).scalars().all()
    metadata = [json.loads(m.extra_data) for m in messages if m.extra_data]
    assert any(recu in d.get('memory_receipts', []) for d in metadata)
    assert 'Préfère des phrases courtes.' not in json.dumps(metadata, ensure_ascii=False)


@pytest.mark.asyncio
@pytest.mark.parametrize('message', ['Mon mot de passe est Factice!2026', 'Ma clé API est sk-test-factice123456', 'Il souffre de diabète'])
async def test_source_sensible_ne_devient_pas_fiche(client, db_session, fournisseur, message):
    from app.services.memory_cards import lister
    fournisseur[1].append(action(content=message))
    rep = await client.post('/api/chat/send', json={'message': message, 'stream': True})
    evenements = _evenements(rep.text)
    assert not (await lister())['items']
    assert not any(e['type'] == 'memory_receipt' for e in evenements)
    assert any('donnée sensible' in e.get('content', '') for e in evenements)


@pytest.mark.asyncio
async def test_memoire_desactivee_refus_visible(client, db_session, fournisseur):
    from app.services.memory_cards import lister
    fournisseur[1].append(action())
    rep = await client.post('/api/chat/send', json={'message': 'Préfère des phrases courtes.', 'stream': True, 'include_memory': False})
    assert not (await lister())['items']
    assert any('mémoire est désactivée' in e.get('content', '') for e in _evenements(rep.text))
    assert not any(e['type'] == 'memory_receipt' for e in _evenements(rep.text))


@pytest.mark.asyncio
async def test_le_recu_d_une_regle_de_briefing_ne_promet_pas_son_application(client, db_session, fournisseur):
    contenu = "mets toujours les questions à trancher en premier, avant les décisions confirmées."
    fournisseur[1].append(action(subject="briefings", title="Règle pour mes briefings", content=contenu))
    reponse = await client.post("/api/chat/send", json={
        "message": f"Retiens cette règle pour mes briefings : {contenu}", "stream": True,
    })
    assert reponse.status_code == 200
    assert any(e["type"] == "memory_receipt" for e in _evenements(reponse.text))
    texte_affiche = "".join(e["content"] for e in _evenements(reponse.text) if e["type"] == "text")
    assert texte_affiche.count("sans utiliser les fiches mémoire") == 1
    message = (await db_session.execute(select(Message).where(Message.role == "assistant"))).scalars().one()
    assert message.content == texte_affiche
    premiere_requete, suite = fournisseur[2]
    outils = premiere_requete["tools"]
    outil = next(o["function"] for o in outils if o["function"]["name"] == "upsert_memory_card")
    assert "Ne promets pas" in outil["description"]
    resultat = json.loads(suite["resultats"][0].result)
    assert resultat["receipt"]["operation"]
    assert "Analyser le dossier du projet" in resultat["usage"]
    assert "sans utiliser les fiches mémoire" in resultat["usage"]


@pytest.mark.asyncio
async def test_le_recu_donne_une_confirmation_sans_engagement_sur_le_prochain_briefing(
    client, db_session, fournisseur, monkeypatch,
):

    contenu = "mets toujours les questions à trancher en premier, avant les décisions confirmées."
    fournisseur[1].append(action(subject="briefings", title="Règle pour mes briefings", content=contenu))

    async def suite(*args, **kwargs):
        [retour] = args[4]
        recu = json.loads(retour.result)
        assert recu["receipt"]["operation"]
        yield StreamEvent(type="text", content=recu.get(
            "confirmation", "Préférence enregistrée. Je commencerai toujours par les questions à trancher.",
        ))
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(fournisseur[0]._provider, "continue_with_tool_results", suite)
    reponse = await client.post("/api/chat/send", json={
        "message": f"Retiens cette règle pour mes briefings : {contenu}", "stream": True,
    })
    assert reponse.status_code == 200
    evenements = _evenements(reponse.text)
    assert sum(e["type"] == "memory_receipt" for e in evenements) == 1
    assert not any(e["type"] == "confirmation_required" for e in evenements)
    texte = "".join(e["content"] for e in evenements if e["type"] == "text")
    message = (await db_session.execute(select(Message).where(Message.role == "assistant"))).scalars().one()
    assert texte == message.content
    assert texte.splitlines()[0] == "La fiche est enregistrée dans Mémoire."
    assert texte.count("sans utiliser les fiches mémoire") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("suite_demandee", [
    ".", ". Donne-moi aussi un exemple.", " et donne-moi un exemple.", ", donne-moi un exemple.",
])
@pytest.mark.parametrize("apres_refus", [False, True])
async def test_la_regle_du_projet_seule_se_termine_sur_le_recu(
    client, db_session, fournisseur, suite_demandee, apres_refus, monkeypatch,
):
    projet = (await client.post("/api/memory/projects", json={"name": "Marché de Noël"})).json()["id"]
    fil = (await client.post("/api/chat/conversations", json={"title": "Briefings"})).json()["id"]
    liaison = await client.patch(f"/api/chat/conversations/{fil}/project", json={"project_id": projet})
    assert liaison.status_code == 200
    contenu = "mets toujours les questions à trancher en premier, avant les décisions confirmées"
    fiche = action(subject="briefings", title="Règle pour mes briefings", content=contenu)
    if apres_refus:
        fournisseur[1].append(fiche | {"champ_inconnu": 1})
        suite = fournisseur[0]._provider.continue_with_tool_results

        async def corriger(*args, **kwargs):
            if args[4][0].is_error:
                fournisseur[2].append({"refus": True})
                yield StreamEvent(type="tool_call", tool_call=ToolCall(
                    id="seconde-tentative", name="upsert_memory_card", arguments=fiche,
                ))
                yield StreamEvent(type="done", stop_reason="tool_calls")
            else:
                async for evenement in suite(*args, **kwargs):
                    yield evenement

        monkeypatch.setattr(fournisseur[0]._provider, "continue_with_tool_results", corriger)
    else:
        fournisseur[1].append(fiche)
    reponse = await client.post("/api/chat/send", json={
        "message": f"Retiens cette règle pour mes briefings : {contenu}{suite_demandee}",
        "conversation_id": fil, "stream": True,
    })
    assert reponse.status_code == 200
    evenements = _evenements(reponse.text)
    assert sum(e["type"] == "memory_receipt" for e in evenements) == 1
    assert not any(e["type"] == "confirmation_required" for e in evenements)
    texte = "".join(e["content"] for e in evenements if e["type"] == "text")
    message = (await db_session.execute(select(Message).where(Message.role == "assistant"))).scalars().one()
    assert texte == message.content
    if suite_demandee != ".":
        assert len(fournisseur[2]) == 2 + int(apres_refus)
        assert "Réponse après outil." in texte
    else:
        assert len(fournisseur[2]) == 1 + int(apres_refus)
        assert texte.startswith("La fiche est enregistrée dans Mémoire.")
    assert texte.count("sans utiliser les fiches mémoire") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("cas", [
    "reformulation", "raison-ajoutee", "deux-demandes", "autre-type", "modification", "sensible", "sans-memoire",
])
async def test_la_regle_de_projet_explicite_garde_les_mots_de_la_personne(client, db_session, fournisseur, cas):
    from app.models.entities import MemoryCard

    projet = (await client.post("/api/memory/projects", json={"name": "Marché de Noël"})).json()["id"]
    fil = (await client.post("/api/chat/conversations", json={"title": "Briefings"})).json()["id"]
    liaison = await client.patch(f"/api/chat/conversations/{fil}/project", json={"project_id": projet})
    assert liaison.status_code == 200
    regle = "mets toujours les questions à trancher en premier, avant les décisions confirmées."
    if cas == "sensible":
        regle = "mentionne que Paul souffre de diabète."
    demande = f"Retiens cette règle pour mes briefings : {regle}"
    if cas == "deux-demandes":
        demande += " Donne-moi aussi un exemple."
    brouillon = action(subject="briefings", title="Règle de briefing", content="Commencer par les arbitrages.")
    if cas == "raison-ajoutee":
        brouillon.update(content=regle, reason="Pour faciliter les réunions du mercredi.")
    elif cas == "autre-type":
        brouillon.update(kind="fait")
    elif cas == "modification":
        brouillon.update(id="fiche-inexistante", version=1)
    fournisseur[1].append(brouillon)
    reponse = await client.post("/api/chat/send", json={
        "message": demande, "conversation_id": fil, "stream": True, "include_memory": cas != "sans-memoire",
    })
    assert reponse.status_code == 200
    evenements = _evenements(reponse.text)
    recus = [e["receipt"] for e in evenements if e["type"] == "memory_receipt"]
    fiches = (await db_session.execute(select(MemoryCard))).scalars().all()
    if cas in ("reformulation", "raison-ajoutee"):
        assert len(recus) == len(fiches) == 1
        [fiche] = fiches
        assert fiche.id == recus[0]["id"]
        assert (fiche.scope, fiche.scope_id) == ("project", projet)
        assert fiche.content == regle and not fiche.reason
        assert len(fournisseur[2]) == 1
        assert not any(e["type"] == "confirmation_required" for e in evenements)
    else:
        assert not recus and not fiches


@pytest.mark.asyncio
@pytest.mark.parametrize("choix", [
    "Oui, enregistre ces consignes dans le projet existant « Mon premier projet ». Ne crée pas de nouveau projet.",
    "Enregistre les consignes dans la mémoire du projet.",
])
@pytest.mark.parametrize("copie", [False, True], ids=["texte-ajoute", "copie"])
async def test_un_fil_general_ne_cree_pas_de_fiche_generale_pour_un_projet(client, db_session, fournisseur, choix, copie):
    from app.models.entities import MemoryCard

    projet = (await client.post("/api/memory/projects", json={"name": "Mon premier projet"})).json()
    fil = (await client.post("/api/chat/conversations", json={"title": "Général"})).json()["id"]
    fournisseur[1].append(action(
        title="Consignes AGENTS.md de « Mon premier projet »",
        content=choix if copie else "Préparer le stand à partir des trois notes.",
    ))
    reponse = await client.post("/api/chat/send", json={
        "message": choix, "conversation_id": fil, "stream": True, "include_memory": True,
    })
    assert reponse.status_code == 200
    fiches = (await db_session.execute(select(MemoryCard))).scalars().all()
    assert [(fiche.scope, fiche.title) for fiche in fiches] == []
    evenements = _evenements(reponse.text)
    assert not any(e["type"] in ("memory_receipt", "confirmation_required") for e in evenements)
    texte = "".join(e["content"] for e in evenements if e["type"] == "text")
    assert "fiche d’un projet" in texte and "restent dans cette conversation" in texte
    assert not fournisseur[2]
    assert (await client.get(f"/api/memory/projects/{projet['id']}")).json() == projet
