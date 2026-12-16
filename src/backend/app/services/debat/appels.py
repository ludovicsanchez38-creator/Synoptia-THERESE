"""Un seul chemin pour les appels, y compris ceux de Thérèse et les secondes chances."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from math import fsum
from time import monotonic
from typing import Any

from app.services import board, consentements, token_tracker
from app.services.providers.base import normalize_finish_reason

from .carte import Table, service
from .fil import Fil

RESERVE_SYNTHESE = 120
MINIMUM_APPEL = 20


class Plafond(Exception):
    """Le débat s’arrête avant tout autre envoi."""


class TourManque(Exception):
    """Une seule place est en échec. La cause est écrite pour le dirigeant."""


@dataclass
class Reponse:
    texte: str
    duree_s: float
    usage: dict[str, Any]


class Appels:
    def __init__(self, table: Table, fil: Fil) -> None:
        self.table = table
        self.fil = fil
        self.board = board.BoardService()
        self.fin = monotonic() + float(table.limites.duree_s)
        self.semaphores: dict[str, asyncio.Semaphore] = defaultdict(lambda: asyncio.Semaphore(2))
        self.nombre = 0
        self.prevus = 0
        self.montants: dict[str, list[float]] = defaultdict(list)
        self.maximum = int(table.ouverture["appels_max"])
        self.arret: str | None = None
        self.detail: dict[str, dict[str, Any]] = {
            p["id"]: dict(
                cout_usd=0.0 if p["tarif_connu"] else None,
                tarif_connu=p["tarif_connu"],
                appels=0,
                input_tokens=0,
                output_tokens=0,
            )
            for p in table.ouverture["participants"]
        }

    def reste(self) -> float:
        return self.fin - monotonic()

    def verifier(self) -> None:
        if self.arret:
            raise Plafond(self.arret)
        if self.reste() <= 0:
            raise Plafond("La durée du débat est atteinte.")

    def disponible(self, synthese: bool = False) -> bool:
        # Même en cas de seconde chance, garder le dernier appel pour la synthèse.
        return self.nombre < self.maximum - (0 if synthese else 1)

    def libres(self) -> int:
        """Envois disponibles en plus des prises de parole prévues et de la synthèse."""
        return max(0, self.maximum - self.nombre - self.prevus - 1)

    async def _compter(self, agent: str, tour: str, mesure: dict[str, Any]) -> None:
        montant = mesure.get("cost_eur")
        connu = bool(mesure.get("tarif_connu")) and montant is not None
        detail = self.detail[agent]
        detail["appels"] += 1
        for cle in ("input_tokens", "output_tokens"):
            detail[cle] += mesure.get(cle) or 0
        if connu and montant is not None:
            self.montants[agent].append(montant)
            if detail["tarif_connu"]:
                detail["cout_usd"] = fsum(self.montants[agent])
        else:
            detail.update(tarif_connu=False, cout_usd=None)
        # Au plus 25 montants. Ne pas arrondir les fractions de centime.
        total = fsum(m for place in self.montants.values() for m in place)
        if token_tracker.plafond_atteint(total, self.table.limites.plafond_usd):
            self.arret = "Le plafond de dépense du débat est atteint."
        await self.fil.ajouter(
            "cout",
            agent=agent,
            tour=tour,
            cout_usd=montant if connu else None,
            tarif_connu=connu,
            total_usd=total,
            detail={a: dict(d) for a, d in self.detail.items()},
            appels=sum(d["appels"] for d in self.detail.values()),
        )

    async def demander(
        self, agent: str, tour: str, systeme: str, donnees: str, *, main: bool = False
    ) -> Reponse:
        modele = self.table.services[agent]
        fournisseur = modele.config.provider.value
        synthese = tour == "synthese"
        duree = 120 if main else (90 if agent == "therese" else self.table.limites.replique_s)
        async with self.semaphores[fournisseur]:
            self.verifier()
            # La réservation ne se libère qu’une fois le sémaphore obtenu.
            # Un conseiller en attente garde ainsi son tour face aux reprises.
            if not synthese and self.prevus:
                self.prevus -= 1
            debut = monotonic()
            delai = max(
                MINIMUM_APPEL, min(duree, self.reste() - (0 if synthese else RESERVE_SYNTHESE))
            )
            echeance = min(debut + delai, self.fin)
            for seconde in (False, True):
                self.verifier()
                if not self.disponible(synthese):
                    break
                if seconde:
                    if not synthese and not self.libres():
                        break
                    if echeance - monotonic() < MINIMUM_APPEL:
                        break
                    try:
                        reprise = service(fournisseur, modele.config.model, "low")
                    except Exception:
                        break
                    if reprise.config.base_url != modele.config.base_url:
                        break
                    modele = reprise
                try:
                    with board._autoriser_requete_board(fournisseur):
                        texte, motif, usage = await self._envoyer(
                            agent, tour, modele, systeme, donnees, echeance
                        )
                except board.PlafondBoardAtteint as refus:
                    self.arret = str(refus)
                    raise Plafond(self.arret) from refus
                except (Plafond, consentements.AccordEnvoiRequis):
                    raise
                except Exception as erreur:
                    # Même un flux interrompu peut avoir consommé le dernier
                    # centime ou épuisé la durée du débat pendant son relevé.
                    self.verifier()
                    if seconde:
                        break
                    if isinstance(erreur, TimeoutError):
                        raise TourManque("n’a pas répondu à temps") from erreur
                    raise TourManque("n’a pas pu répondre") from erreur
                if board.contenu_exploitable(texte):
                    return Reponse(texte, round(monotonic() - debut, 3), usage)
                if texte.strip() or motif != "length":
                    if seconde:
                        break
                    raise TourManque("n’a rien répondu")
            raise TourManque("a raisonné trop longtemps")

    async def _envoyer(
        self, agent: str, tour: str, modele: Any, systeme: str, donnees: str, echeance: float
    ) -> tuple[str, str, dict[str, Any]]:
        entree = systeme + "\n" + donnees
        contexte = modele.prepare_context(
            [board.LLMMessage(role="user", content=donnees)], system_prompt=systeme
        )
        contexte.accord_board = True
        contexte.accord_debat = self.fil.id
        usage: dict[str, int] = {}
        motif: dict[str, str] = {}
        texte = ""
        self.verifier()
        board.verifier_plafonds_board(modele, entree, message=self.table.demande.question)
        if not self.table.local:
            consentements.exiger_accord("llm", "board-debat", debat_id=self.fil.id)
        self.nombre += 1
        try:
            async with asyncio.timeout(echeance - monotonic()):
                async for morceau in modele.stream_response(
                    contexte,
                    raise_on_error=True,
                    usage_sink=usage,
                    motif_sink=motif,
                    enable_grounding=False,
                ):
                    texte += morceau
        finally:
            # Une réponse vide peut avoir épuisé tout son budget de sortie.
            mesure = self.board.compter_appel(modele, entree, texte, usage)
            await self._compter(agent, tour, mesure)
        self.verifier()
        return texte, normalize_finish_reason(motif.get("stop_reason", "")), mesure
