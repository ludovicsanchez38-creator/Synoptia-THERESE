"""0.91, point 17 quindecies : un couple fournisseur et modèle par conseiller.

Ludo, 07/12/2026 à 8h05 (TG 24959) : « il faudrait qu'on puisse choisir
plusieurs models chez un même provider dans le board, exemple Synthetic ».

Jusqu'à la 0.91, chaque conseiller se réglait par fournisseur, et le
fournisseur ne proposait qu'un modèle, sa tête de liste du catalogue
(``frontier``). L'écran reçoit désormais la liste des modèles de chaque
fournisseur, la requête porte un modèle par conseiller, et le moteur le
respecte. Barrières inchangées : un modèle que le fournisseur ne propose pas
arrête le Board AVANT tout appel, en nommant le conseiller et le modèle
(jamais de remplacement silencieux) ; une requête sans modèle (écran d'une
version précédente, choix gardés par les testeurs) part sur la tête de liste,
comme avant.
"""

from __future__ import annotations

import pytest

from tests.test_c090_board_cles import FakeSession, _brancher, _poser_les_cles

pytestmark = pytest.mark.cles_du_board_reelles

_CINQ_SYNTHETIC = {
    "analyst": "hf:moonshotai/Kimi-K3.1-Pro",
    "strategist": "hf:zai-org/GLM-5.3",
    "devil": "hf:deepseek-ai/DeepSeek-V4.1-Flash-1017",
    "pragmatic": "hf:Qwen/Qwen3.8-27B",
    "visionary": "hf:openai/gpt-oss-120b",
}


def _tous_chez(fournisseur: str) -> dict[str, str]:
    return {role: fournisseur for role in _CINQ_SYNTHETIC}


class TestLEcranRecoitLesModeles:
    @pytest.mark.asyncio
    async def test_chaque_fournisseur_liste_ses_modeles_tete_en_premier(self, monkeypatch):
        from app.services import board as board_module
        from app.services.modeles_catalogue import frontier, libelle_modele, modeles_ordonnes

        _poser_les_cles(monkeypatch, ["mistral", "synthetic"])
        monkeypatch.setattr(board_module, "_service_principal", lambda: "mistral")

        info = await board_module.fournisseurs_pour_l_ecran()

        par_fournisseur = {d.fournisseur: d for d in info.disponibles}
        synthetic = par_fournisseur["synthetic"]
        assert [m.id for m in synthetic.modeles] == modeles_ordonnes("synthetic")
        assert len(synthetic.modeles) > 1
        assert synthetic.modeles[0].id == frontier("synthetic") == synthetic.modele
        assert [m.nom for m in synthetic.modeles] == [libelle_modele(m) for m in modeles_ordonnes("synthetic")]

    @pytest.mark.asyncio
    async def test_la_route_expose_la_liste(self, client, monkeypatch):
        from app.services import board as board_module

        _poser_les_cles(monkeypatch, ["synthetic"])
        monkeypatch.setattr(board_module, "_service_principal", lambda: "synthetic")

        reponse = await client.get("/api/board/fournisseurs")

        assert reponse.status_code == 200, reponse.text
        (synthetic,) = reponse.json()["disponibles"]
        ids = [m["id"] for m in synthetic["modeles"]]
        assert set(_CINQ_SYNTHETIC.values()) <= set(ids)
        assert synthetic["modele"] == ids[0]


class TestLeMoteurRespecteLeModele:
    @pytest.mark.asyncio
    async def test_cinq_modeles_differents_chez_synthetic(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import PLANCHER_MAX_TOKENS_CONSEILLER, BoardService
        from app.services.modeles_catalogue import max_tokens_recommande

        _poser_les_cles(monkeypatch, ["synthetic"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="synthetic")

        trames = [t async for t in BoardService(FakeSession()).deliberate(
            BoardRequest(
                question="Dois-je ouvrir une seconde boutique à Manosque ?",
                mode=BoardMode.CLOUD,
                fournisseurs=_tous_chez("synthetic"),
                modeles=dict(_CINQ_SYNTHETIC),
            ),
        )]

        assert [t.type for t in trames if t.type == "error"] == []
        assert sorted(f for f, _ in appels) == ["synthetic"] * 5
        recus = sorted(k["model_override"] for _, k in appels)
        assert recus == sorted(_CINQ_SYNTHETIC.values())
        for _, kwargs in appels:
            attendu = max_tokens_recommande(kwargs["model_override"]) or PLANCHER_MAX_TOKENS_CONSEILLER
            assert kwargs["max_tokens_override"] == attendu

    @pytest.mark.asyncio
    async def test_sans_modele_la_tete_de_liste_comme_avant(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService
        from app.services.modeles_catalogue import frontier

        _poser_les_cles(monkeypatch, ["synthetic"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="synthetic")

        [t async for t in BoardService(FakeSession()).deliberate(
            BoardRequest(
                question="Dois-je ouvrir une seconde boutique à Manosque ?",
                mode=BoardMode.CLOUD,
                fournisseurs=_tous_chez("synthetic"),
            ),
        )]

        assert {k["model_override"] for _, k in appels} == {frontier("synthetic")}

    @pytest.mark.asyncio
    async def test_un_seul_conseiller_change_les_autres_gardent_la_tete(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService
        from app.services.modeles_catalogue import frontier

        _poser_les_cles(monkeypatch, ["synthetic", "mistral"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="mistral")

        [t async for t in BoardService(FakeSession()).deliberate(
            BoardRequest(
                question="Dois-je ouvrir une seconde boutique à Manosque ?",
                mode=BoardMode.CLOUD,
                fournisseurs={"devil": "synthetic"},
                modeles={"devil": "hf:zai-org/GLM-5.3"},
            ),
        )]

        par_fournisseur: dict[str, list[str]] = {}
        for f, k in appels:
            par_fournisseur.setdefault(f, []).append(k["model_override"])
        assert par_fournisseur["synthetic"] == ["hf:zai-org/GLM-5.3"]
        assert set(par_fournisseur["mistral"]) == {frontier("mistral")}

    @pytest.mark.asyncio
    async def test_un_modele_que_le_fournisseur_ne_propose_pas_arrete_tout(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService
        from app.services.error_handler import ErreurPourEcran

        _poser_les_cles(monkeypatch, ["synthetic", "mistral"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="mistral")

        with pytest.raises(ErreurPourEcran) as erreur:
            [t async for t in BoardService(FakeSession()).deliberate(
                BoardRequest(
                    question="Dois-je ouvrir une seconde boutique à Manosque ?",
                    mode=BoardMode.CLOUD,
                    fournisseurs={"devil": "mistral"},
                    modeles={"devil": "hf:zai-org/GLM-5.3"},
                ),
            )]

        message = str(erreur.value)
        assert "L'Avocat du Diable" in message or "L’Avocat du Diable" in message
        assert "hf:zai-org/GLM-5.3" in message or "GLM 5.3" in message
        assert "Mistral" in message
        assert appels == []

    @pytest.mark.asyncio
    async def test_l_historique_garde_le_modele_de_chaque_avis(self, monkeypatch):
        """L'avis enregistré porte le modèle réellement interrogé."""
        from app.models.board import BoardMode, BoardRequest
        from app.services import board as board_module
        from app.services.board import BoardService

        _poser_les_cles(monkeypatch, ["synthetic"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="synthetic")

        class FakeLLMQuiSuitLeModele:
            def __init__(self, fournisseur, model_override=None, **_k):
                from types import SimpleNamespace

                from app.services.llm import LLMProvider

                self.config = SimpleNamespace(provider=LLMProvider(fournisseur), model=model_override)

            def prepare_context(self, messages, system_prompt=None):
                from types import SimpleNamespace

                return SimpleNamespace(messages=messages, system_prompt=system_prompt)

            async def stream_response(self, context, usage_sink=None, raise_on_error=False):
                yield "Avis mesuré et argumenté."

        monkeypatch.setattr(board_module, "get_llm_service_for_provider", FakeLLMQuiSuitLeModele)
        persistees: list = []

        async def _garder(self, decision_id, request, opinions, synthesis):
            persistees.extend(opinions)

        monkeypatch.setattr(BoardService, "_persister_decision", _garder)

        trames = [t async for t in BoardService(FakeSession()).deliberate(
            BoardRequest(
                question="Dois-je ouvrir une seconde boutique à Manosque ?",
                mode=BoardMode.CLOUD,
                fournisseurs=_tous_chez("synthetic"),
                modeles=dict(_CINQ_SYNTHETIC),
            ),
        )]

        assert {o.role.value: o.model for o in persistees} == _CINQ_SYNTHETIC
        # Pendant la délibération, chaque carte dit aussi son modèle : cinq
        # conseillers chez Synthetic ne se confondent plus.
        departs = {t.role.value: t.model for t in trames if t.type == "advisor_start"}
        assert departs == _CINQ_SYNTHETIC


class TestLaSondeParModele:
    @pytest.mark.asyncio
    async def test_un_modele_choisi_absent_de_la_liste_est_annonce(self, monkeypatch):
        from app.services import board as board_module

        monkeypatch.setattr(board_module, "_etat_catalogue", {})
        monkeypatch.setattr(board_module, "_ids_sondes", {})

        class Reponse:
            def raise_for_status(self):
                return None

            def json(self):
                from app.services.modeles_catalogue import frontier

                return {"data": [{"id": frontier("mistral")}, {"id": "mistral-small-latest"}]}

        class Client:
            async def get(self, *_a, **_k):
                return Reponse()

        await board_module._sonder_un("mistral", "sk-x", Client())

        assert board_module.derives_des_modeles({"mistral": ["mistral-small-latest"]}) == {}
        assert board_module.derives_des_modeles({"mistral": ["mistral-retire"]}) == {
            "mistral": ["mistral-retire"],
        }
        # Un fournisseur non sondé n'est jamais déclaré en dérive.
        assert board_module.derives_des_modeles({"synthetic": ["hf:zai-org/GLM-5.3"]}) == {}

    @pytest.mark.asyncio
    async def test_la_tete_de_liste_reste_annoncee_par_fournisseur(self, monkeypatch):
        from app.services import board as board_module
        from app.services.modeles_catalogue import frontier

        monkeypatch.setattr(board_module, "_etat_catalogue", {})
        monkeypatch.setattr(board_module, "_ids_sondes", {})

        class Reponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {"data": [{"id": "mistral-small-latest"}]}

        class Client:
            async def get(self, *_a, **_k):
                return Reponse()

        await board_module._sonder_un("mistral", "sk-x", Client())

        assert board_module.derives_connues() == {"mistral": True}
        assert board_module.derives_des_modeles({"mistral": [frontier("mistral")]}) == {}


class TestLaSondeCouvreSynthetic:
    """L'exemple de Ludo : les modèles tournants de Synthetic sont sondés aussi."""

    @pytest.mark.asyncio
    async def test_un_modele_synthetic_retire_est_annonce(self, monkeypatch):
        from app.services import board as board_module
        from app.services.modeles_catalogue import frontier
        from app.services.providers.synthetic import SYNTHETIC_MODELS_URL

        monkeypatch.setattr(board_module, "_etat_catalogue", {})
        monkeypatch.setattr(board_module, "_ids_sondes", {})
        monkeypatch.setattr(board_module, "_date_derniere_sonde", None)
        monkeypatch.setattr(
            board_module, "_cle_configuree", lambda nom: "sk-x" if nom == "synthetic" else None,
        )
        urls: list[str] = []

        class Reponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {"data": [{"id": frontier("synthetic")}, {"id": "hf:zai-org/GLM-5.3"}]}

        entetes: list[dict] = []

        class Client:
            async def get(self, url, headers=None, **_k):
                urls.append(url)
                entetes.append(dict(headers or {}))
                return Reponse()

        await board_module.sonder_catalogue(Client())

        assert urls == [SYNTHETIC_MODELS_URL]
        # Liste publique : la clé ne part pas (même règle que le chat).
        assert all("Authorization" not in e and "authorization" not in e for e in entetes)
        assert board_module.etat_catalogue("synthetic") is False
        assert board_module.derives_des_modeles(
            {"synthetic": ["hf:zai-org/GLM-5.3", "hf:retire/Ancien-1"]},
        ) == {"synthetic": ["hf:retire/Ancien-1"]}

    @pytest.mark.asyncio
    async def test_la_verification_de_cle_reste_non_verifiable(self):
        """La liste publique de Synthetic répond 200 sans clé : elle ne prouve
        rien sur la clé. La vérification de clé ne doit pas s'en servir."""
        import httpx
        from app.services.verification_cle import verifier_cle

        async def _jamais(_requete):
            raise AssertionError("aucun appel attendu")

        async with httpx.AsyncClient(transport=httpx.MockTransport(_jamais)) as client:
            assert await verifier_cle("synthetic", "sk-x", client) == "non_verifiable"
