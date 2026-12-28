"""Le service d'IA lâche en route : la réponse coupée se dit, dans le fil aussi, et la phrase dit quoi faire (relecture des pannes, 28/12/2026)."""
import json

import httpx
import pytest
from app.models.database import get_session_context
from app.routers import chat
from app.services import http_client
from app.services.cartes_au_retour import AVIS
from app.services.llm import LLMService, _is_provider_outage
from app.services.providers.anthropic import AnthropicProvider
from app.services.providers.base import (
    FluxInterrompu,
    LignesDuFlux,
    LLMConfig,
    LLMProvider,
    code_de_la_panne,
    message_fournisseur_pour_ecran,
)
from app.services.providers.gemini import GeminiProvider
from app.services.providers.deepseek import DeepSeekProvider
from app.services.providers.infomaniak import InfomaniakProvider
from app.services.providers.mistral import MistralProvider
from app.services.providers.ollama import OllamaProvider
from app.services.providers.openrouter import OpenRouterProvider
from app.services.providers.perplexity import PerplexityProvider
from app.services.providers.synthetic import SyntheticProvider
from app.services.tool_confirmations import pop_pending

from tests.test_chat_contact_puis_tache import flux_outils
from tests.test_chat_tool_confirmation import _parse_chunks

DEBUT = "Voici tes impayés : Martin, Vidal"
FOURNISSEURS = {
    "deepseek": (LLMProvider.DEEPSEEK, DeepSeekProvider, "deepseek-chat"),
    "infomaniak": (LLMProvider.INFOMANIAK, InfomaniakProvider, "mixtral"),
    "perplexity": (LLMProvider.PERPLEXITY, PerplexityProvider, "sonar"),
    "mistral": (LLMProvider.MISTRAL, MistralProvider, "mistral-large-latest"),
    "synthetic": (LLMProvider.SYNTHETIC, SyntheticProvider, "syn:large:text"),
    "anthropic": (LLMProvider.ANTHROPIC, AnthropicProvider, "claude-sonnet-5-5"),
    "gemini": (LLMProvider.GEMINI, GeminiProvider, "gemini-3-flash"),
    "openrouter": (LLMProvider.OPENROUTER, OpenRouterProvider, "mistralai/mistral-large"),
    "ollama": (LLMProvider.OLLAMA, OllamaProvider, "qwen3:8b"),
}


def _d(objet):
    return f"data: {json.dumps(objet)}\n\n"


def texte(f):
    return {
        "anthropic": _d({"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})
        + _d({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": DEBUT}}),
        "gemini": _d({"candidates": [{"content": {"parts": [{"text": DEBUT}]}}]}),
        "ollama": json.dumps({"message": {"content": DEBUT}, "done": False}) + "\n",
    }.get(f, _d({"choices": [{"delta": {"content": DEBUT}, "finish_reason": None}]}))


def fin(f):
    return {
        "anthropic": _d({"type": "message_delta", "delta": {"stop_reason": "end_turn"}}) + _d({"type": "message_stop"}),
        "gemini": _d({"candidates": [{"content": {"parts": []}, "finishReason": "STOP"}]}),
        "ollama": json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop"}) + "\n",
    }.get(f, _d({"choices": [{"delta": {}, "finish_reason": "stop"}]}))


def surcharge(f):
    if f == "anthropic":
        return "event: error\n" + _d({"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})
    if f == "ollama":
        return json.dumps({"error": "llama runner process has terminated"}) + "\n"
    return _d({"error": {"message": "Overloaded", "code": 503}})


async def demander(client, monkeypatch, f, corps):
    fournisseur, classe, modele = FOURNISSEURS[f]
    await client.post("/api/consents", json={"purpose": "llm", "provider": f, "granted": True, "text_version": "3",
                                             "data_categories": ["messages", "contexte utile"]})
    await client.post("/api/config/preferences", json={"key": "auto_extract_entities", "value": False, "category": "memory"})

    def repondre(requete):
        if f == "ollama" and not requete.url.path.endswith("/api/chat"):
            return httpx.Response(200, json={"capabilities": [], "model_info": {}})
        return httpx.Response(200, text=corps, headers={"Content-Type": "text/event-stream"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(repondre)) as transport:
        config = LLMConfig(fournisseur, modele, api_key="identifiant-fictif", base_url="http://127.0.0.1:11434" if f == "ollama" else None)
        service = LLMService(config)
        service._provider = classe(config, client=transport)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)
        rep = await client.post("/api/chat/send", json={"message": "Qui me doit de l'argent ?", "include_memory": False, "stream": True})
    evenements = _parse_chunks(rep.text.splitlines())
    fil = next(e["conversation_id"] for e in evenements if e.get("conversation_id"))
    garde = [m["content"] for m in (await client.get(f"/api/chat/conversations/{fil}/messages")).json() if m["role"] == "assistant"]
    return evenements, garde


@pytest.mark.parametrize("panne", ["fermé sans le dire", "surchargé en route"])
@pytest.mark.parametrize("f", FOURNISSEURS)
async def test_un_debut_de_liste_ne_passe_pas_pour_une_reponse_entiere(client, monkeypatch, f, panne):
    evenements, garde = await demander(client, monkeypatch, f, texte(f) + (surcharge(f) if panne == "surchargé en route" else ""))
    lu = "".join(e["content"] for e in evenements if e["type"] == "text")
    assert lu.startswith(DEBUT) and chat.REPONSE_COUPEE in lu
    erreur, = [e["content"] for e in evenements if e["type"] == "error"]
    assert "(" not in erreur.replace("(erreur 503)", "").replace("(erreur 529)", "").replace(f"({FOURNISSEURS[f][2]})", "")
    # Au rechargement aussi, et le modèle la relit coupée.
    message, = garde
    assert message.startswith(DEBUT) and message.endswith(chat.REPONSE_COUPEE)


@pytest.mark.parametrize("f", FOURNISSEURS)
async def test_une_reponse_finie_reste_telle_quelle(client, monkeypatch, f):
    evenements, garde = await demander(client, monkeypatch, f, texte(f) + fin(f))
    assert garde == [DEBUT] and not [e for e in evenements if e["type"] == "error"]


@pytest.mark.parametrize("avant", ["", "Je prépare ça."])
async def test_la_carte_posee_avant_la_panne_garde_son_lien_au_fil(client, monkeypatch, avant):
    """L'écran cesse de lire à l'erreur. Sans texte, la demande restait sans réponse ; la carte perdue ensuite ne se signalait pas."""
    appels = []

    def repondre(_requete):
        appels.append(1)
        if len(appels) > 1:
            return httpx.Response(500, json={})
        debut = _d({"choices": [{"delta": {"content": avant}}]}) if avant else ""
        return httpx.Response(200, text=debut + flux_outils(LLMProvider.SYNTHETIC, [("create_task", {"title": "Commander le carrelage"})]),
                              headers={"Content-Type": "text/event-stream"})

    await client.post("/api/consents", json={"purpose": "llm", "provider": "synthetic", "granted": True, "text_version": "3",
                                             "data_categories": ["messages", "contexte utile"]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(repondre)) as transport:
        config = LLMConfig(LLMProvider.SYNTHETIC, "syn:large:text", api_key="identifiant-fictif")
        service = LLMService(config)
        service._provider = SyntheticProvider(config, client=transport)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)
        async with get_session_context() as session:
            rep = await chat.send_message(chat.ChatRequest(message="Ajoute une tâche pour commander le carrelage", include_memory=False, stream=True), session)
            lignes = []
            async for bloc in rep.body_iterator:
                lignes += bloc.splitlines()
                if '"type": "error"' in bloc:
                    await rep.body_iterator.aclose()
                    break
    evenements = _parse_chunks(lignes)
    fil = next(e["conversation_id"] for e in evenements if e.get("conversation_id"))
    carte, = [e["confirmation"]["confirmation_id"] for e in evenements if e["type"] == "confirmation_required"]

    async def lire():
        return [m["content"] for m in (await client.get(f"/api/chat/conversations/{fil}/messages")).json() if m["role"] == "assistant"]

    message, = await lire()
    assert message.startswith(avant or "Une action attend ta confirmation") and "plus disponible" not in message
    assert pop_pending(carte, fil=fil)  # le moteur redémarre : la carte n'existe plus
    message, = await lire()
    assert message.endswith(AVIS)


@pytest.mark.parametrize("ligne", [
    'data: {"choices":[{"delta":{"content":"Écris {\\"error\\": \\"x\\"} puis \\"finish_reason\\": \\"stop\\""}}]}',
    'data: {"choices":[{"delta":{"content":"error"},"error":null}]}',
])
async def test_un_texte_qui_parle_d_erreur_n_en_est_pas_une(ligne):
    class Reponse:
        async def aiter_lines(self):
            yield ligne
            yield "data: [DONE]"

    assert [x async for x in LignesDuFlux(Reponse())] == [ligne, "data: [DONE]"]


async def test_sans_surveillance_le_debat_lit_comme_avant():
    class Reponse:
        async def aiter_lines(self):
            yield texte("synthetic").strip()

    assert len([x async for x in LignesDuFlux(Reponse(), surveiller=False)]) == 1
    with pytest.raises(FluxInterrompu):
        [x async for x in LignesDuFlux(Reponse())]


@pytest.mark.parametrize(("brut", "attendu"), [
    ("Erreur réseau vers le service d'IA (ConnectTimeout)", "Vérifie ta connexion Internet"),
    ("Erreur réseau vers le service d'IA (ReadTimeout)", "choisis un autre modèle"),
    ("Erreur réseau vers le service d'IA (FluxInterrompu)", "a été interrompue"),
    ("Erreur réseau vers Ollama (ConnectTimeout). Vérifie que le service est lancé.", "Ollama ne répond pas"),
    ("Erreur interne du service d'IA (KeyError)", "illisible"),
    ("Requête refusée par le service d'IA (402).", "crédit"),
    ("Requête refusée par le service d'IA (413).", "trop longue"),
    ("Requête refusée par le service d'IA (400).", "ouvre une nouvelle conversation"),
    ("Le service OpenRouter est momentanément indisponible (API error: 500).", "Réessaie dans un moment"),
])
def test_la_phrase_dit_quoi_faire_sans_nom_technique(brut, attendu):
    phrase = message_fournisseur_pour_ecran(brut)
    assert attendu in phrase and "Error" not in phrase and "Timeout" not in phrase and "Flux" not in phrase and "API" not in phrase


async def test_une_horloge_fausse_ne_se_dit_pas_panne_d_internet():
    """L'ordinateur croit être en 2019 : tous les certificats sont refusés, et la box n'y est pour rien."""
    def refuser(_requete):
        raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate is not yet valid (_ssl.c:1032)")

    async with http_client._Client(transport=httpx.MockTransport(refuser)) as reseau:
        fournisseur = MistralProvider(LLMConfig(LLMProvider.MISTRAL, "mistral-large-latest", api_key="identifiant-fictif"), client=reseau)
        erreur, = [e async for e in fournisseur.stream(None, [{"role": "user", "content": "Bonjour"}])]
    phrase = message_fournisseur_pour_ecran(erreur.content)
    assert "la date et l’heure de ton ordinateur" in phrase and "Certificat" not in phrase
    assert _is_provider_outage(erreur.content)


def test_les_pannes_du_flux_restent_comptees():
    assert code_de_la_panne({"type": "error", "error": {"type": "overloaded_error"}}) == 529
    assert code_de_la_panne({"error": {"code": "429"}}) == 429 and code_de_la_panne({"error": "x"}) == 502
    assert _is_provider_outage("Erreur réseau vers le service d'IA (FluxInterrompu)")
