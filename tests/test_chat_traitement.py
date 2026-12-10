"""Phase 4 du chantier 0.46 - le chat par génération, honnête jusqu'au bout.

Contrats (design V2.1) :
- une ligne ProcessingTask PAR GÉNÉRATION LLM, créée immédiatement,
  `ProcessingTask.id` EST le generation_id, émis dans le SSE ;
- la façade /api/chat/cancel/{conversation_id} (frontend J1b déployé) résout
  la génération active puis passe par le service canonique ;
- sur annulation, le message PARTIEL est persisté (aujourd'hui il disparaît),
  mais aucun effet de skill ni d'outil n'est produit ;
- après les outils, aucune NOUVELLE étape n'est lancée si l'arrêt est demandé.
"""

import json

import pytest
from app.models.processing import EtatTache, ProcessingTask
from sqlmodel import select


def _faux_service(evenements):
    class FauxService:
        config = type(
            "C", (),
            {"provider": type("P", (), {"value": "ollama"})(), "model": "test"},
        )()

        def prepare_context(self, messages, system_prompt=None, memory_context=None):
            return type(
                "Ctx", (),
                {"messages": messages, "system_prompt": system_prompt or ""},
            )()

        async def stream_response_with_tools(self, _context, _tools=None):
            for evenement in evenements():
                yield evenement

    return FauxService()


def _texte(contenu):
    return type("E", (), {"type": "text", "content": contenu, "tool_call": None,
                          "stop_reason": None, "input_tokens": None,
                          "output_tokens": None, "usage_estimated": True})()


def _fin():
    return type("E", (), {"type": "done", "content": "", "tool_call": None,
                          "stop_reason": "stop", "input_tokens": None,
                          "output_tokens": None, "usage_estimated": True})()


async def _generation_de(conversation_id: str) -> ProcessingTask | None:
    from app.models.database import get_session_context

    async with get_session_context() as session:
        resultat = await session.execute(
            select(ProcessingTask).where(
                ProcessingTask.type == "chat",
                ProcessingTask.conversation_id == conversation_id,
            ).order_by(ProcessingTask.created_at.desc())
        )
        return resultat.scalars().first()


class TestLaGenerationEstUnTraitement:
    @pytest.mark.asyncio
    async def test_le_sse_emet_le_generation_id_et_la_ligne_finit_done(
        self, client, monkeypatch
    ):
        from app.routers import chat as chat_router

        monkeypatch.setattr(
            chat_router, "get_llm_service",
            lambda: _faux_service(lambda: [_texte("Bonjour "), _texte("Ludo."), _fin()]),
        )

        reponse = await client.post(
            "/api/chat/send",
            json={"message": "Salut", "stream": True},
        )
        assert reponse.status_code == 200

        evenement = next(
            (json.loads(ligne.removeprefix("data: "))
             for ligne in reponse.text.splitlines()
             if ligne.startswith("data: ") and '"generation"' in ligne),
            None,
        )
        assert evenement is not None, "le SSE doit émettre le generation_id"
        assert evenement["generation_id"]

        from app.services import traitements

        ligne = await traitements.lire(evenement["generation_id"])
        assert ligne is not None
        assert ligne.type == "chat"
        assert ligne.state == EtatTache.DONE

    @pytest.mark.asyncio
    async def test_la_facade_cancel_passe_par_le_service_canonique(
        self, client, monkeypatch
    ):
        """Le frontend J1b envoie un conversation_id : la façade résout la
        génération active et la demande d'arrêt suit le chemin canonique."""
        from app.routers import chat as chat_router
        from app.services import task_registry, traitements

        conversation = "conv-facade"
        chat_router._register_generation(conversation)
        handle = await traitements.creer_traitement(
            type="chat", label="essai", conversation_id=conversation,
        )
        await handle.demarrer()
        await handle.lier_adaptateur(
            task_registry.AnnulationCooperative(
                poser_drapeau=lambda: chat_router._cancel_generation(conversation)
            )
        )

        reponse = await client.post(f"/api/chat/cancel/{conversation}")

        assert reponse.status_code == 200
        assert reponse.json()["cancelled"] is True
        assert chat_router._is_cancelled(conversation) is True, (
            "le drapeau historique doit être posé via l'adaptateur"
        )
        assert (await traitements.lire(handle.id)).state == EtatTache.CANCEL_REQUESTED

        await handle.terminer(EtatTache.CANCELLED)
        chat_router._unregister_generation(conversation)

    @pytest.mark.asyncio
    async def test_l_annulation_persiste_le_message_partiel(
        self, client, monkeypatch
    ):
        """Aujourd'hui le partiel disparaît au rechargement - contrat V2.1 :
        le texte déjà produit est persisté, les effets (skill, outils) non."""
        from app.models.entities import Message
        from app.routers import chat as chat_router

        capture: dict[str, str] = {}

        def evenements():
            yield _texte("Début de réponse ")
            # l'utilisateur clique Arrêter en plein flux
            chat_router._cancel_generation(capture["conversation"])
            yield _texte("suite jamais montrée")
            yield _fin()

        monkeypatch.setattr(
            chat_router, "get_llm_service", lambda: _faux_service(evenements),
        )

        # conversation créée d'avance pour en connaître l'identifiant
        creation = await client.post(
            "/api/chat/conversations", json={"title": "Partiel"},
        )
        conversation = creation.json()["id"]
        capture["conversation"] = conversation

        reponse = await client.post(
            "/api/chat/send",
            json={"message": "Long récit", "stream": True,
                  "conversation_id": conversation},
        )
        assert reponse.status_code == 200
        assert '"cancelled"' in reponse.text

        from app.models.database import get_session_context

        async with get_session_context() as session:
            resultat = await session.execute(
                select(Message).where(
                    Message.conversation_id == conversation,
                    Message.role == "assistant",
                )
            )
            messages = list(resultat.scalars().all())
        assert messages, "le partiel doit survivre au rechargement"
        assert "Début de réponse" in messages[-1].content

        generation = await _generation_de(conversation)
        assert generation is not None
        assert generation.state == EtatTache.CANCELLED


@pytest.mark.asyncio
@pytest.mark.parametrize("arret, attendus", [("premier", []), ("suite", [(100, 20)]), (None, [(220, 25)])])
async def test_le_suivi_compte_les_appels_deja_mesures_lors_d_un_arret(client, monkeypatch, arret, attendus):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.routers import chat as chat_router
    from app.services.context import ContextWindow
    from app.services.providers.base import LLMProvider, StreamEvent, ToolCall

    creation = await client.post("/api/chat/conversations", json={"title": "Arrêt du brouillon"})
    assert creation.status_code == 200, creation.text
    fil = creation.json()["id"]

    class Modele:
        config = SimpleNamespace(provider=LLMProvider.MISTRAL, model="mistral-large-4-0")

        def prepare_context(self, messages, memory_context=None):
            return ContextWindow(messages=messages, system_prompt="", max_tokens=8000)

        async def stream_response_with_tools(self, context, tools=None):
            yield StreamEvent(type="text", content="Voici le début du relevé. ")
            if arret == "premier":
                chat_router._cancel_generation(fil)
                await asyncio.Event().wait()
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="lecture-fictive", name="list_tasks", arguments={},
            ))
            yield StreamEvent(type="done", stop_reason="tool_use", input_tokens=100, output_tokens=20)

        async def continue_with_tool_results(self, *args, **kwargs):
            yield StreamEvent(type="text", content="Résumé en préparation. ")
            if arret == "suite":
                chat_router._cancel_generation(fil)
                await asyncio.Event().wait()
            yield StreamEvent(type="text", content="Fin du relevé.")
            yield StreamEvent(type="done", stop_reason="stop", input_tokens=120, output_tokens=5)

    monkeypatch.setattr(chat_router, "get_llm_service", lambda: Modele())
    monkeypatch.setattr(chat_router, "execute_workspace_tool", AsyncMock(return_value="[]"))
    reponse = await client.post("/api/chat/send", json={
        "message": "Liste mes tâches et fais-moi le relevé.", "stream": True, "conversation_id": fil,
    })
    assert reponse.status_code == 200, reponse.text
    evenements = [json.loads(ligne.removeprefix("data: ")) for ligne in reponse.text.splitlines()
                  if ligne.startswith("data: ")]
    assert ("cancelled" if arret else "done") in [e["type"] for e in evenements], evenements
    historique = chat_router.get_token_tracker().get_usage_history(conversation_id=fil)
    assert [(e["input_tokens"], e["output_tokens"]) for e in historique] == attendus


class TestLAnnulationGagneeAvantLeDemarrage:
    """Passe 2 de revue : AnnuleAvantDemarrage était avalée comme une panne
    de suivi - le producteur travaillait pendant que la ligne disait
    cancelled. Le contrat : ne RIEN produire."""

    @pytest.mark.asyncio
    async def test_le_chat_ne_produit_rien(self, client, monkeypatch):
        from app.routers import chat as chat_router
        from app.services import traitements

        appels = {"produit": False}

        def evenements():
            appels["produit"] = True
            yield _fin()

        monkeypatch.setattr(
            chat_router, "get_llm_service", lambda: _faux_service(evenements),
        )

        class HandleAnnule:
            id = "gen-annulee"

            async def demarrer(self):
                raise traitements.AnnuleAvantDemarrage("annulée avant démarrage")

            async def lier_adaptateur(self, _a):
                raise AssertionError("jamais atteint")

            async def terminer(self, *_a, **_k):
                raise AssertionError("déjà terminale")

        async def creer_annulee(**_k):
            return HandleAnnule()

        monkeypatch.setattr(traitements, "creer_traitement", creer_annulee)

        reponse = await client.post(
            "/api/chat/send", json={"message": "Salut", "stream": True},
        )

        assert reponse.status_code == 200
        assert '"cancelled"' in reponse.text
        assert '"type": "text"' not in reponse.text
        assert appels["produit"] is False, (
            "le fournisseur ne doit JAMAIS être appelé pour une génération "
            "annulée avant son démarrage"
        )

    @pytest.mark.asyncio
    async def test_un_echec_de_liaison_termine_failed_pas_running(
        self, client, monkeypatch
    ):
        """L'échec de lier_adaptateur APRÈS demarrer laissait un running
        fantôme : la ligne doit finir failed, et le chat répondre quand même."""
        from app.routers import chat as chat_router
        from app.services import traitements

        monkeypatch.setattr(
            chat_router, "get_llm_service",
            lambda: _faux_service(lambda: [_texte("Réponse "), _fin()]),
        )

        terminaisons: list[tuple] = []

        class HandleBancal:
            id = "gen-bancale"

            async def demarrer(self):
                return None

            async def lier_adaptateur(self, _a):
                raise RuntimeError("registre en panne")

            async def terminer(self, etat, error=None):
                terminaisons.append((etat, error))

        async def creer_bancale(**_k):
            return HandleBancal()

        monkeypatch.setattr(traitements, "creer_traitement", creer_bancale)

        reponse = await client.post(
            "/api/chat/send", json={"message": "Salut", "stream": True},
        )

        assert reponse.status_code == 200
        assert '"type": "text"' in reponse.text, "le chat répond quand même"
        assert terminaisons and terminaisons[0][0] == EtatTache.FAILED, (
            "la ligne créée doit être terminée failed, jamais abandonnée running"
        )
