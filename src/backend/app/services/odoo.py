"""Client du pont Odoo 19. Les seuls appels distants sont ceux du parcours CRM."""

import asyncio
from typing import Annotated, Any, Literal

import httpx
from pydantic import BaseModel, BeforeValidator, Field, TypeAdapter, ValidationError

NatureEcriture = Literal["note", "opportunite"]
IdentifiantOdoo = Annotated[int, Field(strict=True, gt=0)]
_champs_client = ["name", "email", "phone"]
_clients_odoo = TypeAdapter(list[dict[str, Any]])
_identifiants_odoo = TypeAdapter(list[IdentifiantOdoo])

ECRITURE_INCERTAINE = (
    "Odoo n’a pas confirmé le résultat de l’écriture. Vérifie dans Odoo avant de recommencer."
)


def _champ_facultatif(valeur: object) -> object:
    # Odoo représente un champ texte non renseigné par false.
    return None if valeur is False else valeur


TexteFacultatif = Annotated[str | None, BeforeValidator(_champ_facultatif)]


class ClientOdoo(BaseModel):
    id: IdentifiantOdoo
    name: str
    email: TexteFacultatif = None
    phone: TexteFacultatif = None


class ErreurOdoo(Exception):
    def __init__(self, statut: int, message: str) -> None:
        super().__init__(message)
        self.statut = statut


class PontOdoo:
    def __init__(self, serveur: str, base: str, cle: str) -> None:
        self.serveur = serveur
        self.entetes = {"Authorization": f"Bearer {cle}", "User-Agent": "THERESE"}
        if base:
            self.entetes["X-Odoo-Database"] = base

    async def chercher_clients(self, recherche: str) -> list[ClientOdoo]:
        return await self._lire_clients(
            ["|", ["name", "ilike", recherche], ["email", "ilike", recherche]], limite=20,
        )

    async def lire_client(self, client_id: int) -> ClientOdoo:
        fiches = await self._lire_clients([["id", "=", client_id]], limite=1)
        if not fiches or fiches[0].id != client_id:
            raise ErreurOdoo(404, "Cette fiche client n’est plus disponible dans Odoo.")
        return fiches[0]

    async def _lire_clients(self, domaine: list[Any], *, limite: int) -> list[ClientOdoo]:
        resultat = await self._appeler("res.partner/search_read", {
            "domain": domaine, "fields": _champs_client, "limit": limite, "order": "name, id",
        })
        try:
            return [
                ClientOdoo.model_validate({
                    **fiche,
                    "name": fiche.get("name") or f"Contact Odoo n°{fiche.get('id')}",
                })
                for fiche in _clients_odoo.validate_python(resultat)
            ]
        except ValidationError:
            raise ErreurOdoo(502, "Odoo a renvoyé une fiche client illisible.") from None

    async def ecrire(self, client_id: int, nature: NatureEcriture, texte: str) -> int:
        if nature == "note":
            chemin = "res.partner/message_post"
            corps = {
                "ids": [client_id],
                "body": texte,
                "message_type": "comment",
                "subtype_xmlid": "mail.mt_note",
            }
        else:
            chemin = "crm.lead/create"
            corps = {"vals_list": [{"type": "opportunity", "partner_id": client_id, "name": texte}]}

        resultat = await self._appeler(chemin, corps, ecriture=True)
        try:
            # JSON-2 convertit les jeux d’enregistrements en listes d’identifiants.
            identifiant, = _identifiants_odoo.validate_python(resultat)
        except ValueError:
            raise ErreurOdoo(502, ECRITURE_INCERTAINE) from None
        return identifiant

    async def _appeler(
        self, chemin: str, corps: dict[str, Any], *, ecriture: bool = False,
    ) -> Any:
        try:
            async with (
                asyncio.timeout(10),
                httpx.AsyncClient(follow_redirects=False, trust_env=False) as http,
            ):
                reponse = await http.post(
                    f"{self.serveur}/json/2/{chemin}", headers=self.entetes, json=corps,
                )
        except (httpx.RequestError, TimeoutError):
            message = (
                ECRITURE_INCERTAINE if ecriture
                else "Impossible de joindre Odoo. Vérifie l’adresse du serveur et ta connexion."
            )
            raise ErreurOdoo(502, message) from None

        statut = reponse.status_code
        if statut in (401, 403):
            raise ErreurOdoo(403, "Odoo refuse l’accès. Vérifie la clé API, la base et les droits du compte.")
        if statut == 404:
            message = "L’API JSON-2 est introuvable. Vérifie l’adresse, la base et la version d’Odoo."
            if chemin == "crm.lead/create":
                message = "La création d’opportunités est indisponible. Vérifie que le module CRM est installé dans Odoo."
            raise ErreurOdoo(502, message)
        if 400 <= statut < 500:
            raise ErreurOdoo(400, "Odoo a refusé la demande. Vérifie les droits et les réglages de la base.")
        if statut == 200:
            try:
                return reponse.json()
            except ValueError:
                pass

        message = ECRITURE_INCERTAINE if ecriture else "Odoo n’a pas renvoyé de réponse JSON-2 exploitable."
        raise ErreurOdoo(502, message)
