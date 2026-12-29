"""Contexte d'exécution d'une génération de chat (0.47, phase fencing).

Le drapeau d'annulation historique était indexé par conversation : deux
générations chevauchées pouvaient fencer la mauvaise, et les outils ne
recevaient aucun signal. Le `ContexteExecution` est l'AUTORITÉ : un unique
token par génération alimente le flux SSE, l'adaptateur canonique, le
fallback d'indexation et les outils. Aucun service n'importe
`routers.chat` : le contexte descend du chat vers les handlers en
paramètre.

Promesse (design V2.1) : « aucun nouvel effet MÉTIER local après
observation de l'annulation » - la consignation du traitement et le
message partiel sont explicitement exclus.
"""

import asyncio
from dataclasses import dataclass, field
from datetime import date

# Classes d'effet des outils du dispatcher. Un outil non classé échappe au
# raisonnement d'annulation : le test de complétude le rend rouge.
#
# La classe décrit l'effet MÉTIER. Un outil « lecture seule » peut avoir des
# effets techniques d'infrastructure (ex. read_emails rafraîchit un token
# OAuth expiré, ce qui écrit en base) : ces effets ne créent aucune donnée
# métier et ne sont pas soumis à la promesse du fencing.
LECTURE_SEULE = "read_only"
MUTATION_LOCALE = "local_mutation"
MUTATION_EXTERNE = "external_mutation"

CLASSIFICATION_DES_OUTILS: dict[str, str] = {
    # Outils mémoire
    "upsert_memory_card": MUTATION_LOCALE,
    "create_contact": MUTATION_LOCALE,
    "create_project": MUTATION_LOCALE,
    "read_contact": LECTURE_SEULE,
    # Outils workspace
    "list_tasks": LECTURE_SEULE,
    "create_task": MUTATION_LOCALE,
    "programmer": MUTATION_LOCALE,
    # 0.93 : la carte dit ce qui change ; un agenda connecté suit la même règle que la création.
    "modifier_ou_annuler": MUTATION_LOCALE,
    "create_invoice": MUTATION_LOCALE,
    "read_emails": LECTURE_SEULE,
    "summarize_emails": LECTURE_SEULE,
    "send_email": MUTATION_EXTERNE,
    "search_emails": LECTURE_SEULE,
    "lire_piece_recue": LECTURE_SEULE,
    "list_calendar_events": LECTURE_SEULE,
    # Geste confirmé séparément (carte de confirmation) : la mutation
    # n'est PAS immédiate, le fencing du calendrier est hors périmètre.
    "create_calendar_event": MUTATION_LOCALE,
    "generate_document": MUTATION_LOCALE,
    "search_invoices": LECTURE_SEULE,
    # B3 : totalise l'encours en base, ne sort pas de la machine.
    "invoice_totals": LECTURE_SEULE,
    # 0.93 : calculs et totaux locaux, sans écriture ni envoi.
    "calculer": LECTURE_SEULE,
    "totaux_des_telechargements": LECTURE_SEULE,
    "compter_dans_un_fichier": LECTURE_SEULE,
    "search_files": LECTURE_SEULE,
    "read_file": LECTURE_SEULE,
    # Outils intégrés
    "web_search": MUTATION_EXTERNE,
    "browser_navigate": MUTATION_EXTERNE,
    # 0.92 (choix 3 de Ludo du 16/12) : la requête sort vers un site tiers et
    # son adresse peut porter des données. Sensible tant que l'accord de
    # tâche ne la couvre pas (couloir « enchainement »).
    "telecharger_donnees_web": MUTATION_EXTERNE,
}


def classe_de(nom: str) -> str:
    """Classe d'effet d'un outil. Un outil MCP inconnu est externe par
    nature : dans le doute, la classe la plus prudente."""
    return CLASSIFICATION_DES_OUTILS.get(nom, MUTATION_EXTERNE)


@dataclass
class DatesAgenda:
    """Jours effectivement lus. Chaque date écrite reste liée à son événement."""

    bornes: set[date] = field(default_factory=set)
    ecrites: dict[date, set[date]] = field(default_factory=dict)


@dataclass
class ContexteExecution:
    """Identité et token d'annulation d'UNE génération.

    Le token n'est jamais partagé entre générations : annuler la
    conversation pose le token de la génération COURANTE, jamais celui
    d'une génération remplacée.
    """

    generation_id: str | None = None
    arret: asyncio.Event = field(default_factory=asyncio.Event, repr=False)

    # Seulement des dates, aucune description de rendez-vous conservée.
    jours_agenda: DatesAgenda | None = field(default=None, repr=False)

    # Pour la carte du mail seulement. Ni le contenu ni les noms affichés ne font preuve.
    expediteurs_lus: set[str] = field(default_factory=set, repr=False)
    adresse_proche: str = field(default="", repr=False)

    def annulation_observee(self) -> bool:
        return self.arret.is_set()

    def demander_arret(self) -> None:
        self.arret.set()
