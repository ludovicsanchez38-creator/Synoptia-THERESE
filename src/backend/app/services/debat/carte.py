"""Lier chaque confirmation à la question, aux six destinations et aux plafonds affichés."""

import hashlib
import json
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from app.config import settings
from app.models.board import (
    ADVISOR_CONFIG,
    AdvisorRole,
    BoardMode,
    BoardRequest,
    FournisseursDuBoard,
)
from app.services import board, llm, ollama_budget
from app.services.consentements import CATEGORIES_DEBAT
from app.services.error_handler import ErreurPourEcran
from app.services.memory_card_context import destination_cloud
from app.services.ollama_capabilites import est_modele_ollama_cloud
from app.services.web_search import recherche_web_autorisee
from pydantic import BaseModel

# Les cartes abandonnées ne retiennent ni question, ni profil, ni service.
_cartes: OrderedDict[str, bytes] = OrderedDict()
_modeles_proposes: dict[str, list[str]] = {}


class Confirmation(BaseModel):
    demande: BoardRequest
    empreinte: str
    categories: list[str]


def memoriser_catalogue(choix: FournisseursDuBoard) -> None:
    """Réutiliser la liste déjà présentée, sans relire un catalogue en ligne avant le clic."""
    _modeles_proposes.clear()
    _modeles_proposes.update({f.fournisseur: [m.id for m in f.modeles] for f in choix.disponibles})


def service(fournisseur: str, modele: str, effort: str) -> Any:
    if fournisseur == "chatgpt":
        raise ErreurPourEcran(
            "Le débat nécessite une clé d’API ou Ollama. ChatGPT est réservé au chat."
        )
    if fournisseur == "ollama" and est_modele_ollama_cloud(modele):
        raise ErreurPourEcran(board._refus_modele_cloud(modele))
    instance = llm.get_llm_service_for_provider(
        fournisseur,
        model_override=modele,
        effort_override=effort,
        max_tokens_override=board.max_tokens_recommande(modele)
        or board.PLANCHER_MAX_TOKENS_CONSEILLER,
        bascule_circuit=False,
    )
    if not instance or (instance.config.provider.value, instance.config.model) != (
        fournisseur,
        modele,
    ):
        raise ErreurPourEcran("Service indisponible. Vérifie les modèles et les clés du débat.")
    if fournisseur == "ollama" and destination_cloud(instance.config) is not None:
        raise ErreurPourEcran("Le débat local nécessite un serveur Ollama sur cet ordinateur.")
    return instance


def _places_locales(demande: BoardRequest) -> dict[str, tuple[str, str]]:
    choix = demande.ollama_models or {}
    for modele in choix.values():
        if est_modele_ollama_cloud(modele):
            raise ErreurPourEcran(board._refus_modele_cloud(modele))
    if urlsplit(settings.ollama_base_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ErreurPourEcran("Le débat local nécessite un serveur Ollama sur cet ordinateur.")
    board.verifier_service_board(demande)
    # Même à vide, compter_payload réserve 512 jetons au gabarit Ollama.
    # Vérifier le poste avant de choisir les modèles du débat, y compris au lancement.
    if ollama_budget.plafond_memoire() < board.PLANCHER_MAX_TOKENS_CONSEILLER + 512:
        raise ErreurPourEcran(
            "Ce poste manque de mémoire pour le débat local, mais tu peux choisir "
            "le mode Cloud ou utiliser un poste avec plus de mémoire."
        )
    noms = {"therese": "synthesis", **{r.value: r.value for r in AdvisorRole}}
    defaut = ""
    if not all(choix.get(nom) for nom in noms.values()):
        principal = board.get_llm_service().config
        if principal.provider.value == "ollama" and not est_modele_ollama_cloud(principal.model):
            defaut = principal.model
        if not defaut:
            defaut = llm.detect_default_ollama_model()
    return {agent: ("ollama", choix.get(nom) or defaut) for agent, nom in noms.items()}


def _places_cloud(demande: BoardRequest) -> dict[str, tuple[str, str]]:
    principal = board.get_llm_service().config
    nom = principal.provider.value
    board.verifier_service_board(demande, nom)
    disponibles = board.fournisseurs_avec_cle()
    fournisseurs = board.resoudre_les_fournisseurs(
        demande.fournisseurs, list(AdvisorRole), disponibles, principal=nom
    )
    board._verifier_la_synthese(nom, disponibles)
    modeles = board.resoudre_les_modeles(demande.modeles, fournisseurs, _modeles_proposes)
    places = {"therese": (nom, principal.model)}
    for role, fournisseur in fournisseurs.items():
        modele = modeles[role]
        if not modele:
            raise ErreurPourEcran("Choisis un modèle pour chaque conseiller.")
        places[role.value] = (fournisseur, modele)
    return places


@dataclass
class Table:
    demande: BoardRequest
    services: dict[str, Any]
    limites: Any
    ouverture: dict[str, Any]

    @property
    def local(self) -> bool:
        return bool(self.demande.mode == BoardMode.SOVEREIGN)

    @property
    def categories(self) -> list[str]:
        return [] if self.local else list(CATEGORIES_DEBAT)

    def empreinte(self) -> bytes:
        contenu = [
            self.demande.model_dump(mode="json"),
            self.ouverture,
            self.categories,
            str(settings.data_dir),
            [s.config.base_url for s in self.services.values()],
        ]
        return hashlib.sha256(json.dumps(contenu, sort_keys=True).encode()).digest()

    def preparer(self) -> dict[str, Any]:
        numero = str(uuid4())
        _cartes[numero] = self.empreinte()
        if len(_cartes) > 32:
            _cartes.popitem(last=False)
        return dict(
            self.ouverture,
            mode=self.demande.mode.value,
            categories=self.categories,
            empreinte=numero,
        )

    def confirmer(self, carte: Confirmation) -> bool:
        return (
            carte.categories == self.categories
            and _cartes.pop(carte.empreinte, None) == self.empreinte()
        )


def dresser(demande: BoardRequest) -> Table:
    if demande.advisors is not None and sorted(demande.advisors) != sorted(AdvisorRole):
        raise ErreurPourEcran("Le débat réunit les cinq conseillers.")
    local = demande.mode == BoardMode.SOVEREIGN
    places = _places_locales(demande) if local else _places_cloud(demande)
    limites = board.plafonds_debat(local=local)
    services = {}
    participants = []
    for index, (agent, (fournisseur, modele)) in enumerate(places.items()):
        services[agent] = service(fournisseur, modele, "medium")
        config = (
            {"name": "Thérèse", "color": "#0F766E"}
            if agent == "therese"
            else ADVISOR_CONFIG[AdvisorRole(agent)]
        )
        participants.append(
            dict(
                id=agent,
                personnage=config["name"],
                couleur=config["color"],
                place=index,
                present=True,
                fournisseur=fournisseur,
                modele=modele,
                tarif_connu=board.tarif_connu_board(fournisseur, modele),
            )
        )
    return Table(
        demande,
        services,
        limites,
        dict(
            participants=participants,
            plafond_usd=limites.plafond_usd,
            appels_max=11 if local else 25,
            recherche_web=not local and recherche_web_autorisee(),
        ),
    )
