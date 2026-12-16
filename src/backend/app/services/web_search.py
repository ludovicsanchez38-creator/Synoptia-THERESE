"""
THÉRÈSE v2 - Web Search Service

Provides web search capabilities for LLMs.
Supports Brave Search (with API key) and DuckDuckGo (free fallback).
"""

import importlib.util
import logging
import re
from dataclasses import dataclass
from typing import Any, Literal

import httpx

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    """A single search result."""
    title: str
    url: str
    snippet: str
    source: str = "duckduckgo"


@dataclass
class SearchResponse:
    """Response from a web search."""
    query: str
    results: list[SearchResult]
    total_results: int
    # B-444 : « aucun résultat » et « la recherche n'a pas pu se faire » sont
    # deux réponses. Une page au gabarit inconnu ou une erreur HTTP marquent
    # la recherche indisponible, au lieu de passer pour une recherche vide.
    indisponible: bool = False
    raison: str | None = None
    code_erreur: Literal["cle_refusee", "quota"] | None = None


# ---------------------------------------------------------------------------
# Garde d'autorisation — campagne dix personas du 28/08
#
# La préférence `web_search_enabled` existait déjà en base, mais n'était lue
# qu'à UN endroit : le routeur de chat, pour décider si l'outil est proposé au
# modèle. Le garde était donc au mauvais étage. Board, la recherche approfondie
# et l'Atelier appellent ce service directement (18 appels, zéro lecture du
# réglage) et le contournaient : couper l'interrupteur ne coupait que le chat.
#
# Le garde est ici, sur la sortie réseau. Tout appelant est couvert par
# construction, y compris ceux qui ne sont pas encore écrits.
#
# Le cache suit le motif de la clé Brave : la préférence est posée au démarrage
# et à chaque changement de configuration, pour ne pas faire une requête SQL à
# chaque recherche (et pour que le service reste utilisable sans session).
# ---------------------------------------------------------------------------

_autorisation_recherche_cache: bool | None = None


class RechercheWebRefusee(Exception):
    """La recherche web est coupée par l'utilisateur.

    Type distinct, et volontairement PAS une sous-classe d'erreur réseau :
    Board (`return ""`) et la recherche approfondie (`return_exceptions=True`)
    avalent les pannes. Sans ce type, un refus deviendrait « aucun résultat » et
    l'utilisateur croirait que le web n'a rien trouvé, au lieu de comprendre
    qu'il l'a lui-même coupé.
    """


def poser_autorisation_recherche(autorisee: bool | None) -> None:
    """Met en cache la préférence de recherche web.

    `None` remet le défaut (autorisé), qui est aussi l'état d'une installation
    n'ayant jamais touché au réglage.
    """
    global _autorisation_recherche_cache
    _autorisation_recherche_cache = autorisee


def recherche_web_autorisee() -> bool:
    """Défaut : autorisé.

    Décision de la relecture de design. Les personas qui ont fermé
    l'application l'ont fait sur un MENSONGE — l'écran affirmait que rien ne
    sortait — pas sur un défaut allumé. Une fois que l'interrupteur coupe
    vraiment et que l'écran le dit, ils peuvent l'éteindre. Basculer le défaut
    priverait de recherche, sans trace d'un choix, des utilisateurs qui n'ont
    rien demandé.
    """
    if _autorisation_recherche_cache is None:
        return True
    return _autorisation_recherche_cache


async def charger_autorisation_depuis_la_base() -> None:
    """Charge l'interrupteur au démarrage. Préférence absente : le défaut
    documenté (autorisé) s'applique. Préférence ILLISIBLE (base verrouillée,
    table absente) : cycle 6, la recherche est COUPÉE et un avertissement le
    dit, au lieu de laisser sortir des requêtes qu'un utilisateur a peut-être
    interdites."""
    try:
        from app.models.database import get_session_context
        from app.models.entities import Preference
        from sqlalchemy import select

        async with get_session_context() as session:
            resultat = await session.execute(
                select(Preference).where(Preference.key == "web_search_enabled")
            )
            preference = resultat.scalar_one_or_none()
        if preference is not None:
            autorisee = str(preference.value).lower() == "true"
            poser_autorisation_recherche(autorisee)
            logger.info("Recherche web : %s (préférence chargée)", "autorisée" if autorisee else "coupée")
    except Exception as exc:
        poser_autorisation_recherche(False)
        logger.warning(
            "Préférence de recherche web illisible (%s) : recherche web coupée jusqu'au prochain démarrage ou réglage",
            exc,
        )


def verifier_autorisation_recherche() -> None:
    """Lève `RechercheWebRefusee` si la recherche web est coupée."""
    if not recherche_web_autorisee():
        raise RechercheWebRefusee(
            "La recherche web est désactivée. Tu peux la réactiver dans "
            "Paramètres > Services."
        )


def formater_resultats_pour_llm(response: SearchResponse) -> str:
    """Formate les résultats web puis les enveloppe.

    Finding 1 (30/08) : Brave, DuckDuckGo et SearXNG avaient chacun une copie
    du formateur, et le Board formattait à la main. Un snippet qui referme
    `[End web]` passait nu. Un seul site, `source="web"`. Les messages
    « aucun résultat » restent hors enveloppe : ce sont nos phrases.
    """
    if response.indisponible:
        return (
            f"RECHERCHE WEB INDISPONIBLE pour: {response.query}"
            + (f" ({response.raison})" if response.raison else "")
            + ". Ne conclus pas à l'absence de résultats : dis que la recherche "
            "n'a pas pu se faire et propose de réessayer plus tard."
        )
    if not response.results:
        return f"Aucun résultat trouvé pour: {response.query}"

    lines = [f"Résultats de recherche web pour: {response.query}\n"]
    for i, result in enumerate(response.results, 1):
        lines.append(f"{i}. **{result.title}**")
        lines.append(f"   URL: {result.url}")
        if result.snippet:
            lines.append(f"   {result.snippet}")
        lines.append("")
    brut = "\n".join(lines)
    from app.services.prompt_security import get_prompt_security

    try:
        return str(get_prompt_security().sanitize_for_context(brut, source="web"))
    except Exception:
        logger.warning("Enveloppe des résultats web impossible, fragment non injecté")
        return ""


class BraveSearchService:
    """
    Web search service using Brave Search API.

    Requires a Brave Search API key (https://brave.com/search/api/).
    Free tier : 2 000 requêtes/mois.
    """

    BRAVE_API_URL = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, api_key: str):
        self._api_key = api_key
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=15.0,
                headers={
                    "Accept": "application/json",
                    "Accept-Encoding": "gzip",
                    "X-Subscription-Token": self._api_key,
                },
            )
        return self._client

    async def search(
        self,
        query: str,
        max_results: int = 5,
        region: str = "fr",
    ) -> SearchResponse:
        """
        Search the web using Brave Search API.

        Args:
            query: Search query
            max_results: Maximum number of results (default 5)
            region: Country code (default fr)

        Returns:
            SearchResponse with results
        """
        verifier_autorisation_recherche()
        client = await self._get_client()

        try:
            response = await client.get(
                self.BRAVE_API_URL,
                params={
                    "q": query,
                    "count": max_results,
                    "country": region,
                    "search_lang": "fr",
                    "text_decorations": False,
                },
            )
            response.raise_for_status()
            data = response.json()

            results: list[SearchResult] = []
            for item in data.get("web", {}).get("results", [])[:max_results]:
                results.append(SearchResult(
                    title=item.get("title", ""),
                    url=item.get("url", ""),
                    snippet=item.get("description", ""),
                    source="brave",
                ))

            return SearchResponse(
                query=query,
                results=results,
                total_results=len(results),
            )

        except httpx.HTTPStatusError as e:
            logger.error(f"Brave Search error: {e.response.status_code}")
            code_erreur: Literal["cle_refusee", "quota"] | None = None
            raison = "le service de recherche n'a pas répondu"
            if e.response.status_code in {401, 403}:
                code_erreur = "cle_refusee"
                raison = "Brave Search a refusé la clé. Vérifie ta clé Brave Search dans Paramètres > Services."
            elif e.response.status_code == 429:
                code_erreur = "quota"
                raison = (
                    "La limite de requêtes Brave Search est atteinte. Vérifie le quota de ton compte "
                    "Brave Search ou réessaie après le délai de limitation."
                )
            return SearchResponse(
                query=query, results=[], total_results=0, indisponible=True,
                raison=raison, code_erreur=code_erreur,
            )
        except Exception as e:
            logger.error(f"Brave Search error: {e}")
            return SearchResponse(query=query, results=[], total_results=0, indisponible=True, raison="le service de recherche n'a pas répondu")

    def format_results_for_llm(self, response: SearchResponse) -> str:
        """Format search results as context for LLM."""
        return formater_resultats_pour_llm(response)

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None


class WebSearchService:
    """
    Web search service using DuckDuckGo.

    DuckDuckGo HTML search is free and doesn't require an API key.
    """

    DUCKDUCKGO_URL = "https://html.duckduckgo.com/html/"
    USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"

    def __init__(self):
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                headers={"User-Agent": self.USER_AGENT},
                follow_redirects=True,
            )
        return self._client

    async def search(
        self,
        query: str,
        max_results: int = 5,
        region: str = "fr-fr",
    ) -> SearchResponse:
        """
        Search the web using DuckDuckGo.

        Args:
            query: Search query
            max_results: Maximum number of results to return (default 5)
            region: Region for search results (default fr-fr for French)

        Returns:
            SearchResponse with results
        """
        verifier_autorisation_recherche()
        client = await self._get_client()

        try:
            response = await client.post(
                self.DUCKDUCKGO_URL,
                data={
                    "q": query,
                    "kl": region,
                    "df": "",  # Date filter (empty = all time)
                },
            )
            response.raise_for_status()
            html = response.text

            # Parse results from HTML
            results = self._parse_html_results(html, max_results)

            if not results and not self._page_de_resultats_reconnue(html):
                # B-444 : ni résultat ni « pas de résultat » : le gabarit a
                # changé ou la page n'est pas celle attendue.
                logger.error("DuckDuckGo : page sans marqueur de résultat (gabarit inconnu ?)")
                return SearchResponse(
                    query=query, results=[], total_results=0,
                    indisponible=True, raison="page de résultats non reconnue",
                )

            return SearchResponse(
                query=query,
                results=results,
                total_results=len(results),
            )

        except httpx.HTTPStatusError as e:
            logger.error(f"DuckDuckGo search error: {e.response.status_code}")
            return SearchResponse(
                query=query, results=[], total_results=0,
                indisponible=True, raison=f"erreur HTTP {e.response.status_code}",
            )
        except Exception as e:
            logger.error(f"Web search error: {e}")
            return SearchResponse(
                query=query, results=[], total_results=0,
                indisponible=True, raison="erreur réseau",
            )

    @staticmethod
    def _page_de_resultats_reconnue(html: str) -> bool:
        """Vrai si la page porte les marqueurs du gabarit connu : des résultats,
        ou l'annonce explicite qu'il n'y en a pas."""
        return (
            'class="result__a"' in html
            or "result__a" in html
            or "no-results" in html
            or "No results" in html
            or "Aucun résultat" in html
        )

    def _parse_html_results(self, html: str, max_results: int) -> list[SearchResult]:
        """Parse search results from DuckDuckGo HTML response."""
        results = []

        # Alternative pattern for result links
        link_pattern = r'<a[^>]*class="result__a"[^>]*href="([^"]*)"[^>]*>([^<]*)</a>'
        snippet_pattern = r'<a[^>]*class="result__snippet"[^>]*>([^<]*(?:<[^>]*>[^<]*</[^>]*>)*[^<]*)</a>'

        # Find all links and snippets
        links = re.findall(link_pattern, html)
        snippets = re.findall(snippet_pattern, html)

        for i, (url, title) in enumerate(links[:max_results]):
            # Clean up URL (DuckDuckGo sometimes wraps URLs)
            if "uddg=" in url:
                # Extract actual URL from DuckDuckGo redirect
                url_match = re.search(r'uddg=([^&]+)', url)
                if url_match:
                    from urllib.parse import unquote
                    url = unquote(url_match.group(1))

            # Get corresponding snippet
            snippet = ""
            if i < len(snippets):
                snippet = re.sub(r'<[^>]+>', '', snippets[i])  # Remove HTML tags
                snippet = snippet.strip()

            # Clean title
            title = re.sub(r'<[^>]+>', '', title).strip()

            if title and url:
                results.append(SearchResult(
                    title=title,
                    url=url,
                    snippet=snippet,
                    source="duckduckgo",
                ))

        return results

    def format_results_for_llm(self, response: SearchResponse) -> str:
        """Format search results as context for LLM."""
        return formater_resultats_pour_llm(response)

    async def close(self):
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None


# ============================================================
# SearXNG Service (méta-moteur auto-hébergeable)
# ============================================================


class SearXNGService:
    """
    Web search service using a SearXNG instance.

    SearXNG est un méta-moteur open source auto-hébergeable.
    Aucune clé API requise - juste l'URL de l'instance.
    """

    def __init__(self, instance_url: str):
        self._instance_url = instance_url.rstrip("/")
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=15.0)
        return self._client

    async def search(self, query: str, max_results: int = 5, region: str = "fr") -> SearchResponse:
        """Search using SearXNG JSON API."""
        verifier_autorisation_recherche()
        client = await self._get_client()

        try:
            response = await client.get(
                f"{self._instance_url}/search",
                params={
                    "q": query,
                    "format": "json",
                    "language": region,
                    "categories": "general",
                    "pageno": 1,
                },
            )
            response.raise_for_status()
            data = response.json()

            results = []
            for item in data.get("results", [])[:max_results]:
                results.append(SearchResult(
                    title=item.get("title", ""),
                    url=item.get("url", ""),
                    snippet=item.get("content", ""),
                    source="searxng",
                ))

            return SearchResponse(
                query=query,
                results=results,
                total_results=data.get("number_of_results", len(results)),
            )

        except Exception as e:
            logger.error(f"SearXNG search error: {e}")
            return SearchResponse(query=query, results=[], total_results=0, indisponible=True, raison="le service de recherche n'a pas répondu")

    def format_results_for_llm(self, response: SearchResponse) -> str:
        """Format search results for LLM consumption."""
        return formater_resultats_pour_llm(response)

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None


# Global instances
_web_search_service: WebSearchService | None = None
_brave_search_service: BraveSearchService | None = None
_searxng_service: SearXNGService | None = None


def get_web_search_service() -> WebSearchService | BraveSearchService | SearXNGService:
    """
    Get the global web search service instance.

    Priorité : Brave Search (si clé API) > SearXNG (si URL configurée) > DuckDuckGo (fallback).
    """
    global _web_search_service, _brave_search_service, _searxng_service

    # 1. Brave Search (si clé API configurée)
    brave_key = _get_brave_api_key()
    if brave_key:
        if _brave_search_service is None:
            _brave_search_service = BraveSearchService(brave_key)
            logger.info("Brave Search API activé")
        return _brave_search_service

    # 2. SearXNG (si URL configurée)
    searxng_url = _get_searxng_url()
    if searxng_url:
        if _searxng_service is None:
            _searxng_service = SearXNGService(searxng_url)
            logger.info(f"SearXNG activé : {searxng_url}")
        return _searxng_service

    # 3. Fallback DuckDuckGo
    if _web_search_service is None:
        _web_search_service = WebSearchService()
    return _web_search_service


_brave_api_key_cache: str | None = None


def _get_brave_api_key() -> str | None:
    """
    Récupère la clé API Brave Search.

    B-530 : la clé saisie dans Paramètres l'emporte ; la variable
    d'environnement n'est qu'un repli (règle acceptée sur les clés de
    l'environnement, qui ne doivent pas s'imposer à l'insu de l'utilisateur).
    Le cache est alimenté par set_brave_api_key() lors de la config.
    """
    import os

    if _brave_api_key_cache:
        return _brave_api_key_cache

    return os.environ.get("BRAVE_API_KEY") or None


def set_brave_api_key(key: str | None) -> None:
    """
    Met à jour la clé API Brave Search en cache.

    Appelé lors du changement de clé API dans la config.
    Invalide le service Brave existant pour forcer la recréation.
    """
    global _brave_api_key_cache, _brave_search_service
    _brave_api_key_cache = key
    # Invalider le service pour qu'il soit recréé avec la nouvelle clé
    if _brave_search_service is not None:
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_brave_search_service.close())
        except RuntimeError:
            pass
        _brave_search_service = None


_searxng_url_cache: str | None = None


def _get_searxng_url() -> str | None:
    """Récupère l'URL SearXNG (env ou cache)."""
    import os

    env_url = os.environ.get("SEARXNG_URL")
    if env_url:
        return env_url

    return _searxng_url_cache


def set_searxng_url(url: str | None) -> None:
    """Met à jour l'URL SearXNG en cache."""
    global _searxng_url_cache, _searxng_service
    _searxng_url_cache = url
    if _searxng_service is not None:
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_searxng_service.close())
        except RuntimeError:
            pass
        _searxng_service = None


# Tool definition for LLM function calling
WEB_SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": "Recherche des informations récentes ou inconnues sur le web (actualité, entreprise, produit, service). Pour analyser un site, recherche son URL ou son nom.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "La requête de recherche (en français ou anglais)",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Nombre maximum de résultats (défaut: 5)",
                    "default": 5,
                },
            },
            "required": ["query"],
        },
    },
}


async def execute_web_search(arguments: dict[str, Any]) -> str:
    """Execute a web search tool call."""
    query = arguments.get("query", "")
    max_results = arguments.get("max_results", 5)

    if not query:
        return "Erreur: requête de recherche vide"

    service = get_web_search_service()
    try:
        response = await service.search(query, max_results=max_results)
    except RechercheWebRefusee as refus:
        # Le modèle doit pouvoir le DIRE. Sans ce message, il inventerait une
        # panne ou prétendrait ne pas avoir accès à internet — ce que le prompt
        # système lui interdit par ailleurs.
        return (
            f"Recherche web refusée : {refus} "
            "Explique-le à l'utilisateur et propose de répondre avec les "
            "données locales."
        )
    return service.format_results_for_llm(response)


# Définition de l'outil browser pour le LLM (tool calling)
BROWSER_TOOL = {
    "type": "function",
    "function": {
        "name": "browser_navigate",
        "description": "Navigue sur une page web, extrait le contenu textuel et peut interagir avec la page. Utilise cette fonction quand l'utilisateur demande d'aller sur un site web spécifique, d'extraire des données d'une page, de remplir un formulaire, ou de chercher des informations sur un site précis.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "L'URL complète de la page web à visiter (ex: https://example.com)",
                },
                "action": {
                    "type": "string",
                    "enum": ["navigate", "extract", "click", "fill", "links", "screenshot"],
                    "description": "L'action à effectuer sur la page",
                    "default": "navigate",
                },
                "selector": {
                    "type": "string",
                    "description": "Sélecteur CSS pour cibler un élément (optionnel, pour click/fill/extract)",
                },
                "value": {
                    "type": "string",
                    "description": "Valeur à saisir dans un champ (pour l'action fill)",
                },
            },
            "required": ["url"],
        },
    },
}


def browser_tool_available() -> bool:
    """BUG-141 : playwright est une dépendance optionnelle (extra e2e), absente
    de l'app packagée (PyInstaller). L'outil browser ne doit être annoncé au
    LLM que si le module est réellement importable, sinon tout appel finit en
    « No module named 'playwright' » chez l'utilisateur.
    """
    return importlib.util.find_spec("playwright") is not None


def web_tools() -> list[dict[str, Any]]:
    """Outils web à annoncer au LLM selon les capacités de l'installation."""
    from app.services.telechargement_web import OUTIL_TELECHARGEMENT

    tools: list[dict[str, Any]] = [WEB_SEARCH_TOOL]
    if browser_tool_available():
        tools.append(BROWSER_TOOL)
    # 0.92 (choix 3 de Ludo du 16/12) : même interrupteur que la recherche.
    tools.append(OUTIL_TELECHARGEMENT)
    return tools


def _envelopper_page_web(texte: str) -> str:
    """B-104 : titre et texte d'une page web arrivaient nus au modèle.

    `formater_resultats_pour_llm` encadre déjà les résultats de recherche ;
    la navigation, qui rapporte la page ENTIÈRE - donc la donnée la moins
    fiable de l'application - ne le faisait sur aucun de ses deux retours.
    """
    from app.services.prompt_security import get_prompt_security

    try:
        return str(get_prompt_security().sanitize_for_context(texte, source="web"))
    except Exception:
        logger.warning("Enveloppe de la page web impossible, fragment non injecté")
        return ""


async def execute_browser_action(arguments: dict[str, Any]) -> str:
    """Exécute une action browser via le browser agent."""
    # La navigation sort sur le réseau comme la recherche : même interrupteur.
    try:
        verifier_autorisation_recherche()
    except RechercheWebRefusee as refus:
        return (
            f"Navigation web refusée : {refus} "
            "Explique-le à l'utilisateur et propose de répondre avec les "
            "données locales."
        )
    if not browser_tool_available():
        return (
            "La navigation web n'est pas disponible dans cette installation. "
            "Réponds à partir des données locales (emails, contacts, calendrier, "
            "fichiers) ou utilise web_search."
        )

    from app.services.browser_agent import get_browser_agent

    agent = get_browser_agent()
    url = arguments.get("url", "")
    action = arguments.get("action", "navigate")
    selector = arguments.get("selector")
    value = arguments.get("value")

    # Pour navigate, on doit d'abord naviguer
    if action == "navigate" or not agent._page:
        result = await agent.navigate(url)
        if not result.success:
            return f"Erreur navigation : {result.error}"
        if action == "navigate":
            return _envelopper_page_web(
                f"Page chargée : {result.title}\n\nContenu :\n{result.content}"
            )

    # Ensuite exécuter l'action demandée
    result = await agent.execute_action(action, {
        "selector": selector,
        "value": value,
    })

    if not result.success:
        return f"Erreur {action} : {result.error}"

    # Jumeau du retour de navigation : le contenu d'une page repart par ici
    # aussi. Le message de repli, lui, est notre phrase.
    return (
        _envelopper_page_web(result.content)
        if result.content
        else f"Action {action} exécutée avec succès"
    )
