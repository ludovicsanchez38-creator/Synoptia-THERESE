"""Lot M1 (cycle 18, 9 octobre 2026) : modèles ajoutés, têtes inchangées.

Les chiffres viennent des fiches citées dans
docs/plans/2026-10-09-c18-m1-modeles.md. Aucun appel réseau.
"""

import json
from datetime import date, datetime

import httpx
import pytest
from app.services.modeles_catalogue import (
    fenetre_de_contexte,
    modeles_ordonnes,
    resoudre_effort,
)
from app.services.providers.anthropic import AnthropicProvider
from app.services.providers.base import LLMConfig, LLMProvider, ToolCall, ToolResult
from app.services.providers.gemini import GeminiProvider
from app.services.providers.grok import GrokProvider
from app.services.providers.mistral import MistralProvider
from app.services.token_tracker import TOKEN_PRICES, TokenLimits, TokenTracker

from tests.test_anthropic_blocs_de_reflexion import _flux, _outil, _reflexion, _sse
from tests.test_provider_tools import _collect, _FakeClient, _FakeStreamResponse

# Listes servies AVANT ce lot. Chacune doit rester, dans le même ordre relatif.
ANCIENS = {
    "anthropic": (
        "claude-opus-5-5",
        "claude-fable-5",
        "claude-opus-5",
        "claude-sonnet-5",
        "claude-haiku-4-5-20251001",
        "claude-opus-4-8",
        "claude-opus-4-7",
        "claude-opus-4-6",
        "claude-sonnet-4-6",
    ),
    "grok": (
        "grok-4.6",
        "grok-4.5",
        "grok-4.3",
        "grok-4.20-0309-reasoning",
        "grok-4.20-0309-non-reasoning",
    ),
    "gemini": (
        "gemini-3.7-flash",
        "gemini-3.1-pro-preview",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-2.5-pro",
        "gemini-2.5-flash",
    ),
    "mistral": (
        "mistral-medium-3-5",
        "mistral-medium-latest",
        "mistral-large-latest",
        "mistral-large-2512",
        "mistral-small-2603",
        "ministral-8b-2512",
        "ministral-3b-2512",
    ),
}

TETES = {
    "anthropic": "claude-opus-5-5",
    "openai": "gpt-6.2-sol",
    "gemini": "gemini-3.8-flash",
    "mistral": "mistral-5-0-flash",  # 0.92.1 : Mistral 5 Flash, préversion du 17/12/2026
    "grok": "grok-4.7",
}

ORDRE = {
    "anthropic": (
        "claude-opus-5-5",
        "claude-fable-5-2",
        "claude-fable-5-1",
        "claude-fable-5",
        "claude-opus-5",
        "claude-sonnet-5-5",
        "claude-sonnet-5",
        "claude-haiku-5-5",
        "claude-haiku-4-5-20251001",
        "claude-opus-4-8",
        "claude-opus-4-7",
        "claude-opus-4-6",
        "claude-sonnet-4-6",
    ),
    "grok": (
        "grok-4.7",
        "grok-4.6",
        "grok-4.5",
        "grok-4.3",
        "grok-4.20-0309-reasoning",
        "grok-4.20-0309-non-reasoning",
    ),
    "gemini": (
        "gemini-3.8-flash", "gemini-4-hydrogen", "gemini-4-neon", "gemini-4-carbon", "gemini-4-argon",
        "gemini-3.7-flash",
        "gemini-3.1-pro-preview",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-2.5-pro",
        "gemini-2.5-flash",
    ),
    "mistral": (
        "mistral-5-0-flash",
        "mistral-5-flash",
        "mistral-5-0-nano",
        "mistral-5-nano",
        "mistral-large-4-0",
        "mistral-medium-3-5",
        "mistral-medium-latest",
        "mistral-large-latest",
        "mistral-large-2512",
        "mistral-small-2603",
        "ministral-8b-2512",
        "ministral-3b-2512",
    ),
}

TARIFS = {
    "claude-fable-5-1": {"input": 10.00, "output": 50.00},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50},
    "grok-4.7": {"input": 2.00, "output": 6.00},
    "mistral-large-4-0": {"input": 0.70, "output": 2.10},
    "gemini-3.8-flash": {"input": 0.75, "output": 3.75},
}

OUTIL = [{
    "type": "function",
    "function": {"name": "lire", "description": "lit", "parameters": {"type": "object", "properties": {}}},
}]


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient()


def _garder_ordre(liste: list[str], anciens: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(modele for modele in liste if modele in anciens)


class TestCatalogueM1:
    def test_tetes_decidees_et_anciens_conserves_dans_le_meme_ordre(self):
        """Grok 4.7 et Gemini 3.8 Flash sont têtes. Les anciens gardent leur ordre."""
        for fournisseur, tete in TETES.items():
            liste = modeles_ordonnes(fournisseur)
            assert liste[0] == tete
            assert len(liste) == len(set(liste))
        for fournisseur, anciens in ANCIENS.items():
            assert _garder_ordre(modeles_ordonnes(fournisseur), anciens) == anciens

    def test_les_nouveaux_identifiants_prennent_la_place_prevue(self):
        for fournisseur, attendu in ORDRE.items():
            assert tuple(modeles_ordonnes(fournisseur)) == attendu
        grok = modeles_ordonnes("grok")
        assert "grok-4.7-fast" not in grok
        assert modeles_ordonnes("mistral").count("mistral-large-4-0") == 1

    def test_fenetres_et_plafonds_documentes(self):
        for modele in ("claude-fable-5-1", "claude-sonnet-5-5", "claude-haiku-5-5"):
            assert fenetre_de_contexte("anthropic", modele) == 1_000_000
            config = LLMConfig(LLMProvider.ANTHROPIC, modele)
            assert config.max_tokens == 128_000
        assert fenetre_de_contexte("anthropic", "claude-haiku-4-5-20251001") == 200_000
        assert LLMConfig(LLMProvider.ANTHROPIC, "claude-opus-5-5").max_tokens == 64_000

        assert fenetre_de_contexte("grok", "grok-4.7") == 500_000
        assert fenetre_de_contexte("grok", "grok-4.6") == 131_072
        # Ces deux lignes disaient max_tokens == 4096 dans « plafonds
        # documentés ». 4096 n'est pas sourcé : c'est le défaut produit.
        from app.services.modeles_catalogue import limite_sortie_fournisseur
        from app.services.providers.base import LIMITE_SORTIE_PRODUIT

        assert limite_sortie_fournisseur("grok-4.7") is None
        assert limite_sortie_fournisseur("mistral-large-4") is None
        assert LLMConfig(LLMProvider.GROK, "grok-4.7").max_tokens == LIMITE_SORTIE_PRODUIT
        assert LLMConfig(LLMProvider.MISTRAL, "mistral-large-4").max_tokens == LIMITE_SORTIE_PRODUIT

        assert fenetre_de_contexte("gemini", "gemini-3.8-flash") == 1_048_576
        assert fenetre_de_contexte("gemini", "gemini-3.7-flash") == 1_000_000
        assert LLMConfig(LLMProvider.GEMINI, "gemini-3.8-flash").max_tokens == 65_536

    def test_les_plafonds_publies_se_lisent(self):
        """128 000 pour les trois Claude et gpt-6.1-sol, 65 536 pour Gemini 3.8."""
        from app.services.modeles_catalogue import limite_sortie_fournisseur

        for modele in (
            "claude-fable-5-1",
            "claude-sonnet-5-5",
            "claude-haiku-5-5",
            "gpt-6.1-sol",
        ):
            assert limite_sortie_fournisseur(modele) == 128_000, modele
        assert limite_sortie_fournisseur("gemini-3.8-flash") == 65_536

    def test_efforts_traduits_sans_rien_inventer(self):
        for modele in ("claude-fable-5-1", "claude-sonnet-5-5", "claude-haiku-5-5"):
            assert resoudre_effort(modele, "xhigh") == "xhigh"
            assert resoudre_effort(modele, "max") == "max"
            assert resoudre_effort(modele, None) is None
        # Fable 5 garde sa table sans xhigh (hors demande).
        assert resoudre_effort("claude-fable-5", "xhigh") is None
        assert resoudre_effort("grok-4.7", "max") == "xhigh"
        assert resoudre_effort("grok-4.7", "high") == "high"
        assert resoudre_effort("gemini-3.8-flash", "max", "gemini") == "HIGH"
        assert resoudre_effort("gemini-3.8-flash", "minimal", "gemini") is None
        assert "mistral-large-4" not in modeles_ordonnes("mistral")
        assert resoudre_effort("mistral-large-4", "high", "mistral") is None


def _figer_le_jour(monkeypatch: pytest.MonkeyPatch, jour: date) -> None:
    """Fige l'horloge du compteur. La promo dépend du jour, pas du hasard."""

    class _Horloge(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ANN001
            return datetime(jour.year, jour.month, jour.day, tzinfo=tz)

    monkeypatch.setattr("app.services.token_tracker.datetime", _Horloge)


def _traceur_isole() -> TokenTracker:
    """Hors singleton : pas de lecture du fichier d'usage du processus."""
    traceur = object.__new__(TokenTracker)
    traceur._initialized = False
    traceur.__init__()
    return traceur


class TestPaliersDeLongueurM1:
    """Haiku 5.5 et Grok 4.7 : le palier long couvre toute la requête."""

    def test_haiku_55_reste_court_a_100_000_jetons_de_prompt(self):
        cout = _traceur_isole().estimate_cost("claude-haiku-5-5", 100_000, 1_000_000)
        assert cout == pytest.approx(100_000 / 1_000_000 * 0.10 + 0.50)

    def test_haiku_55_bascule_toute_la_requete_au_dela_de_100_000(self):
        cout = _traceur_isole().estimate_cost("claude-haiku-5-5", 100_001, 1_000_000)
        assert cout == pytest.approx(100_001 / 1_000_000 * 0.50 + 2.50)

    def test_haiku_55_prefixe_prend_le_meme_palier(self):
        cout = _traceur_isole().estimate_cost(
            "anthropic/claude-haiku-5-5", 100_001, 0,
        )
        assert cout == pytest.approx(100_001 / 1_000_000 * 0.50)

    def test_grok_47_reste_a_2_6_sous_200_000(self):
        cout = _traceur_isole().estimate_cost("grok-4.7", 199_999, 1_000_000)
        assert cout == pytest.approx(199_999 / 1_000_000 * 2.00 + 6.00)

    def test_grok_47_bascule_toute_la_requete_des_200_000(self):
        cout = _traceur_isole().estimate_cost("grok-4.7", 200_000, 1_000_000)
        assert cout == pytest.approx(200_000 / 1_000_000 * 4.00 + 12.00)

    def test_un_modele_sans_palier_ne_change_pas_a_un_million(self):
        cout = _traceur_isole().estimate_cost("claude-sonnet-5-5", 1_000_000, 1_000_000)
        assert cout == pytest.approx(12.00)

    def test_le_budget_voit_le_palier_long_avant_d_autoriser(self):
        traceur = _traceur_isole()
        traceur.set_limits(TokenLimits(
            max_input_tokens=10_000_000,
            max_output_tokens=10_000_000,
            daily_input_limit=100_000_000,
            daily_output_limit=100_000_000,
            monthly_budget_eur=0.03,
            warn_at_percentage=80,
        ))
        # Tarif court : 0,010 USD, sous le budget. Tarif long : 0,050 USD, au-dessus.
        resultat = traceur.check_limits(
            input_tokens=100_001, output_tokens=0, model="claude-haiku-5-5",
        )
        assert resultat["allowed"] is False, resultat

        traceur.set_limits(TokenLimits(
            max_input_tokens=10_000_000,
            max_output_tokens=10_000_000,
            daily_input_limit=100_000_000,
            daily_output_limit=100_000_000,
            monthly_budget_eur=0.60,
            warn_at_percentage=80,
        ))
        # Grok court : 0,40 USD. Grok long : 0,80 USD.
        grok = traceur.check_limits(
            input_tokens=200_000, output_tokens=0, model="grok-4.7",
        )
        assert grok["allowed"] is False, grok

    def test_les_paliers_citent_leur_fiche(self):
        import app.services.token_tracker as module

        paliers = getattr(module, "PALIERS_PROMPT", None)
        assert paliers is not None
        assert "haiku-5-5" in paliers["claude-haiku-5-5"][0].source
        assert "docs.x.ai" in paliers["grok-4.7"][0].source


class TestPromoMistralLarge4:
    """0,68 / 2,09 du 6 octobre inclus au 20 octobre exclu, puis 1,36 / 4,18.

    Le changelog dit « deux semaines à partir du 6 octobre », sans heure
    ni jour calendaire écrit. La fin retenue est le 20 octobre 2026, UTC.
    """

    def test_la_promo_couvre_le_6_octobre_et_la_veille_reste_au_tarif_barre(
        self, monkeypatch,
    ):
        traceur = _traceur_isole()
        _figer_le_jour(monkeypatch, date(2026, 10, 5))
        assert traceur.estimate_cost("mistral-large-4", 1_000_000, 1_000_000) == pytest.approx(
            1.36 + 4.18
        )
        _figer_le_jour(monkeypatch, date(2026, 10, 6))
        assert traceur.estimate_cost("mistral-large-4", 1_000_000, 1_000_000) == pytest.approx(
            0.68 + 2.09
        )

    def test_la_promo_tient_le_19_et_retombe_le_20(self, monkeypatch):
        traceur = _traceur_isole()
        _figer_le_jour(monkeypatch, date(2026, 10, 19))
        assert traceur.estimate_cost("mistral-large-4", 1_000_000, 0) == pytest.approx(0.68)
        _figer_le_jour(monkeypatch, date(2026, 10, 20))
        assert traceur.estimate_cost("mistral-large-4", 1_000_000, 0) == pytest.approx(1.36)

    def test_le_budget_voit_la_promo_avant_d_autoriser(self, monkeypatch):
        _figer_le_jour(monkeypatch, date(2026, 10, 9))
        traceur = _traceur_isole()
        traceur.set_limits(TokenLimits(
            max_input_tokens=10_000_000,
            max_output_tokens=10_000_000,
            daily_input_limit=100_000_000,
            daily_output_limit=100_000_000,
            monthly_budget_eur=1.00,
            warn_at_percentage=80,
        ))
        # Tarif barré : 1,36 USD, au-dessus du budget. Promo : 0,68 USD, en dessous.
        resultat = traceur.check_limits(
            input_tokens=1_000_000, output_tokens=0, model="mistral-large-4",
        )
        assert resultat["allowed"] is True, resultat

    def test_la_promo_cite_le_changelog(self):
        import app.services.token_tracker as module

        promos = getattr(module, "PROMOTIONS", None)
        assert promos is not None
        promo = promos["mistral-large-4"]
        assert promo.debut == date(2026, 10, 6)
        assert promo.fin == date(2026, 10, 20)
        assert "docs.mistral.ai" in promo.source

    def test_la_fin_du_20_octobre_est_une_hypothese_de_lecture(self):
        """Le changelog dit « deux semaines », sans heure de fin.

        Le 20 octobre à minuit UTC est une lecture, pas une heure publiée.
        Les dates ne bougent pas. Le tarif publié sera à revérifier ce jour-là.
        """
        import app.services.token_tracker as module

        promo = module.PROMOTIONS["mistral-large-4"]
        assert promo.hypothese is True
        assert promo.fin == date(2026, 10, 20)
        assert "hypothèse" in (promo.lecture or "").lower() or "hypothese" in (
            promo.lecture or ""
        ).lower()


class TestTarifsM1:
    def test_les_prix_documentes_ne_sont_ni_absents_ni_nuls(self, monkeypatch):
        # Hors promo : le couple de la grille est le tarif barré, pas le soldé.
        _figer_le_jour(monkeypatch, date(2026, 10, 20))
        traceur = object.__new__(TokenTracker)
        for modele, prix in TARIFS.items():
            assert TOKEN_PRICES.get(modele) == prix
            assert traceur.tarif_connu(modele) is True
            # 1 000 jetons : sous tous les seuils. L'ancien contrôle à un
            # million figeait le palier court pour Haiku 5.5 et Grok 4.7,
            # qui est le défaut corrigé. Le palier long a sa propre classe.
            cout = traceur.estimate_cost(modele, 1_000, 1_000)
            assert cout == pytest.approx((prix["input"] + prix["output"]) / 1_000)
            assert cout > 0


def _corps(provider, config):
    return provider(config, _client())._build_request_body(
        [{"role": "user", "content": "salut"}],
    )


def test_grok_47_et_mistral_large_4_omettent_un_plafond_non_source():
    """Pas de limite fournisseur chiffrée : le transport n'envoie pas 4096."""
    import app.services.modeles_catalogue as catalogue
    import app.services.providers.base as base

    grok = _corps(
        GrokProvider, LLMConfig(LLMProvider.GROK, "grok-4.7", api_key="x"),
    )
    mistral = _corps(
        MistralProvider, LLMConfig(LLMProvider.MISTRAL, "mistral-large-4", api_key="m"),
    )
    assert "max_tokens" not in grok
    assert "max_completion_tokens" not in grok
    assert "max_tokens" not in mistral

    limite = getattr(catalogue, "limite_sortie_fournisseur", None)
    assert limite is not None
    assert limite("grok-4.7") is None
    assert limite("mistral-large-4") is None
    assert getattr(base, "LIMITE_SORTIE_PRODUIT", None) == 4096
    assert LLMConfig(LLMProvider.GROK, "grok-4.7").max_tokens == base.LIMITE_SORTIE_PRODUIT

    force = _corps(
        GrokProvider,
        LLMConfig(LLMProvider.GROK, "grok-4.7", api_key="x", max_tokens=8000),
    )
    assert force["max_tokens"] == 8000
    ancien = _corps(
        GrokProvider, LLMConfig(LLMProvider.GROK, "grok-4.6", api_key="x"),
    )
    assert ancien["max_tokens"] == 4096


def test_grok_47_envoie_leffort_xhigh_et_les_outils():
    config = LLMConfig(LLMProvider.GROK, "grok-4.7", api_key="x", effort="max")
    corps = GrokProvider(config, _client())._build_request_body(
        [{"role": "user", "content": "salut"}],
        tools=OUTIL,
    )
    assert corps["model"] == "grok-4.7"
    assert corps["reasoning_effort"] == "xhigh"
    assert corps["tools"] == OUTIL
    assert corps["tool_choice"] == "auto"
    assert corps["temperature"] == 0.7


def test_gemini_38_envoie_le_niveau_sans_temperature_ni_minimal():
    config = LLMConfig(LLMProvider.GEMINI, "gemini-3.8-flash", api_key="g", effort="max")
    corps = GeminiProvider(config, _client())._build_request_body([], None, None)
    assert corps["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "HIGH"}
    assert "temperature" not in corps["generationConfig"]
    assert corps["generationConfig"]["maxOutputTokens"] == 65_536
    assert "MINIMAL" not in str(corps)


def test_mistral_large_4_n_envoie_pas_deffort():
    assert "mistral-large-4" not in modeles_ordonnes("mistral")
    config = LLMConfig(LLMProvider.MISTRAL, "mistral-large-4", api_key="m", effort="high")
    corps = MistralProvider(config, _client())._build_request_body(
        [{"role": "user", "content": "salut"}],
    )
    assert "reasoning_effort" not in corps
    assert corps["model"] == "mistral-large-4"


def test_haiku_55_n_envoie_ni_temperature_ni_top_p_ni_top_k():
    """Guide de migration Haiku 5.5 : retirer temperature, top_p et top_k.

    Le code n'envoie déjà pas top_p ni top_k. Il envoyait encore 0,7.
    """
    config = LLMConfig(LLMProvider.ANTHROPIC, "claude-haiku-5-5", api_key="k", effort="medium")
    corps = AnthropicProvider(config, _client())._build_request_body(
        "sys", [{"role": "user", "content": "salut"}], None,
    )
    assert "temperature" not in corps, corps.get("temperature")
    assert "top_p" not in corps
    assert "top_k" not in corps
    assert corps["output_config"] == {"effort": "medium"}


def test_haiku_45_garde_sa_temperature():
    config = LLMConfig(LLMProvider.ANTHROPIC, "claude-haiku-4-5-20251001", api_key="k")
    corps = AnthropicProvider(config, _client())._build_request_body(
        "sys", [{"role": "user", "content": "salut"}], None,
    )
    assert corps["temperature"] == 0.7


def test_sonnet_55_envoie_leffort_sans_echantillonnage_ni_tool_choice():
    config = LLMConfig(LLMProvider.ANTHROPIC, "claude-sonnet-5-5", api_key="k", effort="high")
    corps = AnthropicProvider(config, _client())._build_request_body(
        "sys", [{"role": "user", "content": "salut"}], OUTIL,
    )
    assert corps["output_config"] == {"effort": "high"}
    assert "temperature" not in corps
    assert "top_p" not in corps
    assert "top_k" not in corps
    assert "tool_choice" not in corps
    assert "thinking" not in corps
    assert corps["max_tokens"] == 128_000


@pytest.mark.asyncio
async def test_sonnet_55_rejoue_un_bloc_de_reflexion_entre_deux_outils():
    client = _FakeClient(_flux(
        _reflexion(0, "sig-a", "je cherche"),
        _outil(1, "tu_1", "lire", {"id": "1"}),
        _reflexion(2, "sig-b"),
        _outil(3, "tu_2", "ecrire", {"id": "2"}),
    ))
    config = LLMConfig(LLMProvider.ANTHROPIC, "claude-sonnet-5-5", api_key="k", effort="high")
    evenements = await _collect(
        AnthropicProvider(config, client).stream("sys", [{"role": "user", "content": "?"}], None)
    )
    appels = [e for e in evenements if e.type == "tool_call"]
    assert len(appels) == 2
    brut = appels[-1].assistant_content_brut
    assert [bloc["type"] for bloc in brut] == ["thinking", "tool_use", "thinking", "tool_use"]
    assert brut[2] == {"type": "thinking", "thinking": "", "signature": "sig-b"}
    assert not any(e.type == "text" and "je cherche" in (e.content or "") for e in evenements)

    suite = _FakeClient([_sse({"type": "message_stop"})])
    await _collect(AnthropicProvider(config, suite).continue_with_tool_results(
        "sys",
        [{"role": "user", "content": "?"}],
        assistant_content="",
        tool_calls=[
            ToolCall(id="tu_1", name="lire", arguments={"id": "1"}),
            ToolCall(id="tu_2", name="ecrire", arguments={"id": "2"}),
        ],
        tool_results=[
            ToolResult(tool_call_id="tu_1", result="ok"),
            ToolResult(tool_call_id="tu_2", result="ok"),
        ],
        tools=None,
        assistant_content_brut=brut,
    ))
    renvoye = suite.last_request["json"]
    assert "temperature" not in renvoye
    assert "top_p" not in renvoye
    assert "top_k" not in renvoye
    assert "tool_choice" not in renvoye
    assert renvoye["output_config"] == {"effort": "high"}
    assistant = [m for m in renvoye["messages"] if m["role"] == "assistant"][-1]
    assert assistant["content"] == brut


@pytest.mark.asyncio
async def test_mistral_large_4_fait_un_tour_doutil():
    """La fiche confirme le function calling : un appel, puis le résultat."""
    appel = {
        "choices": [{
            "delta": {
                "tool_calls": [{
                    "index": 0,
                    "id": "call_lire",
                    "function": {"name": "lire", "arguments": '{"id": "1"}'},
                }],
            },
            "finish_reason": None,
        }],
    }
    fin = {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}
    texte = {"choices": [{"delta": {"content": "lu"}, "finish_reason": None}]}
    client = _FakeClient(responses=[
        _FakeStreamResponse([
            f"data: {json.dumps(appel)}",
            f"data: {json.dumps(fin)}",
            "data: [DONE]",
        ]),
        _FakeStreamResponse([
            f"data: {json.dumps(texte)}",
            "data: [DONE]",
        ]),
    ])
    config = LLMConfig(LLMProvider.MISTRAL, "mistral-large-4", api_key="m", effort="high")
    provider = MistralProvider(config, client)
    evenements = await _collect(provider.stream(
        None, [{"role": "user", "content": "lis"}], OUTIL,
    ))
    appels = [e for e in evenements if e.type == "tool_call"]
    assert len(appels) == 1
    assert appels[0].tool_call.name == "lire"
    assert appels[0].tool_call.arguments == {"id": "1"}
    assert client.requests[0]["json"]["model"] == "mistral-large-4"
    assert client.requests[0]["json"]["tools"] == OUTIL
    assert "reasoning_effort" not in client.requests[0]["json"]

    suite = await _collect(provider.continue_with_tool_results(
        None,
        [{"role": "user", "content": "lis"}],
        assistant_content="",
        tool_calls=[appels[0].tool_call],
        tool_results=[ToolResult(tool_call_id="call_lire", result="ok")],
        tools=OUTIL,
    ))
    assert any(e.type == "text" and e.content == "lu" for e in suite)
    messages = client.last_request["json"]["messages"]
    assistant = next(m for m in messages if m["role"] == "assistant" and m.get("tool_calls"))
    assert assistant["tool_calls"][0]["function"]["name"] == "lire"
    outil = next(m for m in messages if m["role"] == "tool")
    assert outil["tool_call_id"] == "call_lire"
    assert outil["content"] == "ok"
    assert "reasoning_effort" not in client.last_request["json"]


@pytest.mark.asyncio
async def test_la_config_expose_leffort_reellement_transmis(client):
    """La puce lit effort_resolu : Large 4.0 reçoit le réglage choisi."""
    mistral = await client.post(
        "/api/config/llm",
        json={"provider": "mistral", "model": "mistral-large-4", "effort": "high"},
    )
    assert mistral.status_code == 200
    assert mistral.json()["effort"] == "high"
    assert mistral.json()["model"] == "mistral-large-4-0"
    assert mistral.json()["effort_resolu"] == "high"

    haiku = await client.post(
        "/api/config/llm",
        json={"provider": "anthropic", "model": "claude-haiku-5-5", "effort": "high"},
    )
    assert haiku.status_code == 200
    assert haiku.json().get("effort_resolu", "ABSENT") == "high"
    relu = await client.get("/api/config/llm")
    assert relu.json().get("effort_resolu", "ABSENT") == "high"


def test_les_agents_recoivent_les_modeles_a_outils_documentes():
    from app.services.agents.config import AVAILABLE_MODELS, AgentConfig

    par_id = {m["id"]: m for m in AVAILABLE_MODELS}
    for identifiant in (
        "claude-fable-5-1",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
        "grok-4.7",
        "gemini-3.8-flash",
    ):
        assert identifiant in par_id
        assert par_id[identifiant].get("recommended") is not True
    assert "mistral-large-4" not in par_id
    assert par_id["mistral-large-4-0"].get("recommended") is not True
    assert "grok-4.7-fast" not in par_id
    assert sum(1 for m in AVAILABLE_MODELS if m.get("recommended")) == 1
    premiers = {}
    for modele in AVAILABLE_MODELS:
        premiers.setdefault(modele["provider"], modele["id"])
    assert premiers["grok"] == "grok-4.7"
    assert premiers["gemini"] == "gemini-3.8-flash"
    assert premiers["openai"] == "gpt-6.2-sol"
    assert premiers["anthropic"] == "claude-opus-5-5"
    assert premiers["mistral"] == "mistral-5-0-flash"
    assert par_id["mistral-medium-3-5"]["name"] == "Mistral Medium 3.5"
    assert AgentConfig(id="a", name="a", description="a").default_model == "claude-sonnet-4-6"
