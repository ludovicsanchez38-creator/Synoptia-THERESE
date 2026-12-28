"""Requêtes Graph pour un compte Microsoft délégué."""

from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import quote

import httpx
from app.services.http_client import get_http_client
from app.services.microsoft_auth import GRAPH_BASE
from fastapi import HTTPException

#: Seule phrase qui laisse le doute : le message était remis quand la réponse s'est perdue (lue par issue_envoi.py).
ENVOI_INCONNU = "Statut de l’envoi Microsoft inconnu. Vérifie les éléments envoyés avant de réessayer."


def segment_graph(identifiant: str) -> str:
    if identifiant in ("", ".", ".."):
        raise HTTPException(422, "Identifiant Microsoft invalide.")
    return quote(identifiant, safe="")


class MicrosoftGraph:
    """Conserve les identifiants Outlook stables et cantonne le jeton à Graph."""

    def __init__(self, jeton: str) -> None:
        self._jeton = jeton

    @staticmethod
    def lire_json(reponse: httpx.Response) -> dict[str, Any]:
        try:
            objet = reponse.json()
        except ValueError:
            raise HTTPException(502, "Microsoft Graph a renvoyé une réponse illisible.") from None
        if not isinstance(objet, dict):
            raise HTTPException(502, "Microsoft Graph a renvoyé une réponse illisible.")
        return objet

    @staticmethod
    def verifier_reponse(reponse: httpx.Response) -> None:
        statut = reponse.status_code
        if reponse.is_success:
            return
        if statut == 401:
            raise HTTPException(401, "La session Microsoft a expiré. Reconnecte ton compte Microsoft.")
        if statut == 403:
            raise HTTPException(403, "Microsoft refuse cet accès. Vérifie les autorisations du compte avec ton administrateur.")
        if statut == 404:
            raise HTTPException(404, "Cet élément est introuvable dans le compte Microsoft sélectionné.")
        if statut == 412:
            raise HTTPException(412, "Cet élément Microsoft a été modifié ailleurs.")
        if statut == 413:
            raise HTTPException(413, "Ce message dépasse la limite de taille de cette boîte Microsoft.")
        if statut == 429:
            raise HTTPException(429, "Microsoft limite temporairement les requêtes. Réessaie dans un instant.")
        if statut == 400:
            corps = MicrosoftGraph.lire_json(reponse)
            erreur = corps.get("error")
            if isinstance(erreur, dict) and erreur.get("code") in ("ErrorMessageSizeExceeded", "ErrorRequestBodyTooLarge"):
                raise HTTPException(413, "Ce message dépasse la limite de taille de cette boîte Microsoft.")
            raise HTTPException(400, "Microsoft a refusé la demande. Vérifie les informations saisies.")
        raise HTTPException(502, "Microsoft Graph ne répond pas pour le moment. Réessaie dans un instant.")

    @staticmethod
    def lien_de_page(url: str) -> str:
        # Graph demande de suivre ce lien tel quel, y compris ses paramètres opaques.
        try:
            adresse = httpx.URL(url)
        except httpx.InvalidURL:
            raise HTTPException(422, "La page Microsoft demandée est invalide. Relance la recherche.") from None
        origine = httpx.URL(GRAPH_BASE)
        if (
            adresse.scheme != origine.scheme or adresse.netloc != origine.netloc
            or adresse.userinfo or adresse.fragment
            or not adresse.path.startswith("/v1.0/")
        ):
            raise HTTPException(422, "La page Microsoft demandée est invalide. Relance la recherche.")
        return url

    async def requete(
        self,
        methode: str,
        chemin: str,
        *,
        params: dict[str, str] | None = None,
        corps: dict[str, Any] | None = None,
        page: str | None = None,
        envoi: bool = False,
        preference: str | None = None,
        version: str | None = None,
    ) -> httpx.Response:
        url = self.lien_de_page(page) if page else f"{GRAPH_BASE}{chemin}"
        client = await get_http_client()
        entetes = {"Authorization": f"Bearer {self._jeton}", "Prefer": 'IdType="ImmutableId"'}
        if preference:
            entetes["Prefer"] += f", {preference}"
        if version:
            entetes["If-Match"] = version
        try:
            resultat: httpx.Response = await client.request(
                methode, url, headers=entetes, params=params, json=corps,
                timeout=20, follow_redirects=False,
            )
        except httpx.HTTPError:
            if envoi:
                raise HTTPException(502, ENVOI_INCONNU) from None
            raise HTTPException(502, "Microsoft Graph ne répond pas pour le moment. Réessaie dans un instant.") from None
        if envoi and (resultat.status_code >= 500 or resultat.status_code == 408):
            raise HTTPException(502, ENVOI_INCONNU)
        self.verifier_reponse(resultat)
        return resultat

    async def objet(self, methode: str, chemin: str, **options: Any) -> dict[str, Any]:
        return self.lire_json(await self.requete(methode, chemin, **options))

    @staticmethod
    def elements(donnees: dict[str, Any]) -> list[dict[str, Any]]:
        valeurs = donnees.get("value")
        if not isinstance(valeurs, list) or not all(isinstance(item, dict) for item in valeurs):
            raise HTTPException(502, "La liste reçue de Microsoft Graph est illisible.")
        return valeurs

    async def collection(self, chemin: str, params: dict[str, str] | None = None) -> AsyncIterator[dict[str, Any]]:
        page: str | None = None
        liens: set[str] = set()
        while True:
            donnees = await self.objet("GET", chemin, params=None if page else params, page=page)
            for valeur in self.elements(donnees):
                yield valeur
            page = donnees.get("@odata.nextLink")
            if not page:
                return
            if page in liens:
                raise HTTPException(502, "Microsoft Graph a renvoyé la même page plusieurs fois.")
            liens.add(page)
