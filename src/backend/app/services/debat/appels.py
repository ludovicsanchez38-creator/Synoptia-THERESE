"""Un seul chemin pour les appels, y compris ceux de Thérèse et les secondes chances."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from math import fsum
from time import monotonic
from typing import Any

import httpx
from app.services import board, consentements, http_client, token_tracker
from app.services.envoi_fournisseur import SuiviGeneration
from app.services.memory_card_context import compter_payload, destination_cloud
from app.services.ollama_budget import fenetre_ollama
from app.services.providers.base import normalize_finish_reason

from .carte import Table, service
from .fil import Fil

RESERVE_SYNTHESE = 120
MINIMUM_APPEL = 20


class Plafond(Exception):
    """Le débat s’arrête avant tout autre envoi."""


class TourManque(Exception):
    """Une seule place est en échec. La cause est écrite pour le dirigeant."""


def verifier_budget_cloud() -> None:
    """Vérifier le budget du débat Cloud sans attribuer de coût à Ollama ou au web."""
    board._exiger_plafonds_board(token_tracker.get_token_tracker().check_limits(0, board=True))


@dataclass
class Reponse:
    texte: str
    duree_s: float
    usage: dict[str, Any]


@dataclass(frozen=True)
class FicheLocale:
    fenetre: int | None = None
    sans_raisonnement: bool = False


class Appels:
    def __init__(self, table: Table, fil: Fil) -> None:
        self.table = table
        self.fil = fil
        self.board = board.BoardService()
        self.fin = monotonic() + float(table.limites.duree_s)
        self.semaphores: dict[str, asyncio.Semaphore] = defaultdict(lambda: asyncio.Semaphore(2))
        self._fiches_locales: dict[tuple[str, str], FicheLocale] = {}
        self.nombre = 0
        self.prevus = 0
        self.en_releve: set[str] = set()
        self.montants: dict[str, list[float]] = defaultdict(list)
        self.maximum = int(table.ouverture["appels_max"])
        self.arret: str | None = None
        self.annulation_demandee = False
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
        if self.annulation_demandee:
            raise asyncio.CancelledError
        if self.arret:
            raise Plafond(self.arret)
        if self.reste() <= 0:
            self.fil.fermer_parole()
            raise Plafond("La durée du débat est atteinte.")

    def disponible(self, synthese: bool = False) -> bool:
        # Même en cas de seconde chance, garder le dernier appel pour la synthèse.
        return self.nombre < self.maximum - (0 if synthese else 1)

    def libres(self) -> int:
        """Envois disponibles en plus des prises de parole prévues et de la synthèse."""
        return max(0, self.maximum - self.nombre - self.prevus - 1)

    async def _lire_fiche_locale(self, adresse: str, modele: str) -> FicheLocale:
        if not self.table.local:
            verifier_budget_cloud()
        # /api/show ne reçoit que le modèle. Aucun échange ni essai de génération.
        try:
            client = await http_client.get_http_client()
            fiche = await client.post(
                adresse + "/api/show",
                json={"model": modele},
                timeout=3,
                follow_redirects=False,
            )
            fiche.raise_for_status()
            donnees = fiche.json()
        except (httpx.HTTPError, ValueError):
            return FicheLocale()
        if not isinstance(donnees, dict):
            return FicheLocale()
        capacites = donnees.get("capabilities")
        info = donnees.get("model_info")
        fenetre = None
        if isinstance(info, dict):
            architecture = info.get("general.architecture")
            taille = info.get(f"{architecture}.context_length")
            # Même critère que la lecture locale du chat dans ollama_budget.
            if isinstance(taille, int) and not isinstance(taille, bool) and 0 < taille <= 10_000_000:
                fenetre = taille
        return FicheLocale(
            fenetre=fenetre,
            sans_raisonnement=isinstance(capacites, list)
            and "completion" in capacites
            and "thinking" not in capacites,
        )

    async def _preparer_appel_local(self, modele: Any, contexte: Any) -> None:
        config = modele.config
        if destination_cloud(config) is not None:
            return
        adresse = (config.base_url or "http://localhost:11434").rstrip("/")
        cle = (adresse, config.model)
        if cle not in self._fiches_locales:
            self._fiches_locales[cle] = await self._lire_fiche_locale(*cle)
        fiche = self._fiches_locales[cle]
        # Ce service est propre à une place du débat, y compris en effort bas.
        if fiche.sans_raisonnement:
            config.effort_resolu = None
        if fiche.fenetre is not None:
            # Ne jamais augmenter la mémoire demandée au poste par le débat.
            config.context_window = min(config.context_window, fiche.fenetre)
        # Le transport vérifie la même charge. Anticiper son refus pour ne
        # compter ni appel ni jetons quand la demande ne peut pas partir.
        contexte.system_prompt = modele._avec_consigne_de_langue(contexte.system_prompt)
        if compter_payload(contexte, config, None) + config.max_tokens > fenetre_ollama(config):
            raise TourManque(
                "n’a pas reçu le fil. Sur ce poste, le modèle local manque de place "
                "pour garder tout le contexte et préparer sa réponse"
            )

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
            self.fil.fermer_parole()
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
                    self.fil.fermer_parole()
                    raise Plafond(self.arret) from refus
                except consentements.AccordEnvoiRequis:
                    self.fil.fermer_parole()
                    raise
                except (Plafond, TourManque):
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
                # Le montant est déjà compté et tout nouvel envoi est bloqué.
                # Laisser le déroulé écrire la réponse complète avant la clôture.
                if board.contenu_exploitable(texte):
                    return Reponse(texte, round(monotonic() - debut, 3), usage)
                self.verifier()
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
        contexte.suivi_generation = suivi = SuiviGeneration()
        termine = False
        try:
            async with asyncio.timeout(echeance - monotonic()):
                # La fiche prend sur le délai de la réplique. Un arrêt pendant
                # sa lecture ne doit compter ni appel de modèle ni jetons.
                await self._preparer_appel_local(modele, contexte)
                self.verifier()
                if not self.table.local and modele.config.provider.value == "ollama":
                    # Même avec une animatrice locale, le débat reste en Cloud.
                    # Le budget peut aussi avoir changé pendant la lecture de la fiche.
                    verifier_budget_cloud()
                board.verifier_plafonds_board(modele, entree, message=self.table.demande.question)
                # Le service Cloud peut avoir coupé le milieu du message unique,
                # donc une condition du dirigeant ou le bloc des avis des autres.
                if contexte.caracteres_retires:
                    raise TourManque(
                        "n’a pas reçu la demande. Le contexte et les échanges sont trop longs "
                        "pour ce modèle"
                    )
                if not self.table.local:
                    consentements.exiger_accord("llm", "board-debat", debat_id=self.fil.id)
                self.nombre += 1
                async for morceau in modele.stream_response(
                    contexte,
                    raise_on_error=True,
                    usage_sink=usage,
                    motif_sink=motif,
                    enable_grounding=False,
                ):
                    texte += morceau
                # Un transport qui se ferme sans propager l’annulation
                # peut avoir livré un fragment. Seul le coût est alors acquis.
                if self.annulation_demandee:
                    raise asyncio.CancelledError
                termine = True
        finally:
            # Un refus avant transport ne consomme rien. Un arrêt après
            # envoi peut survenir avant le premier mot ou relevé de jetons.
            if suivi.partie or termine or texte or usage:
                mesure = self.board.compter_appel(modele, entree, texte, usage)
                self.en_releve.add(agent)
                try:
                    await self._compter(agent, tour, mesure)
                except asyncio.CancelledError:
                    # Fil.ajouter a validé le coût. Si le flux était entier,
                    # publier aussi sa réponse puis propager l’arrêt au prochain
                    # contrôle, avant toute reprise ou tout nouvel envoi.
                    if not termine:
                        raise
                    self.annulation_demandee = True
                finally:
                    self.en_releve.discard(agent)
        return texte, normalize_finish_reason(motif.get("stop_reason", "")), mesure
