"""Parcours Synthetic par l'API publique avec flux HTTP simulé."""

import json

import httpx
import pytest

MODELE = "hf:moonshotai/Kimi-K3.1-Pro"
ALIAS = "syn:large:text"
MODELE_TOURNANT = "hf:example/Modele-test"
FLASH_1214 = "hf:deepseek-ai/DeepSeek-V4.1-Flash-1214"
ERGO = "hf:Amazon-FMR/Ergo"
CLE_FICTIVE = "cle-fictive-pour-le-test"
API = "https://api.synthetic.new/openai/v1"
OUTIL = "search_invoices"


def _flux_sse(*charges):
    return "".join(f"data: {json.dumps(c)}\n\n" for c in charges) + "data: [DONE]\n\n"


@pytest.mark.asyncio
async def test_synthetic_de_la_cle_au_rejeu_outil_par_les_routes_publiques(client, monkeypatch):
    from app.routers import config as routes_config
    from app.services import http_client, llm
    from app.services.modeles_catalogue import libelle_modele

    from tests.test_routers_invoices import _create_contact, _create_invoice

    contact_id = await _create_contact(client)
    facture = await _create_invoice(client, contact_id)
    reference = facture["invoice_number"]
    appels = []

    def fournir(request):
        if str(request.url) == f"{API}/models":
            assert request.method == "GET"
            assert "authorization" not in request.headers
            return httpx.Response(200, json={"data": [
                {"id": MODELE_TOURNANT}, {"id": MODELE}, {"id": ALIAS},
            ]})
        if request.url.path == "/api/tags":
            return httpx.Response(503)
        assert str(request.url) == f"{API}/chat/completions"
        assert request.headers["authorization"] == f"Bearer {CLE_FICTIVE}"
        corps = json.loads(request.content)
        appels.append(corps)
        assert corps["model"] == MODELE
        assert corps["stream"] is True
        if len(appels) == 1:
            assert OUTIL in {outil["function"]["name"] for outil in corps["tools"]}
            flux = _flux_sse(
                {"choices": [{"delta": {"tool_calls": [{
                    "index": 0,
                    "id": "r_facture",
                    "type": "function",
                    "function": {"name": OUTIL, "arguments": json.dumps({"query": reference})},
                }]}}]},
                {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
            )
        else:
            assert any(
                m["role"] == "tool" and m["tool_call_id"] == "r_facture" and reference in m["content"]
                for m in corps["messages"]
            )
            flux = _flux_sse(
                {"choices": [{"delta": {"content": "Recherche Synthetic terminée."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            )
        return httpx.Response(200, text=flux, headers={"content-type": "text/event-stream"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(fournir)) as fournisseur:
        async def get_client():
            return fournisseur

        monkeypatch.setattr(llm, "_llm_service", None)
        monkeypatch.setattr(http_client, "get_http_client", get_client)
        monkeypatch.setattr(routes_config, "get_http_client", get_client)

        pose = await client.post("/api/config/api-key", json={"provider": "synthetic", "api_key": CLE_FICTIVE})
        assert pose.status_code == 200, pose.text
        configuration = await client.get("/api/config/")
        assert configuration.json()["api_keys"]["synthetic"] is True
        verification = await client.post("/api/config/api-key/verifier", json={"provider": "synthetic"})
        assert verification.json()["etat"] == "non_verifiable"

        liste = await client.get("/api/config/llm/models/synthetic")
        assert liste.status_code == 200, liste.text
        assert {MODELE, ALIAS, MODELE_TOURNANT} <= set(liste.json()["models"])
        for identifiant in (ALIAS, MODELE):
            selection = await client.post("/api/config/llm", json={"provider": "synthetic", "model": identifiant})
            assert selection.status_code == 200, selection.text
            assert selection.json()["model"] == identifiant
            assert selection.json()["consent_provider"] == "synthetic"
            monkeypatch.setattr(llm, "_llm_service", None)
            assert (await client.get("/api/config/llm")).json()["model"] == identifiant

        assert libelle_modele(MODELE) == "Kimi K3.1 Pro"
        assert libelle_modele(ALIAS) == "Grand modèle texte (Synthetic)"
        export = await client.get("/api/data/export")
        assert export.status_code == 200, export.text
        preferences = {p["key"]: p["value"] for p in export.json()["preferences"]}
        assert preferences["llm_model"] == MODELE
        assert preferences["llm_provider"] == "synthetic"
        assert CLE_FICTIVE not in export.text

        # Le compteur ci-dessous mesure les appels du dialogue. L’extraction
        # de mémoire a ses propres tests et peut partir après la fin du flux.
        extraction = await client.post("/api/config/preferences", json={
            "key": "auto_extract_entities", "value": False, "category": "memory",
        })
        assert extraction.status_code == 200, extraction.text

        demande = {"message": f"Cherche la facture {reference}.", "stream": True}
        autre = await client.post("/api/consents", json={
            "purpose": "documents", "provider": "openai", "granted": True, "text_version": "3",
        })
        assert autre.status_code == 200, autre.text
        refuse = await client.post("/api/chat/send", json=demande)
        assert not appels, refuse.text
        assert "accord" in refuse.text.lower()

        accord = await client.post("/api/consents", json={
            "purpose": "documents", "provider": "synthetic", "granted": True, "text_version": "3",
        })
        assert accord.status_code == 200, accord.text
        reponse = await client.post("/api/chat/send", json=demande)
        assert reponse.status_code == 200, reponse.text
        evenements = [
            json.loads(ligne.removeprefix("data: "))
            for ligne in reponse.text.splitlines() if ligne.startswith("data: ")
        ]
        assert len(appels) == 2, [(e["type"], e.get("content")) for e in evenements]
        assert any(e["type"] == "tool_result" and OUTIL in e["content"] for e in evenements)
        assert any(e["type"] == "text" and e["content"] == "Recherche Synthetic terminée." for e in evenements)


@pytest.mark.asyncio
async def test_synthetic_replie_son_catalogue_si_le_service_ne_repond_pas(client, monkeypatch):
    from app.routers import config as routes_config

    def indisponible(request):
        assert str(request.url) == f"{API}/models"
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(indisponible)) as fournisseur:
        async def get_client():
            return fournisseur

        monkeypatch.setattr(routes_config, "get_http_client", get_client)
        liste = await client.get("/api/config/llm/models/synthetic")

    assert liste.status_code == 200
    assert liste.json()["models"][0] == ALIAS
    assert liste.json()["models"][1] == "hf:thinkingmachines/Inkling-2-Mini"
    modeles = [m for m in liste.json()["models"] if m.startswith("hf:")]
    assert len(modeles) == 10
    assert "hf:deepseek-ai/DeepSeek-V4.1-Flash-1017" in modeles
    assert FLASH_1214 in modeles
    assert ERGO in modeles


@pytest.mark.parametrize("modele", [FLASH_1214, ERGO])
def test_synthetic_fenetre_sortie_du_16_decembre(modele):
    from app.services.modeles_catalogue import limite_sortie_fournisseur
    from app.services.providers.base import LLMConfig, LLMProvider

    config = LLMConfig(provider=LLMProvider.SYNTHETIC, model=modele, effort="medium")
    assert config.context_window == 524_288
    assert config.max_tokens == limite_sortie_fournisseur(modele) == 65_536
    assert config.effort_resolu is None  # Niveaux acceptés non documentés dans le relevé.


@pytest.mark.parametrize(("modele", "entree", "sortie"), [
    (FLASH_1214, 0.60, 1.20),
    (ERGO, 1.00, 3.00),
])
def test_synthetic_tarifs_du_16_decembre(modele, entree, sortie):
    from app.services.token_tracker import get_token_tracker

    compteur = get_token_tracker()
    assert compteur.tarif_connu(modele)
    assert compteur.estimate_cost(modele, 1_000_000, 0) == entree
    assert compteur.estimate_cost(modele, 0, 1_000_000) == sortie


@pytest.mark.asyncio
@pytest.mark.parametrize(("base", "statut"), [(None, 200), ("https://api.synthetic.new/v1/", 404)])
async def test_synthetic_utilise_la_base_declaree_sans_essayer_un_autre_endpoint(base, statut):
    from app.services.providers.base import LLMConfig, LLMProvider
    from app.services.providers.synthetic import SyntheticProvider

    urls = []

    def fournir(request):
        urls.append(str(request.url))
        if str(request.url) == f"{API}/chat/completions":
            return httpx.Response(200, text=_flux_sse(
                {"choices": [{"delta": {"content": "Réponse de contrôle."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ))
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(fournir)) as client:
        config = LLMConfig(LLMProvider.SYNTHETIC, ALIAS, base_url=base)
        fournisseur = SyntheticProvider(config, client)
        flux = [e async for e in fournisseur.stream(None, [{"role": "user", "content": "Bonjour"}])]

    assert urls == [f"{(base or API).rstrip('/')}/chat/completions"]
    attendu = "text" if statut == 200 else "error"
    assert flux[0].type == attendu


def test_inkling_et_son_alias_reprennent_la_fiche_synthetic():
    from app.services import modeles_catalogue as catalogue
    from app.services.token_tracker import TOKEN_PRICES

    modele = 'hf:thinkingmachines/Inkling-2-Mini'
    alias = 'syn:small:vision'
    fiche = catalogue.CATALOGUE['synthetic']
    assert fiche.modeles[:2] == ('syn:large:text', modele)
    for identifiant in (modele, alias):
        specification = fiche.fiches[identifiant]
        assert specification.context_window == 1_024_000
        assert specification.limite_sortie_fournisseur == 65_536
        assert catalogue.resoudre_effort(identifiant, 'xhigh') == 'xhigh'
        assert TOKEN_PRICES[identifiant] == {'input': .08, 'output': .40}
