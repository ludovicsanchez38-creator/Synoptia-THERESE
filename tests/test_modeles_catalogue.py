"""Lot A1 du jalon 0.48 - le catalogue neutre, source unique des modèles
et de la politique d'effort.

Contrats (design V3.5, docs/plans/2026-08-25-jalon-048-design.md) :
- la TÊTE de chaque liste est le frontier du fournisseur (relevé aux
  sources le 25/08/2026) ;
- `resoudre_effort(modele, effort_demande)` est LE résolveur unique :
  trois politiques par modèle (non envoyé | transmis tel quel |
  traduit) ; un modèle inconnu (Ollama dynamique) = transmis tel quel ;
- les quatre tables de llm.py et `_available_models_for` de config.py
  DÉRIVENT du catalogue - plus aucun modèle codé en dur ailleurs ;
- aucun import de llm.py (pas de cycle) : LLMProvider vient de
  providers.base.
"""

import pytest


class TestLesFrontiers:
    def test_la_tete_de_chaque_liste_est_le_frontier_verifie(self):
        from app.services import modeles_catalogue as cat

        # P-122 pour Opus 5.5, décision du 25/11/2026 pour GPT-6.2 Sol.
        attendus = {
            "anthropic": "claude-opus-5-5",
            "openai": "gpt-6.2-sol",
            # Passe 3 : Grok 4.7 et Gemini 3.8 Flash sont les têtes.
            # Le test figeait grok-4.6 et gemini-3.7-flash.
            "gemini": "gemini-3.8-flash",
            "mistral": "mistral-5-0-flash",
            "grok": "grok-4.7",
        }
        for fournisseur, frontier in attendus.items():
            assert cat.frontier(fournisseur) == frontier, (
                f"le frontier de {fournisseur} n'est pas la tête du catalogue"
            )
            assert cat.modeles_ordonnes(fournisseur)[0] == frontier

    def test_step_5_est_dans_le_repli_openrouter_avec_ses_limites(self):
        from app.services import modeles_catalogue as cat
        from app.services.token_tracker import TOKEN_PRICES

        modele = "stepfun/step-5"
        assert cat.modeles_ordonnes("openrouter")[:2] == ["anthropic/claude-sonnet-4.6", modele]
        assert cat.catalogue_pour_interface()["openrouter"][1]["id"] == modele
        assert cat.fenetre_de_contexte("openrouter", modele) == 1_000_000
        assert cat.limite_sortie_fournisseur(modele) == 64_000
        assert TOKEN_PRICES[modele] == {"input": 1.00, "output": 2.70}

    def test_le_catalogue_n_importe_pas_llm(self):
        """Le cycle est interdit, et c'est le graphe d'IMPORT qui l'atteste.

        B-083 : la garde lisait `cat.__dict__["__depends__"]`, un attribut qui
        n'existe nulle part — `getattr(..., "")` rendait toujours la chaîne
        vide et l'assertion était donc vraie quoi qu'il arrive. Le scan du
        source, lui, ne voit que les imports ÉCRITS dans ce fichier : un
        module intermédiaire qui tirerait llm.py passait au travers. On
        importe le catalogue SEUL, dans un interpréteur neuf, et on regarde
        ce qui a réellement été chargé.
        """
        import subprocess
        import sys
        from pathlib import Path

        import app.services.modeles_catalogue as cat

        # `parents[3]` désignait `src/`, où `app` n'est PAS un paquet : le
        # sous-processus ne trouvait `app` que par l'installation éditable du
        # venv. Le 03/09/2026 les `.pth` de ce venv se sont retrouvés marqués
        # « hidden » par le système de fichiers, et Python 3.13 les ignore
        # (`site.addpackage`) : le contrôle est devenu rouge sans qu'une ligne
        # de code ait bougé. `parents[2]` est le dossier où `app` vit vraiment,
        # et le sous-processus n'a plus besoin de rien d'ambiant.
        racine_backend = Path(cat.__file__).resolve().parents[2]
        acheve = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys, app.services.modeles_catalogue as _c;"
                "print('app.services.llm' in sys.modules)",
            ],
            cwd=str(racine_backend),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert acheve.returncode == 0, acheve.stderr[-800:]
        assert acheve.stdout.strip() == "False", (
            "importer le catalogue charge app.services.llm : le cycle est "
            f"revenu par un intermediaire. sortie={acheve.stdout.strip()!r}"
        )

        source = Path(cat.__file__).read_text(encoding="utf-8")
        assert "from app.services.llm" not in source
        assert "import app.services.llm" not in source
        assert "from app.services import llm" not in source


class TestLeResolveurUnique:
    @pytest.mark.parametrize(
        ("modele", "demande", "attendu"),
        [
            # traduit : la valeur MAX vérifiée à la source
            ("claude-opus-5", "max", "max"),
            ("claude-fable-5", "max", "max"),
            ("claude-fable-5-1", "max", "max"),
            ("claude-sonnet-5-5", "max", "max"),
            ("claude-haiku-5-5", "max", "max"),
            ("grok-4.6", "max", "xhigh"),
            ("grok-4.7", "max", "xhigh"),
            ("grok-4.5", "max", "high"),  # plafond existant conservé
            ("gemini-3.7-flash", "max", "HIGH"),
            ("gemini-3.8-flash", "max", "HIGH"),
            ("mistral-medium-3-5", "max", "high"),
            ("mistral-medium-latest", "max", "high"),
            ("mistral-large-4", "max", None),
            # transmis tel quel (support vérifié)
            ("gpt-5.6-sol", "max", "max"),
            ("gpt-6.1-sol", "max", "max"),
            ("gpt-5.6-terra", "high", "high"),
            # NON envoyé (support non vérifié - contrat figé 0.31)
            ("gpt-5.5", "max", None),
            ("gpt-5.4-mini", "high", None),
            # inconnu (Ollama dynamique) : transmis tel quel, le provider
            # garde sa dégradation gracieuse
            ("mistral-nemo:12b", "max", "max"),
            ("qwen3:8b", "high", "high"),
        ],
    )
    def test_resolution(self, modele, demande, attendu):
        from app.services.modeles_catalogue import resoudre_effort

        assert resoudre_effort(modele, demande) == attendu

    def test_sans_demande_rien_n_est_resolu(self):
        from app.services.modeles_catalogue import resoudre_effort

        assert resoudre_effort("claude-opus-5", None) is None
        assert resoudre_effort("gpt-5.6-sol", None) is None

    def test_gemini_3_6_et_anterieurs_gardent_leurs_niveaux(self):
        """thinkingLevel sur un modèle < 3 = erreur API : le résolveur ne
        doit RIEN envoyer aux 2.x, et traduire pour les 3.x."""
        from app.services.modeles_catalogue import resoudre_effort

        assert resoudre_effort("gemini-2.5-pro", "max") is None
        assert resoudre_effort("gemini-3.6-flash", "max") == "HIGH"

    def test_max_tokens_recommande(self):
        from app.services.modeles_catalogue import max_tokens_recommande

        assert max_tokens_recommande("claude-opus-5") == 64000
        assert max_tokens_recommande("gpt-5.5") is None


class TestLesQuatreTablesDerivent:
    def test_le_helper_par_fournisseur_sert_le_frontier(self, client):
        """llm.py:1016 - le défaut du helper est la tête du catalogue."""
        from app.services import modeles_catalogue as cat
        from app.services.llm import get_llm_service_for_provider

        for fournisseur in ("anthropic", "openai", "gemini", "mistral", "grok"):
            service = get_llm_service_for_provider(fournisseur)
            if service is None:  # pas de clé configurée dans le harnais
                continue
            assert service.config.model == cat.frontier(fournisseur)

    @pytest.mark.asyncio
    async def test_available_models_suit_l_ordre_du_catalogue(self, client):
        """config.py - la liste UI est CELLE du catalogue, même ordre."""
        from app.routers.config import _available_models_for
        from app.services import modeles_catalogue as cat

        for fournisseur in ("anthropic", "openai", "gemini", "mistral", "grok"):
            assert await _available_models_for(fournisseur) == cat.modeles_ordonnes(
                fournisseur
            ), f"la liste UI de {fournisseur} diverge du catalogue"


class TestLesTablesDeLlmDeriventDuCatalogue:
    """0.48 : les 3 tables restantes de llm.py (_default_config principale,
    repli par clé, circuit breaker) suivent le catalogue - plus aucun
    modèle codé en dur qui périme en silence (claude-opus-4-8, gpt-5.5,
    grok-4.3 étaient restés dans ces tables après la MAJ 0.43.4)."""

    def _poser_preference(self, cle, valeur):
        from app.models.database import get_sync_connection
        from sqlalchemy import text

        with get_sync_connection() as conn:
            conn.execute(
                text(
                    "INSERT OR REPLACE INTO preferences"
                    " (id, key, value, category, created_at, updated_at)"
                    " VALUES (lower(hex(randomblob(16))), :k, :v, 'llm',"
                    " datetime('now'), datetime('now'))"
                ),
                {"k": cle, "v": valeur},
            )
            conn.commit()

    def test_provider_selectionne_sans_modele_recoit_le_frontier(
        self, client, monkeypatch
    ):
        from app.services.llm import LLMService
        from app.services.modeles_catalogue import fenetre_de_contexte, frontier

        self._poser_preference("llm_provider", "openai")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        config = LLMService()._default_config()
        assert config.model == frontier("openai") == "gpt-6.2-sol"
        assert config.context_window == fenetre_de_contexte("openai", frontier("openai"))

    def test_openai_conserve_le_modele_gpt_6_sol_enregistre(self, client, monkeypatch):
        from app.services.llm import LLMService, get_llm_service_for_provider

        self._poser_preference("llm_provider", "openai")
        self._poser_preference("llm_model", "gpt-6-sol")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        assert LLMService()._default_config().model == "gpt-6-sol"
        service = get_llm_service_for_provider("openai")
        assert service is not None
        assert service.config.model == "gpt-6-sol"

    def test_cle_seule_ne_selectionne_pas_de_fournisseur_cloud(self, client, monkeypatch):
        """Une clé seule ne vaut pas choix du destinataire de la conversation."""
        from app.services.llm import LLMService

        monkeypatch.setattr('app.services.llm.detect_default_ollama_model', lambda: 'modele-local')
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        for var in ("OPENAI_API_KEY", "GEMINI_API_KEY", "MISTRAL_API_KEY"):
            monkeypatch.delenv(var, raising=False)
        config = LLMService()._default_config()
        assert config.provider.value == "ollama"
        assert config.model == "modele-local"

    def test_circuit_breaker_derive_du_catalogue(self, client, monkeypatch):
        from app.services.llm import LLMService
        from app.services.modeles_catalogue import fenetre_de_contexte, frontier
        from app.services.providers.base import LLMConfig, LLMProvider

        for var in (
            "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "MISTRAL_API_KEY",
            "XAI_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY",
        ):
            monkeypatch.delenv(var, raising=False)
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        service = LLMService(LLMConfig(
            provider=LLMProvider.ANTHROPIC,
            model="claude-opus-5",
            api_key="sk-ant-test",
        ))
        fallbacks = service._get_fallback_configs()
        openai_fb = next(
            c for c in fallbacks if c.provider is LLMProvider.OPENAI
        )
        assert openai_fb.model == frontier("openai")
        assert openai_fb.context_window == fenetre_de_contexte("openai", frontier("openai"))


    def test_permuter_la_tete_change_le_defaut_partout(self, client, monkeypatch):
        """Le moteur et le helper du Board suivent une permutation du catalogue."""
        import dataclasses

        from app.services import modeles_catalogue as mc
        from app.services.llm import LLMService, get_llm_service_for_provider

        fiche = mc.CATALOGUE["openai"]
        modeles_permutes = (fiche.modeles[1], fiche.modeles[0], *fiche.modeles[2:])
        fiche_permutee = dataclasses.replace(fiche, modeles=modeles_permutes)
        monkeypatch.setitem(mc.CATALOGUE, "openai", fiche_permutee)
        tete = mc.frontier("openai")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        self._poser_preference("llm_provider", "openai")
        service = get_llm_service_for_provider(
            "openai", model_override=tete
        )
        defaut = get_llm_service_for_provider("openai")
        config = LLMService()._default_config()

        assert tete == fiche.modeles[1]
        assert service is not None and service.config.model == tete
        assert defaut is not None and defaut.config.model == tete
        assert config.provider.value == "openai" and config.model == tete


class TestLaCompletudeDuCatalogue:
    """Revue 0.48 F1 : le catalogue est devenu LA source des 4 tables de
    llm.py - un fournisseur de l'enum absent du catalogue disparaît de
    l'application au redémarrage (Infomaniak, trouvé par la revue)."""

    def test_chaque_fournisseur_de_l_enum_a_sa_fiche(self):
        from app.services.modeles_catalogue import CATALOGUE
        from app.services.providers.base import LLMProvider

        manquants = {p.value for p in LLMProvider} - set(CATALOGUE)
        assert manquants == set(), (
            f"fournisseurs sans fiche au catalogue : {manquants} - "
            "ils disparaissent de _default_config au redémarrage"
        )

    def test_infomaniak_redevient_reconnu_au_demarrage(self, client, monkeypatch):
        """Le scénario de la revue : préférence infomaniak posée, clé env -
        _default_config doit rendre une config infomaniak, pas Ollama."""
        from app.models.database import get_sync_connection
        from app.services.llm import LLMService
        from sqlalchemy import text

        with get_sync_connection() as conn:
            for cle, valeur in (("llm_provider", "infomaniak"), ("llm_model", "mix")):
                conn.execute(
                    text(
                        "INSERT OR REPLACE INTO preferences"
                        " (id, key, value, category, created_at, updated_at)"
                        " VALUES (lower(hex(randomblob(16))), :k, :v, 'llm',"
                        " datetime('now'), datetime('now'))"
                    ),
                    {"k": cle, "v": valeur},
                )
            conn.commit()
        monkeypatch.setenv("INFOMANIAK_API_KEY", "ik-test")
        config = LLMService()._default_config()
        assert config.provider.value == "infomaniak"
        assert config.model == "mix"


class TestLesFrontiersSontTarifes:
    """Panel 0.48 : les 5 frontiers que le Board force étaient absents de
    TOKEN_PRICES → coût 0,00 € pour l'appel le plus cher de l'app. Prix
    relevés aux sources officielles le 25/08/2026."""

    def test_chaque_frontier_du_board_a_un_prix(self):
        from app.services.modeles_catalogue import frontier
        from app.services.token_tracker import TOKEN_PRICES

        sans_prix = []
        for fournisseur in ("anthropic", "openai", "gemini", "mistral", "grok"):
            modele = frontier(fournisseur)
            if modele not in TOKEN_PRICES:
                sans_prix.append(modele)
        assert sans_prix == [], (
            f"frontiers sans tarif (coût menti à 0,00 €) : {sans_prix}"
        )


@pytest.mark.parametrize(("fournisseur", "modeles"), [
    ("anthropic", ["claude-opus-5-5", "claude-fable-5-2"]),
    ("openai", ["gpt-6.2-sol", "gpt-6.2-astra", "gpt-6-sol"]),
    ("gemini", ["gemini-3.8-flash", "gemini-4-hydrogen", "gemini-4-neon", "gemini-4-carbon"]),
    ("mistral", ["mistral-5-0-flash", "mistral-5-flash", "mistral-5-0-nano", "mistral-5-nano", "mistral-large-4-0"]),
    ("glm", ["glm-5.3", "glm-5.3-flash", "glm-5.3-flashx"]),
    ("kimi", ["kimi-k3", "kimi-k3.1-pro", "kimi-k3.1-pro-highspeed"]),
    ("qwen", ["qwen3.8-max", "qwen4-max", "qwen3.8-flash"]),
    ("minimax", ["MiniMax-M3", "MiniMax-M3.1-Flash"]),
    ("deepseek", ["deepseek-v4-pro", "deepseek-flash"]),
])
def test_nouveaux_modeles_ordonnes_tarifes_et_utilisables_par_les_agents(fournisseur, modeles):
    from app.services.agents.config import AVAILABLE_MODELS
    from app.services.modeles_catalogue import modeles_ordonnes
    from app.services.token_tracker import TOKEN_PRICES

    assert modeles_ordonnes(fournisseur)[:len(modeles)] == modeles
    assert set(modeles) <= TOKEN_PRICES.keys()
    assert set(modeles) <= {m["id"] for m in AVAILABLE_MODELS if m["provider"] == fournisseur}


@pytest.mark.parametrize("modele", ["gemini-4-argon", "gemini-4-carbon", "gemini-4-neon", "gemini-4-hydrogen"])
def test_gemini_4_au_format_synchrone_sans_echantillonnage(modele):
    from app.services.modeles_catalogue import fenetre_de_contexte
    from app.services.providers.base import LLMConfig, LLMProvider
    from app.services.providers.gemini import GeminiProvider

    config = LLMConfig(LLMProvider.GEMINI, modele, max_tokens=100_000, effort="max")
    generation = GeminiProvider(config, None)._build_request_body([], None, None)["generationConfig"]

    assert fenetre_de_contexte("gemini", modele) == 1_048_576
    assert generation["maxOutputTokens"] == 65_536
    assert generation["thinkingConfig"] == {
        "thinkingLevel": "HIGH" if modele in {"gemini-4-argon", "gemini-4-carbon"} else "XHIGH",
    }
    assert {"temperature", "topP", "topK"}.isdisjoint(generation)


@pytest.mark.parametrize(("modele", "provider", "effort", "attendu"), [
    ("kimi-k3", "kimi", "low", "low"),
    ("kimi-k3.1-pro", "kimi", "high", "high"),
    ("kimi-k3.1-pro-highspeed", "kimi", "max", "max"),
    ("MiniMax-M3.1-Flash", "minimax", "xhigh", "xhigh"),
])
def test_modeles_compatibles_openai_emettent_le_plafond_de_completion(
    modele, provider, effort, attendu,
):
    from app.services.providers.base import LLMConfig, LLMProvider
    from app.services.providers.kimi import KimiProvider
    from app.services.providers.minimax import MiniMaxProvider

    classes = {"kimi": KimiProvider, "minimax": MiniMaxProvider}
    config = LLMConfig(LLMProvider(provider), modele, max_tokens=100_000, effort=effort)
    corps = classes[provider](config, None)._build_request_body([])

    assert corps["max_completion_tokens"] == 100_000
    assert corps["reasoning_effort"] == attendu
    assert {"max_tokens", "temperature", "top_p", "n", "frequency_penalty", "presence_penalty"}.isdisjoint(corps)


def test_qwen4_max_envoie_le_plafond_du_mode_reflexion():
    from app.services.providers.base import LLMConfig, LLMProvider
    from app.services.providers.qwen import QwenProvider

    config = LLMConfig(LLMProvider.QWEN, "qwen4-max", max_tokens=250_000, effort="high")
    fournisseur = QwenProvider(config, None)
    corps = fournisseur._build_request_body([{"role": "user", "content": "Bonjour"}])

    assert corps["enable_thinking"] is True
    assert corps.get("max_completion_tokens") == 250_000
    assert "max_tokens" not in corps


@pytest.mark.parametrize("modele", ["deepseek-flash", "deepseek-v4-flash", "deepseek-v4-pro"])
def test_deepseek_tres_eleve_suit_le_niveau_high_documente(modele):
    from app.services.providers.base import LLMConfig, LLMProvider
    from app.services.providers.deepseek import DeepSeekProvider

    fournisseur = DeepSeekProvider(LLMConfig(LLMProvider.DEEPSEEK, modele, effort="xhigh"), None)
    corps = fournisseur._build_request_body([{"role": "user", "content": "Bonjour"}])

    assert corps["reasoning_effort"] == "high"


def test_le_repli_openrouter_place_lingsante_apres_sa_tete():
    from app.services import modeles_catalogue as catalogue
    from app.services.token_tracker import TOKEN_PRICES

    modele = 'inclusionai/lingsante-3.1-air-vl'
    fiche = catalogue.CATALOGUE['openrouter']
    assert fiche.modeles[:3] == ('anthropic/claude-sonnet-4.6', 'stepfun/step-5', modele)
    assert fiche.fiches[modele].context_window == 131_072
    assert fiche.fiches[modele].limite_sortie_fournisseur == 32_768
    assert TOKEN_PRICES[modele] == {'input': .06, 'output': .18}


def test_le_repli_openrouter_inclut_solar_mini_apres_les_modeles_recommandes():
    from app.services import modeles_catalogue as catalogue

    modele = "upstage/solar-mini-4-5"
    openrouter = catalogue.CATALOGUE["openrouter"]
    assert openrouter.modeles[:4] == (
        "anthropic/claude-sonnet-4.6", "stepfun/step-5", "inclusionai/lingsante-3.1-air-vl", modele,
    )
    fiche = openrouter.fiches[modele]
    assert fiche.context_window == 524_288
    assert fiche.limite_sortie_fournisseur == 131_072
    assert fiche.effort is None
    assert catalogue.catalogue_pour_interface()["openrouter"][3]["id"] == modele


@pytest.mark.parametrize(
    ("jour", "entree", "sortie"),
    [(2, 0.01, 0.04), (3, 0.10, 0.40)],
)
def test_solar_mini_revient_au_tarif_affiche_a_la_fin_de_la_preversion(
    monkeypatch, jour, entree, sortie,
):
    from datetime import datetime

    from app.services import token_tracker

    class Horloge(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, jour, tzinfo=tz)

    monkeypatch.setattr(token_tracker, "datetime", Horloge)
    traceur = token_tracker.TokenTracker()
    modele = "upstage/solar-mini-4-5"
    assert traceur.tarif_connu(modele)
    assert traceur.estimate_cost(modele, 1_000_000, 0) == entree
    assert traceur.estimate_cost(modele, 0, 1_000_000) == sortie
