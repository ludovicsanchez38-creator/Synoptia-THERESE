"""THÉRÈSE 0.90, lot B : le Board choisit ses modèles parmi les clés saisies.

Promesse de l'annonce du 05/12 : le Board marche dès une seule clé. Chaque
conseiller garde son fournisseur historique s'il a sa clé, sinon il en prend
un disponible ; l'écran envoie le choix. Barrière inchangée : jamais de
bascule silencieuse, une clé absente au lancement est une erreur qui nomme
le fournisseur, et aucune valeur de clé ne sort du moteur.
"""
import asyncio
import contextlib
import json
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.cles_du_board_reelles

SYNTHESE = json.dumps({
    "consensus_points": ["OK"], "divergence_points": [],
    "recommendation": "Y aller.", "confidence": "high", "next_steps": ["Cadrer"],
})


def _poser_les_cles(monkeypatch, presentes: list[str]) -> None:
    """Simule les clés saisies : seule leur présence compte."""
    from app.services import llm as llm_module

    monkeypatch.setattr(
        llm_module, "_get_api_key_from_db",
        lambda fournisseur: f"sk-secret-{fournisseur}" if fournisseur in presentes else None,
    )
    monkeypatch.setattr(llm_module, "_cle_depuis_environnement", lambda _f: None)


class FakeLLM:
    """Un conseiller simulé qui mesure les appels simultanés sur sa clé."""

    en_cours: dict[str, int] = {}
    pic: dict[str, int] = {}
    #: les fournisseurs réellement interrogés (un flux ouvert = un appel)
    interroges: list[str] = []

    def __init__(self, fournisseur: str, reponse: str = "Avis mesuré et argumenté."):
        from app.services.llm import LLMProvider

        self.fournisseur = fournisseur
        self.reponse = reponse
        self.config = SimpleNamespace(provider=LLMProvider(fournisseur), model=f"modele-{fournisseur}")

    def prepare_context(self, messages, system_prompt=None):
        return SimpleNamespace(messages=messages, system_prompt=system_prompt)

    async def stream_response(self, context, usage_sink=None, raise_on_error=False):
        FakeLLM.interroges.append(self.fournisseur)
        n = FakeLLM.en_cours.get(self.fournisseur, 0) + 1
        FakeLLM.en_cours[self.fournisseur] = n
        FakeLLM.pic[self.fournisseur] = max(FakeLLM.pic.get(self.fournisseur, 0), n)
        await asyncio.sleep(0.01)
        FakeLLM.en_cours[self.fournisseur] -= 1
        yield self.reponse


class FakeSession:
    def add(self, _v):
        pass

    async def commit(self):
        pass

    async def rollback(self):
        pass

    async def refresh(self, _v):
        pass


@contextlib.asynccontextmanager
async def _session_ok():
    yield FakeSession()


def _brancher(monkeypatch, appels: list[tuple[str, dict]], principal_: str = "mistral"):
    from app.services import board as board_module
    from app.services.board import BoardService

    FakeLLM.en_cours.clear()
    FakeLLM.pic.clear()
    FakeLLM.interroges.clear()

    def faux_helper(fournisseur, **kwargs):
        appels.append((fournisseur, kwargs))
        return FakeLLM(fournisseur)

    principal = SimpleNamespace(
        config=SimpleNamespace(provider=SimpleNamespace(value=principal_)),
    )

    async def _synthese(self, question, opinions, llm):
        from app.models.board import BoardSynthesis

        return BoardSynthesis(**json.loads(SYNTHESE))

    async def _vide(*_a, **_k):
        return ""

    monkeypatch.setattr("app.models.database.get_session_context", _session_ok)
    monkeypatch.setattr(board_module, "get_llm_service", lambda: principal)
    monkeypatch.setattr(board_module, "get_llm_service_for_provider", faux_helper)
    monkeypatch.setattr(board_module, "_get_user_context", lambda: "")
    monkeypatch.setattr(BoardService, "_track_usage", lambda *a, **k: None)
    monkeypatch.setattr(BoardService, "_search_web_for_context", _vide)
    monkeypatch.setattr(BoardService, "_generate_synthesis", _synthese)
    monkeypatch.setattr(
        board_module, "get_circuit_breaker",
        lambda: SimpleNamespace(
            is_available=lambda _f: True,
            autoriser_requete=lambda _f: contextlib.nullcontext(True),
        ),
    )
    monkeypatch.setattr("app.services.consentements.exiger_accord", lambda *a, **k: None)
    monkeypatch.setenv("THERESE_SONDE_CATALOGUE", "off")


class TestLeChoixParDefaut:
    def test_cinq_cles_chaque_conseiller_garde_son_fournisseur(self):
        from app.models.board import AdvisorRole
        from app.services.board import choix_par_defaut

        choix = choix_par_defaut(["anthropic", "openai", "grok", "mistral", "gemini"])
        assert {r.value: f for r, f in choix.items()} == {
            "analyst": "anthropic", "strategist": "openai", "devil": "grok",
            "pragmatic": "mistral", "visionary": "gemini",
        }
        assert set(choix) == set(AdvisorRole)

    def test_une_seule_cle_tous_les_conseillers_la_prennent(self):
        from app.services.board import choix_par_defaut

        choix = choix_par_defaut(["deepseek"])
        assert set(choix.values()) == {"deepseek"}

    def test_deux_cles_les_conseillers_sans_la_leur_se_repartissent(self):
        from app.services.board import choix_par_defaut

        choix = {r.value: f for r, f in choix_par_defaut(["openai", "gemini"]).items()}
        assert choix["strategist"] == "openai"
        assert choix["visionary"] == "gemini"
        assert {choix["analyst"], choix["devil"], choix["pragmatic"]} == {"openai", "gemini"}

    def test_aucune_cle_aucun_choix(self):
        from app.services.board import choix_par_defaut

        assert set(choix_par_defaut([]).values()) == {None}


class TestLaLectureDesCles:
    def test_seule_la_presence_compte_et_ollama_n_en_fait_pas_partie(self, monkeypatch):
        from app.services.board import fournisseurs_avec_cle

        _poser_les_cles(monkeypatch, ["mistral", "ollama", "openrouter"])
        assert fournisseurs_avec_cle() == ["mistral", "openrouter"]

    @pytest.mark.asyncio
    async def test_la_route_ne_rend_aucune_valeur_de_cle(self, client, monkeypatch):
        _poser_les_cles(monkeypatch, ["mistral"])
        reponse = await client.get("/api/board/fournisseurs")
        assert reponse.status_code == 200
        assert "sk-secret" not in reponse.text
        corps = reponse.json()
        assert [d["fournisseur"] for d in corps["disponibles"]] == ["mistral"]
        assert corps["disponibles"][0]["modele"]
        assert set(corps["par_defaut"].values()) == {"mistral"}
        assert corps["historiques"]["analyst"] == "anthropic"


class TestLaDeliberation:
    @pytest.mark.asyncio
    async def test_une_seule_cle_suffit_et_la_charge_s_etale(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService

        _poser_les_cles(monkeypatch, ["mistral"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels)

        trames = [t async for t in BoardService(FakeSession()).deliberate(
            BoardRequest(question="Faut-il ouvrir un second atelier ?", mode=BoardMode.CLOUD),
        )]

        assert sorted(f for f, _ in appels) == ["mistral"] * 5
        assert {t.provider for t in trames if t.type == "advisor_start"} == {"mistral"}
        assert any(t.type == "done" for t in trames)
        # Anti-429 : jamais plus de deux appels simultanés sur la même clé.
        assert FakeLLM.pic["mistral"] <= 2

    @pytest.mark.asyncio
    async def test_cinq_cles_et_un_choix_de_l_ecran(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService

        _poser_les_cles(monkeypatch, ["anthropic", "openai", "grok", "mistral", "gemini"])
        appels: list[tuple[str, dict]] = []
        # 0.91 : un service principal qui a sa clé prend tout le Board par
        # défaut (test_c091_board_service_et_date). Ici le principal est local,
        # sans clé de Board : la répartition du 05/12 s'applique.
        _brancher(monkeypatch, appels, principal_="ollama")

        trames = [t async for t in BoardService(FakeSession()).deliberate(BoardRequest(
            question="Faut-il ouvrir un second atelier ?", mode=BoardMode.CLOUD,
            fournisseurs={"analyst": "gemini"},
        ))]

        par_role = {t.role.value: t.provider for t in trames if t.type == "advisor_start" and t.role}
        assert par_role == {
            "analyst": "gemini", "strategist": "openai", "devil": "grok",
            "pragmatic": "mistral", "visionary": "gemini",
        }
        # Le modèle reste le frontier du fournisseur choisi.
        from app.services.modeles_catalogue import frontier

        for fournisseur, kwargs in appels:
            assert kwargs["model_override"] == frontier(fournisseur)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("principal", ["ollama", "openai"])
    async def test_cle_retiree_entre_le_choix_et_le_lancement(self, monkeypatch, principal):
        """L'écran a proposé OpenAI ; la clé est retirée ; le lancement refuse
        en nommant le fournisseur, sans interroger qui que ce soit."""
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService, fournisseurs_pour_l_ecran
        from app.services.error_handler import ErreurPourEcran

        # Le service du profil précédent peut encore être Mistral. Ici le
        # stratège prend OpenAI par son rôle ou par le choix du profil.
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_=principal)
        _poser_les_cles(monkeypatch, ["openai", "mistral"])
        choix_de_l_ecran = (await fournisseurs_pour_l_ecran()).par_defaut
        assert choix_de_l_ecran["strategist"] == "openai"
        assert appels == []
        assert FakeLLM.interroges == []

        _poser_les_cles(monkeypatch, ["mistral"])
        _brancher(monkeypatch, appels)
        demande = BoardRequest(
            question="Faut-il ouvrir un second atelier ?", mode=BoardMode.CLOUD,
            fournisseurs={k: v for k, v in choix_de_l_ecran.items() if v},
        )
        with pytest.raises(ErreurPourEcran, match="OpenAI") as erreur:
            _ = [t async for t in BoardService(FakeSession()).deliberate(demande)]
        # Tous les conseillers concernés sont nommés, d'un seul message.
        assert "Le Stratège" in str(erreur.value)
        assert "L'Analyste" in str(erreur.value)
        assert appels == []
        assert FakeLLM.interroges == []

    @pytest.mark.asyncio
    async def test_aucune_cle_le_dit_et_mene_aux_parametres(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService
        from app.services.error_handler import ErreurPourEcran

        _poser_les_cles(monkeypatch, [])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels)
        with pytest.raises(ErreurPourEcran, match="Paramètres > Service d’IA"):
            _ = [t async for t in BoardService(FakeSession()).deliberate(
                BoardRequest(question="Faut-il ouvrir un second atelier ?", mode=BoardMode.CLOUD),
            )]
        assert appels == []
        assert FakeLLM.interroges == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("demande", ["ollama", "inconnu"])
    async def test_un_fournisseur_hors_du_cloud_est_refuse(self, monkeypatch, demande):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService
        from app.services.error_handler import ErreurPourEcran

        _poser_les_cles(monkeypatch, ["mistral"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels)
        with pytest.raises(ErreurPourEcran, match=demande):
            _ = [t async for t in BoardService(FakeSession()).deliberate(BoardRequest(
                question="Faut-il ouvrir un second atelier ?", mode=BoardMode.CLOUD,
                fournisseurs={"devil": demande},
            ))]
        assert appels == []
        assert FakeLLM.interroges == []

    @pytest.mark.asyncio
    async def test_la_synthese_sans_cle_est_refusee_avant_tout_appel(self, monkeypatch):
        """La synthèse passe par le service principal : sans sa clé, elle
        échouerait après cinq avis payés. Le refus vient avant."""
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService
        from app.services.error_handler import ErreurPourEcran

        _poser_les_cles(monkeypatch, ["openai"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="mistral")
        with pytest.raises(ErreurPourEcran, match="Mistral"):
            _ = [t async for t in BoardService(FakeSession()).deliberate(
                BoardRequest(question="Faut-il ouvrir un second atelier ?", mode=BoardMode.CLOUD),
            )]
        assert FakeLLM.interroges == []

    @pytest.mark.asyncio
    async def test_une_synthese_ollama_locale_ne_demande_pas_de_cle(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService

        _poser_les_cles(monkeypatch, ["openai"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="ollama")
        trames = [t async for t in BoardService(FakeSession()).deliberate(
            BoardRequest(question="Faut-il ouvrir un second atelier ?", mode=BoardMode.CLOUD),
        )]
        assert sorted(f for f, _ in appels) == ["openai"] * 5
        assert any(t.type == "done" for t in trames)
