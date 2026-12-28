"""0.92.1 : Mistral 5 Flash et Mistral 5 Nano, préversion publique du 17/12/2026.

Sources : https://mistral.ai/news/mistral-5/ (prix),
https://docs.mistral.ai/models/mistral-5-flash et
https://docs.mistral.ai/models/mistral-5-nano (« Public Preview », « v 5.0 »,
deux identifiants chacun, « Context window 1M », « Max output 256K »,
« Function Calling »). La page Reasoning ne cite aucun de ces identifiants.

Mistral 5 Flash devient le défaut Mistral. Une préférence déjà enregistrée
sur un autre modèle ne bouge pas. L'API refuse la température de THÉRÈSE
(« temperature is controlled by reasoning_effort for this model; omit it or
use 1.0. ») : le paramètre n'est plus envoyé à ces quatre identifiants.
"""

import json
from pathlib import Path

import httpx
import pytest
from app.services.modeles_catalogue import (
    fenetre_de_contexte,
    frontier,
    libelle_modele,
    limite_sortie_fournisseur,
    max_tokens_recommande,
    modeles_ordonnes,
    resoudre_effort,
    temperature_refusee,
)
from app.services.providers.base import LIMITE_SORTIE_PRODUIT, LLMConfig, LLMProvider
from app.services.providers.mistral import MistralProvider

RACINE = Path(__file__).resolve().parents[1]
MISTRAL_5 = ("mistral-5-0-flash", "mistral-5-flash", "mistral-5-0-nano", "mistral-5-nano")


def test_les_deux_modeles_entrent_sous_leurs_deux_identifiants_en_tete():
    assert modeles_ordonnes("mistral")[:4] == list(MISTRAL_5)
    for modele in MISTRAL_5:
        assert modeles_ordonnes("mistral").count(modele) == 1


def test_mistral_5_flash_est_le_defaut_et_large_4_0_reste_propose():
    assert frontier("mistral") == "mistral-5-0-flash"
    assert "mistral-large-4-0" in modeles_ordonnes("mistral")
    assert "mistral-large-4" not in modeles_ordonnes("mistral")


@pytest.mark.parametrize("modele", MISTRAL_5)
def test_fiche_publiee_contexte_sortie_sans_effort(modele):
    assert fenetre_de_contexte("mistral", modele) == 1_000_000
    assert limite_sortie_fournisseur(modele) == 256_000
    # La page Reasoning ne cite pas ces identifiants : rien n'est envoyé.
    for effort in ("low", "medium", "high", "max"):
        assert resoudre_effort(modele, effort, "mistral") is None


@pytest.mark.parametrize("modele", MISTRAL_5)
def test_le_plafond_de_sortie_couvre_la_reflexion(modele):
    """Mistral 5 raisonne sans qu'on le demande et son plafond de sortie
    couvre la réflexion et le texte. Essai réel du 18/12/2026 sur une tâche
    en plusieurs étapes : à 4 096 jetons, 12 réponses sur 59 finissaient en
    « length », dont 8 avec 4 095 jetons de réflexion et pas un caractère de
    texte. Le plafond par défaut suit donc la recommandation du catalogue."""
    assert max_tokens_recommande(modele) == 65_536
    assert LLMConfig(LLMProvider.MISTRAL, modele).max_tokens == 65_536
    # Un plafond explicite, autre que le défaut du produit, l'emporte.
    assert LLMConfig(LLMProvider.MISTRAL, modele, max_tokens=2_000).max_tokens == 2_000


@pytest.mark.parametrize("modele", ["mistral-large-4-0", "mistral-large-4", "mistral-medium-3-5"])
def test_les_autres_modeles_mistral_gardent_le_plafond_du_produit(modele):
    assert max_tokens_recommande(modele) is None
    assert LLMConfig(LLMProvider.MISTRAL, modele).max_tokens == LIMITE_SORTIE_PRODUIT


def test_un_plafond_demande_au_dela_de_256k_est_ramene_au_plafond_publie():
    from app.services.providers.base import plafond_sortie_a_envoyer

    assert plafond_sortie_a_envoyer("mistral-5-0-flash", LIMITE_SORTIE_PRODUIT) == LIMITE_SORTIE_PRODUIT
    assert plafond_sortie_a_envoyer("mistral-5-0-flash", 300_000) == 256_000


@pytest.mark.parametrize(
    ("modele", "entree", "sortie"),
    [
        ("mistral-5-0-flash", 0.21, 0.60),
        ("mistral-5-flash", 0.21, 0.60),
        ("mistral-5-0-nano", 0.105, 0.30),
        ("mistral-5-nano", 0.105, 0.30),
    ],
)
def test_prix_de_l_annonce_en_dollars_par_million(modele, entree, sortie):
    from app.services.token_tracker import TOKEN_PRICES, TokenTracker

    assert TOKEN_PRICES[modele] == {"input": entree, "output": sortie}
    # Hors singleton : pas de lecture du fichier d'usage du processus.
    traceur = object.__new__(TokenTracker)
    traceur._initialized = False
    traceur.__init__()
    assert traceur.estimate_cost(modele, 1_000_000, 1_000_000) == pytest.approx(entree + sortie)


def test_les_agents_recoivent_les_quatre_identifiants_sans_pastille():
    from app.services.agents.config import AVAILABLE_MODELS

    par_id = {m["id"]: m for m in AVAILABLE_MODELS}
    for modele in MISTRAL_5:
        assert par_id[modele]["provider"] == "mistral"
        assert par_id[modele].get("recommended") is not True
    assert par_id["mistral-5-0-flash"]["name"] == libelle_modele("mistral-5-0-flash") == "Mistral 5.0 Flash"
    assert par_id["mistral-5-nano"]["name"] == libelle_modele("mistral-5-nano") == "Mistral 5 Nano"


def test_le_catalogue_de_l_interface_est_regenere_avec_la_nouvelle_tete():
    contenu = json.loads(
        (RACINE / "src/frontend/src/lib/modelesCatalogue.generated.json").read_text(encoding="utf-8")
    )
    assert [m["id"] for m in contenu["mistral"]][:4] == list(MISTRAL_5)


def _corps(modele: str) -> dict:
    config = LLMConfig(LLMProvider.MISTRAL, modele, api_key="m", temperature=0.7)
    return MistralProvider(config, httpx.AsyncClient())._build_request_body(
        [{"role": "user", "content": "test"}], None
    )


@pytest.mark.parametrize("modele", MISTRAL_5)
def test_la_temperature_n_est_pas_envoyee_a_mistral_5(modele):
    assert temperature_refusee(modele)
    corps = _corps(modele)
    assert "temperature" not in corps
    assert "reasoning_effort" not in corps
    assert corps["max_tokens"] == 65_536  # le plafond recommandé part bien dans le corps


@pytest.mark.parametrize("modele", ["mistral-large-4-0", "mistral-medium-3-5", "mistral-small-2603"])
def test_les_autres_modeles_mistral_gardent_leur_temperature(modele):
    assert not temperature_refusee(modele)
    assert _corps(modele)["temperature"] == 0.7


class TestLaPreferenceEnregistreeNeBougePas:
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

    def test_mistral_choisi_sans_modele_recoit_mistral_5_flash(self, client, monkeypatch):
        from app.services.llm import LLMService

        self._poser_preference("llm_provider", "mistral")
        monkeypatch.setenv("MISTRAL_API_KEY", "m-test")
        config = LLMService()._default_config()
        assert config.provider.value == "mistral"
        assert config.model == "mistral-5-0-flash"
        assert config.context_window == 1_000_000

    @pytest.mark.parametrize("modele", ["mistral-large-4-0", "mistral-medium-3-5", "mistral-large-4"])
    def test_un_modele_deja_choisi_est_garde(self, client, monkeypatch, modele):
        from app.services.llm import LLMService, get_llm_service_for_provider

        self._poser_preference("llm_provider", "mistral")
        self._poser_preference("llm_model", modele)
        monkeypatch.setenv("MISTRAL_API_KEY", "m-test")
        attendu = "mistral-large-4-0" if modele == "mistral-large-4" else modele
        assert LLMService()._default_config().model == attendu
        service = get_llm_service_for_provider("mistral")
        assert service is not None and service.config.model == attendu

    def test_le_demarrage_ne_reecrit_pas_une_preference_large_4_0(self, tmp_path):
        import sqlite3

        from app.models.database import apply_adhoc_migrations

        chemin = tmp_path / "therese.db"
        conn = sqlite3.connect(chemin)
        conn.execute(
            "CREATE TABLE preferences (id TEXT PRIMARY KEY, key TEXT UNIQUE, value TEXT, "
            "category TEXT, created_at TEXT, updated_at TEXT)"
        )
        conn.executemany(
            "INSERT INTO preferences (id, key, value, category) VALUES (?, ?, ?, 'llm')",
            [("1", "llm_provider", "mistral"), ("2", "llm_model", "mistral-large-4-0"), ("3", "llm_effort", "high")],
        )
        conn.commit()
        conn.close()

        apply_adhoc_migrations(chemin)

        conn = sqlite3.connect(chemin)
        lignes = dict(conn.execute("SELECT key, value FROM preferences").fetchall())
        conn.close()
        assert lignes == {"llm_provider": "mistral", "llm_model": "mistral-large-4-0", "llm_effort": "high"}
