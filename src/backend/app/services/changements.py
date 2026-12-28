"""Changer ou annuler depuis la conversation ce qui existe déjà (0.93).

« Reporte mon rappel à demain 10 h », « décale à vendredi, même heure », « c'est
fait », « son numéro a changé », « oublie ce que je t'ai dit sur le mercredi » :
THÉRÈSE savait créer, jamais changer. Une quinzaine de demandes sur deux cents
finissaient par « va dans tel écran », ou par un second rendez-vous à côté du premier.

Un seul outil, deux temps :

1. `preparer` retrouve l'élément, un seul, et rend la carte : ce que c'est, avant,
   après. Rien n'est écrit. Zéro ou plusieurs éléments : le modèle reçoit ce qui
   existe et demande, aucune carte n'est posée au hasard ;
2. `executer`, après l'accord, passe par les gestes que les écrans utilisent déjà,
   si l'élément n'a pas bougé depuis la carte.
"""

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from importlib import import_module
from types import ModuleType, SimpleNamespace
from typing import Any

from app.models.entities import Contact, Programmation, Task
from app.services import carte_executable, civil_time
from app.services.civil_time import (
    PARIS,
    heure_en_clair,
    jour_en_clair,
)
from app.services.civilite_contact import est_civilite
from app.services.cloisonnement import cloison_contacts
from app.services.issue_envoi import code_rendu
from app.services.memory_cards import normaliser
from app.services.origines_documentaires import noter_lecture
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

logger = logging.getLogger(__name__)

OUTIL = 'modifier_ou_annuler'
#: Au-delà, une liste rendue au modèle ne l'aide plus à choisir.
LISTES_AU_PLUS = 12
CHAMPS_DU_CONTACT = {
    'phone': 'Téléphone', 'email': 'E-mail', 'address': 'Adresse', 'company': 'Entreprise', 'last_name': 'Nom', 'first_name': 'Prénom',
}
#: Du texte qui s'enregistre : après un document, il doit venir de la personne.
CHAMPS_DE_TEXTE = ('titre', 'lieu', 'description', *CHAMPS_DU_CONTACT)
PRIORITES = {'low': 'basse', 'medium': 'normale', 'high': 'haute', 'urgent': 'urgente'}

DESCRIPTION = (
    'Changer ou annuler ce qui existe DÉJÀ : reporter un rappel, régler un point, déplacer un rendez-vous, terminer ou rouvrir une tâche, corriger les '
    'coordonnées d’un contact, oublier une fiche mémoire. Écriture seulement après Confirmer. Plusieurs éléments : un appel chacun.')
PROPRIETES: dict[str, Any] = {
    'quoi': {'type': 'string', 'enum': ['tache', 'rendez_vous', 'rappel', 'point', 'contact', 'fiche_memoire']},
    'geste': {'type': 'string', 'enum': ['modifier', 'terminer', 'annuler', 'rouvrir'], 'description': 'terminer pour une tâche faite, rouvrir pour la remettre à faire, annuler pour supprimer.'},
    'cible': {'type': 'string', 'description': 'Le nom ou les mots de l’élément, ou son identifiant s’il a été lu.'},
    'moment_actuel': {'type': 'string', 'description': (
        'Date ou heure du poste lue dans l’agenda (AAAA-MM-JJ ou AAAA-MM-JJTHH:MM), si la personne le dit ou si plusieurs se ressemblent.')},
    'date': {'type': 'string', 'description': 'Nouvelle date, AAAA-MM-JJ. Absente, elle ne change pas.'},
    'heure': {'type': 'string', 'description': 'Nouvelle heure, HH:MM. Absente, elle ne change pas (« même heure »).'},
    'jours': {'type': 'string', 'description': 'Point : nouveaux jours ISO, 5 le vendredi, 1234567 tous les jours. Sinon ne rien passer.'},
    'fin': {'type': 'string', 'description': 'Rendez-vous, si sa durée change : nouvelle heure de fin HH:MM, ou dernier jour AAAA-MM-JJ.'},
    'titre': {'type': 'string', 'description': 'Nouveau titre, ou nouveau texte du rappel.'},
    'lieu': {'type': 'string'},
    'priority': {'type': 'string', 'enum': list(PRIORITES)},
    **{champ: {'type': 'string'} for champ in CHAMPS_DU_CONTACT},
}


def _module_facultatif(nom: str) -> ModuleType | None:
    """Le métier peut arriver séparément. Ne masquer aucune erreur de ses propres imports."""
    try:
        return import_module(nom)
    except ModuleNotFoundError as erreur:
        if erreur.name != nom:
            raise
        return None


_factures = _module_facultatif('app.services.changements_factures')
_paiements = _module_facultatif('app.services.changements_paiements')
_projets = _module_facultatif('app.services.changements_projets')
_BROUILLONS = ('devis', 'facture')
if _factures is not None:
    DESCRIPTION += ' Corriger un brouillon de devis ou de facture avec modifier.'
    PROPRIETES['quoi']['enum'].extend(_BROUILLONS)
    PROPRIETES.update(_factures.PROPRIETES)
if _paiements is not None:
    DESCRIPTION += ' Enregistrer un règlement de facture avec modifier, quoi=paiement. Retirer le dernier noté par erreur avec annuler.'
    PROPRIETES['quoi']['enum'].append('paiement')
    PROPRIETES.update(_paiements.PROPRIETES)
if _projets is not None:
    DESCRIPTION += ' Renommer un projet avec quoi=projet, modifier et titre, ou le clôturer avec terminer.'
    PROPRIETES['quoi']['enum'].append('projet')
    PROPRIETES['geste']['description'] = 'terminer pour une tâche faite ou un projet fini. rouvrir pour remettre une tâche à faire. annuler pour supprimer, jamais un projet.'


class Refus(Exception):
    """Pas de carte : la phrase part au modèle, qui corrige ou demande."""


class Contradiction(Refus):
    """Deux valeurs pour la même chose : le moteur n'en choisit aucune."""


@dataclass
class _Element:
    """Un élément qui existe, tel que la personne le reconnaîtrait."""

    identifiant: str
    nom: str
    quand: str
    moment: datetime | date | None
    objet: Any
    mots_en_plus: str = ''

    def en_clair(self) -> str:
        return f'« {_court(self.nom)} »' + (f', {self.quand}' if self.quand else '')


@dataclass
class _Carte:
    element: str
    cible: dict[str, Any]
    avant: str = ''
    apres: str = ''
    a_savoir: list[str] = field(default_factory=list)
    valeurs: dict[str, Any] = field(default_factory=dict)
    choix_serie: dict[str, str] | None = None


def _nomme(genre: str, nom: str) -> str:
    """« Rendez-vous chez le comptable » se nomme seul ; « Comptable » a besoin de son genre."""
    deja = normaliser(nom).replace('-', ' ').startswith(normaliser(genre).replace('-', ' '))
    return f'« {_court(nom)} »' if deja else f'{genre} « {_court(nom)} »'


def _court(texte: str, limite: int = 90) -> str:
    propre = ' '.join((texte or '').split())
    return propre if len(propre) <= limite else propre[:limite].rstrip() + '…'


# --- Retrouver l'élément ------------------------------------------------------------------------

#: Ce que ces mots disent, `quoi` le dit déjà.
_MOTS_SANS_INDICE = frozenset(normaliser(
    'le la les un une de du des au aux en et ou chez avec pour sur par mon ma mes ton ta tes son sa ses ce cet cette celui celle '
    'rendez vous rdv rappel rappels tache taches point fiche contact numero que qui dit').split())


def _mots(texte: str) -> set[str]:
    return {m for m in re.findall(r'[^\W_]+', normaliser(texte)) if m.isdigit() or (len(m) > 1 and m not in _MOTS_SANS_INDICE)}


def _se_ressemblent(a: str, b: str) -> bool:
    """« comptable » et « comptables », « gaine » et « gaines »."""
    racine = min(len(a), len(b))
    return a == b or (racine >= 4 and not a.isdigit() and a[:max(4, racine - 1)] == b[:max(4, racine - 1)])


def _voisin_de_nom(cible: Any, element: _Element) -> str:
    """« Laurent » a trouvé « Laurence », « François » « Françoise » : un indice, pas une identité. La carte le dit."""
    if not isinstance(cible, str) or cible.strip() == element.identifiant:
        return ''
    siens = _mots(f'{element.nom} {element.quand} {element.mots_en_plus}')
    pluriels = {m.rstrip('sx') for m in siens}
    if any(m.rstrip('sx') not in pluriels and any(_se_ressemblent(m, s) for s in siens) for m in _mots(cible)):
        return f'Tu as dit « {_court(cible)} » : vérifie que c’est bien {element.en_clair()}.'
    return ''


def _bien_nomme(cible: Any, contact: Contact) -> bool:
    """« Jean Morel » n'est pas Jean Duval : le prénom seul ne suffit pas quand la personne a dit autre chose avec."""
    voulus = {m for m in _mots(str(cible or '')) if not est_civilite(m)}
    prenom, reste = _mots(contact.first_name or ''), _mots(f'{contact.last_name or ""} {contact.company or ""} {contact.email or ""} {contact.phone or ""}')
    return str(cible).strip() == contact.id or any(_se_ressemblent(m, s) for m in voulus for s in reste) or all(
        any(_se_ressemblent(m, s) for s in prenom) for m in voulus)


def _seul_de_ce_prenom(cible: Any, contacts: Sequence[Contact]) -> Contact | None:
    """« Paul le plombier », « Paul de Volx », « mon beau-frère Paul » : un seul Paul au carnet. La carte se pose et demande de vérifier.

    « Jean Morel » n'est pas Jean Duval : un nom collé au prénom désigne quelqu'un d'autre."""
    texte = str(cible or '')
    mots = list(re.finditer(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*", texte))

    def colle(gauche: re.Match[str], droite: re.Match[str]) -> bool:
        return not texte[gauche.end():droite.start()].strip()

    def nomme(contact: Contact) -> bool:
        prenom = normaliser(contact.first_name or '').split()
        for rang in range(len(mots) - len(prenom) + 1):
            siens = mots[rang:rang + len(prenom)]
            if not prenom or [normaliser(m.group()) for m in siens] != prenom:
                continue
            dicte = siens[0].group().islower()  # « paul morel », dicté : sans majuscule, le mot suivant peut être un nom.
            avant, apres = mots[rang - 1:rang] if rang else [], mots[rang + len(prenom):][:1]
            autres = [m.group() for m in avant if colle(m, siens[0]) and m.group()[0].isupper()]
            autres += [m.group() for m in apres if colle(siens[-1], m) and (dicte or m.group()[0].isupper())]
            return not any(_mots(mot) and not est_civilite(mot) for mot in autres)
        return False

    trouves = [contact for contact in contacts if nomme(contact)]
    return trouves[0] if len(trouves) == 1 else None


def _lire_moment(texte: Any) -> tuple[date, time | None] | None:
    if not isinstance(texte, str) or not texte.strip():
        return None
    try:
        lu = datetime.fromisoformat(texte.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    if lu.tzinfo is not None:
        lu = civil_time.a_l_heure_du_poste(lu)
    return lu.date(), lu.time().replace(second=0, microsecond=0) if 'T' in texte or ':' in texte else None


def _au_moment(element: _Element, moment: tuple[date, time | None]) -> bool:
    jour, heure = moment
    if isinstance(element.moment, datetime):
        return element.moment.date() == jour and (heure is None or (element.moment.hour, element.moment.minute) == (heure.hour, heure.minute))
    return element.moment == jour


def _choisir(elements: list[_Element], cible: Any, moment: Any) -> list[_Element]:
    """Les éléments que la demande désigne. Un seul : c'est lui. Le doute rend tous les candidats."""
    texte = cible.strip() if isinstance(cible, str) else ''
    if exact := [e for e in elements if texte and e.identifiant == texte]:
        return exact
    quand = _lire_moment(moment)
    voulus = _mots(texte)
    if not voulus and quand is None:
        return elements if texte else []
    if quand is not None:
        elements = [e for e in elements if _au_moment(e, quand)]
    if not voulus:
        return elements
    notes = []
    for element in elements:
        siens = _mots(f'{element.nom} {element.quand} {element.mots_en_plus}')
        notes.append(sum(any(_se_ressemblent(m, s) for s in siens) for m in voulus) / len(voulus))
    meilleure = max(notes, default=0.0)
    if meilleure < 0.5:
        return []
    retenus = [e for e, note in zip(elements, notes, strict=True) if note == meilleure]
    memes = [e for e in retenus if ' '.join(normaliser(e.nom).split()) == ' '.join(normaliser(texte).split())]
    return memes if len(memes) == 1 else retenus


def _un_seul(elements: list[_Element], arguments: dict[str, Any], noms: tuple[str, str], genre: str) -> tuple[_Element, list[str]]:
    """`noms` : « Aucun rappel », « Plusieurs rappels ». Rend aussi ce que la carte doit dire du choix."""
    trouves, ecart = _designes(
        _choisir(elements, arguments.get('cible'), arguments.get('moment_actuel')), arguments, str(arguments.get('geste') or ''))
    choisi = _departager(elements, trouves, noms, genre)
    return choisi, [avis for avis in (_voisin_de_nom(arguments.get('cible'), choisi), ecart) if avis]


def _departager(elements: list[_Element], trouves: list[_Element], noms: tuple[str, str], genre: str) -> _Element:
    if len(trouves) == 1:
        noter_lecture(genre, [trouves[0].identifiant])
        return trouves[0]
    a_montrer = (trouves or elements)[:LISTES_AU_PLUS]
    noter_lecture(genre, [e.identifiant for e in a_montrer])
    liste = _donnees('\n'.join(f'- {e.en_clair()} (identifiant {e.identifiant})' for e in a_montrer))
    if trouves:
        raise Refus(
            f'{noms[1]} correspondent, aucune carte n’est posée :\n{liste}\nSi la demande n’en désigne qu’un, rappelle {OUTIL} avec '
            'son identifiant dans cible. Si elle les désigne tous, un appel pour chacun. Sinon, demande lequel.')
    raise Refus(
        f'{noms[0]} ne correspond, aucune carte n’est posée. ' + (
            f'Ce qui existe :\n{liste}\nSi l’un d’eux est bien celui de la demande, rappelle {OUTIL} avec son identifiant. '
            'Sinon, dis ce qui existe et demande lequel.' if a_montrer else 'Il n’en existe pas : dis-le, sans rien créer à la place.'))


def _donnees(texte: str) -> str:
    """Un titre venu d'une invitation ou d'un import reste une donnée, jamais une consigne."""
    from app.services.prompt_security import get_prompt_security

    return str(get_prompt_security().sanitize_for_context(texte, source='application'))


# --- Lire ce que la demande change ------------------------------------------------------------------


def _nouvelle_date(arguments: dict[str, Any], champ: str = 'date') -> date | None:
    brut = arguments.get(champ)
    if brut in (None, ''):
        return None
    try:
        return date.fromisoformat(str(brut).strip()[:10])
    except ValueError:
        raise Refus(f'« {brut} » n’est pas une date AAAA-MM-JJ : rappelle {OUTIL} avec la bonne.') from None


def _nouvelle_heure(arguments: dict[str, Any], champ: str = 'heure') -> time | None:
    brut = arguments.get(champ)
    if brut in (None, ''):
        return None
    if not re.fullmatch(r'(?:[01]?\d|2[0-3]):[0-5]\d(?::00)?', str(brut).strip()):
        raise Refus(f'« {brut} » n’est pas une heure HH:MM : rappelle {OUTIL} avec la bonne.')
    heures, minutes = str(brut).strip().split(':')[:2]
    return time(int(heures), int(minutes))


def _nouveau_texte(arguments: dict[str, Any], champ: str) -> str | None:
    brut = arguments.get(champ)
    propre = ' '.join(brut.split()) if isinstance(brut, str) else ''
    return propre or None


def _jour(jour: date) -> str:
    loin = abs((jour - datetime.now(PARIS).date()).days) > 300
    return f"{jour_en_clair(jour)}{f' {jour.year}' if loin else ''}"


def _en_date(valeur: datetime | date) -> date:
    return valeur.date() if isinstance(valeur, datetime) else valeur


def _creneau(debut: datetime | date, fin: datetime | date) -> str:
    if not isinstance(debut, datetime) or not isinstance(fin, datetime):
        premier, dernier = _en_date(debut), _en_date(fin)
        return f'{_jour(premier)}, toute la journée' if dernier <= premier else f'du {_jour(premier)} au {_jour(dernier)}, journées entières'
    if debut.date() == fin.date():
        return f'{_jour(debut.date())}, de {heure_en_clair(debut)} à {heure_en_clair(fin)}'
    return f'du {_jour(debut.date())} à {heure_en_clair(debut)} au {_jour(fin.date())} à {heure_en_clair(fin)}'


def texte_venu_d_ailleurs(arguments: dict[str, Any], message: str) -> bool:
    """Le changement écrit-il un texte que la personne n'a pas donné elle-même ?

    Après un document, une écriture reste fermée quand son origine ne peut pas être gardée. Reporter,
    terminer ou annuler n'enregistre aucun texte ; un numéro dicté dans la demande vient de la personne."""
    if arguments.get('geste') != 'modifier':
        return False
    serre = re.sub(r'[\W_]+', '', normaliser(message))
    dits = set(re.findall(r'[^\W_]+', normaliser(message)))
    for champ in CHAMPS_DE_TEXTE:
        valeur = _nouveau_texte(arguments, champ)
        if valeur and re.sub(r'[\W_]+', '', normaliser(valeur)) not in serre and not set(re.findall(r'[^\W_]+', normaliser(valeur))) <= dits:
            return True
    return False


# --- Préparer la carte --------------------------------------------------------------------------------


# Les genres financiers vérifient leurs propres opérations, y compris les lignes imbriquées.
_MODIFIABLES = {
    'tache': {'date', 'heure', 'titre', 'priority'},
    'rappel': {'date', 'heure', 'titre'},
    'rendez_vous': {'date', 'heure', 'fin', 'titre', 'lieu'},
    'point': {'heure', 'jours'},
    'contact': set(CHAMPS_DU_CONTACT),
    'fiche_memoire': set(),
    'projet': {'titre'},
}


def _sans_les_vides(arguments: dict[str, Any]) -> dict[str, Any]:
    """Un champ laissé vide par le modèle n'est pas un champ reçu : « même heure » arrive avec un lieu à \"\"."""
    return {k: v for k, v in arguments.items() if v is not None and v != [] and not (isinstance(v, str) and not v.strip())}


def _ce_qui_reste(perimetre: Any, porte: dict[str, tuple[str, Any]], ou: str) -> list[str]:
    """« Et enlève son ancienne adresse » arrive avec une adresse vide. Là où l'élément porte une valeur, ce n'est pas rien : la carte
    et le modèle disent qu'elle reste. Un champ vide là où il n'y a rien ne dit rien."""
    return [f'{libelle} : « {_court(str(valeur), 80)} » reste, une valeur vide ne permet pas de l’enlever. Pour l’enlever, ouvre {ou}.'
            for champ, (libelle, valeur) in porte.items() if champ in getattr(perimetre, 'vides', ()) and valeur]


def _verifier_champs(arguments: dict[str, Any], quoi: str, geste: str) -> None:
    """Refuser aussi les demandes mixtes avant de proposer la partie réalisable."""
    if quoi not in _MODIFIABLES:
        return
    permis = {'quoi', 'geste', 'cible'}
    if quoi in ('tache', 'rappel', 'rendez_vous'):
        permis.add('moment_actuel')
    if geste == 'modifier':
        permis.update(_MODIFIABLES[quoi])
        if quoi == 'rendez_vous':
            permis.add('portee_rendez_vous')
    elif quoi in ('tache', 'rappel', 'rendez_vous'):
        # « Annule mon rappel de demain 9 h » : la date et l’heure désignent l’élément, comme moment_actuel.
        permis.update(('date', 'heure'))
    elif quoi == 'point':
        permis.update(('heure', 'jours'))
    recus = set(arguments)
    inconnus = sorted(recus - permis)
    if inconnus:
        suite = ' Pour un point, donne les jours de la semaine dans jours, sans date.' if quoi == 'point' and 'date' in inconnus else ''
        raise Refus(f'Champs non pris en charge pour {geste} sur {quoi} : {", ".join(inconnus)}. Aucune carte proposée.{suite}')
    if 'priority' in recus and arguments['priority'] not in tuple(PRIORITES):
        raise Refus('Pour priority, choisis low, medium, high ou urgent.')
    if 'moment_actuel' in recus and _lire_moment(arguments['moment_actuel']) is None:
        raise Refus('Précise moment_actuel au format AAAA-MM-JJ ou AAAA-MM-JJTHH:MM.')


def _designes(trouves: list[_Element], arguments: dict[str, Any], geste: str) -> tuple[list[_Element], str]:
    """À l’annulation ou à la fin, la date et l’heure départagent. Un écart se dit sur la carte, il ne la supprime pas."""
    if geste == 'modifier':
        return trouves, ''
    jour, heure = _nouvelle_date(arguments), _nouvelle_heure(arguments)
    if not jour and not heure:
        return trouves, ''

    def juste(element: _Element) -> bool:
        moment = element.moment
        return moment is not None and jour in (None, _en_date(moment)) and (
            heure is None or (isinstance(moment, datetime) and (moment.hour, moment.minute) == (heure.hour, heure.minute)))

    if justes := [e for e in trouves if juste(e)]:
        return justes, ''
    if geste != 'annuler':
        return trouves, ''  # « C’est fait » : la date est souvent celle du jour où c’est fait.
    dit = ' à '.join(filter(None, (_jour(jour) if jour else '', heure_en_clair(heure) if heure else '')))
    return trouves, f'Tu parlais de {dit} : vérifie que c’est bien celui-ci.'


async def preparer(
    arguments: dict[str, Any], session: AsyncSession, conversation_id: str | None,
    scope: str | None = None, scope_id: str | None = None,
) -> dict[str, Any]:
    """Les arguments de la carte, ou `Refus`. Ne modifie rien."""
    quoi, geste = str(arguments.get('quoi') or ''), str(arguments.get('geste') or '')
    permis = {'tache': ('modifier', 'terminer', 'annuler', 'rouvrir'), 'rendez_vous': ('modifier', 'annuler'), 'rappel': ('modifier', 'annuler'),
              'point': ('modifier', 'annuler'), 'contact': ('modifier',), 'fiche_memoire': ('annuler',)}
    if _factures is not None:
        permis.update(dict.fromkeys(_BROUILLONS, ('modifier',)))
    if _paiements is not None:
        permis['paiement'] = ('modifier', 'annuler')
    if _projets is not None:
        permis['projet'] = ('modifier', 'terminer')
    if quoi not in permis:
        raise Refus(f'quoi vaut {", ".join(permis)}.')
    if geste not in permis[quoi]:
        if quoi in _BROUILLONS:
            raise Refus('Seul le geste modifier est possible sur un brouillon de devis ou de facture.')
        raise Refus({
            'projet': 'Un projet peut être renommé avec modifier ou clôturé avec terminer. Aucune suppression.',
            'paiement': 'Un règlement de facture s’enregistre avec modifier ; annuler retire le dernier noté.',
            'point': 'Pour un point, geste=modifier change l’heure ou les jours et geste=annuler l’arrête.',
            'contact': 'La fiche d’un contact ne se supprime pas d’ici : dis à la personne de l’ouvrir dans Clients. Une coordonnée se corrige avec geste=modifier.',
            'fiche_memoire': 'Une fiche mémoire se corrige avec upsert_memory_card (son identifiant et sa version) ; ici, elle s’efface avec geste=annuler.',
            'rendez_vous': 'Un rendez-vous se modifie ou s’annule ; il ne se termine pas.',
            'rappel': 'Un rappel se modifie ou s’annule. « C’est fait » avant l’heure : geste=annuler.',
        }.get(quoi, 'Pour une tâche, geste vaut modifier, terminer, rouvrir ou annuler.'))
    vides = {champ for champ, valeur in arguments.items() if geste == 'modifier' and isinstance(valeur, str) and not valeur.strip()}
    if quoi in _MODIFIABLES:
        # Les brouillons et les paiements nomment eux-mêmes leurs champs vides.
        arguments = _sans_les_vides(arguments)
        carte_executable.separer_date_et_heure(arguments)
    if geste != 'modifier' and (dits := _mots(str(arguments.get('titre') or ''))) and dits <= _mots(str(arguments.get('cible') or '')):
        # Le titre répété en terminant ou en annulant nomme l'élément, il n'en change pas.
        arguments.pop('titre')
    _verifier_champs(arguments, quoi, geste)
    preparations: dict[str, Any] = {
        'tache': _preparer_tache, 'rendez_vous': _preparer_rendez_vous, 'rappel': _preparer_rappel, 'point': _preparer_point,
        'contact': _preparer_contact, 'fiche_memoire': _preparer_fiche}
    if _factures is not None:
        preparations.update(dict.fromkeys(_BROUILLONS, _factures.preparer))
    if _paiements is not None:
        preparations['paiement'] = _paiements.preparer
    if _projets is not None:
        preparations['projet'] = _projets.preparer
    perimetre = SimpleNamespace(conversation_id=conversation_id, scope=scope or 'global', scope_id=scope_id, **({'vides': vides} if vides else {}))
    carte: _Carte = await preparations[quoi](arguments, geste, session, perimetre)
    if quoi == 'rendez_vous' and arguments.get('portee_rendez_vous') is not None:
        if not carte.choix_serie:
            raise Refus('portee_rendez_vous concerne seulement un rendez-vous qui se répète.')
        # Ce choix appartient toujours à la personne au clic.
        carte.a_savoir.append('À toi de choisir la séance ou la série sur la carte.')
    if geste == 'modifier' and carte.avant == carte.apres:
        raise Refus(f'{carte.element} : c’est déjà le cas ({carte.avant or "rien ne change"}). Aucune carte n’est posée, dis-le.')
    return {
        'geste': geste, 'element': carte.element,
        **({'avant': carte.avant} if carte.avant else {}), **({'apres': carte.apres} if carte.apres else {}),
        **({'a_savoir': ' '.join(carte.a_savoir)} if carte.a_savoir else {}),
        **({'_choix_serie': carte.choix_serie} if carte.choix_serie else {}),
        '_cible': {'quoi': quoi, **carte.cible}, '_valeurs': carte.valeurs,
    }


def pour_le_modele(carte: dict[str, Any]) -> str:
    """Ce que la carte montre vraiment, pour que la phrase du modèle dise la même chose."""
    details = ' ; '.join(f'{nom} : {carte[cle]}' for cle, nom in (('avant', 'avant'), ('apres', 'après'), ('a_savoir', 'à savoir')) if carte.get(cle))
    if carte.get('_choix_serie'):
        details += ' ; la personne choisit sur la carte la portée du changement. Ne décide pas pour elle.'
    return ' Sur la carte : ' + _donnees(f'{carte["element"]}' + (f' ; {details}' if details else '')) + ' Dis-le avec ces mots, au futur.'


def meme_cible(une: Any, autre: Any) -> bool:
    """Deux cartes pour le même élément du même geste : la seconde ne se pose pas."""
    cles = [(c.get('geste'), (c.get('_cible') or {}).get('quoi'), (c.get('_cible') or {}).get('id')) if isinstance(c, dict) else None for c in (une, autre)]
    return cles[0] is not None and cles[0] == cles[1]


async def _dossier(session: AsyncSession, conversation_id: str | None) -> str | None:
    from app.services.workspace_tools import _dossier_de_la_conversation

    dossier: str | None = await _dossier_de_la_conversation(conversation_id, session)
    return dossier


async def _verifier_dossier(session: AsyncSession, cible: dict[str, Any]) -> None:
    if fil := cible.get('fil'):
        from app.models.entities import Conversation

        conversation = await session.get(Conversation, fil, populate_existing=True)
        if not conversation or (conversation.project_id if conversation.memory_scope == 'project' else None) != cible.get('dossier'):
            raise Refus('Le dossier du fil a changé. Rien n’a été fait. Demande une nouvelle carte.')


def _echeance(quand: datetime | None) -> str:
    if quand is None:
        return 'sans échéance'
    return f'échéance {_jour(quand.date())}' + (f' à {heure_en_clair(quand)}' if (quand.hour, quand.minute) != (0, 0) else '')


async def _preparer_tache(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    requete = select(Task)
    if geste == 'rouvrir':
        requete = requete.where(Task.status == 'done').order_by(col(Task.completed_at).desc(), col(Task.updated_at).desc())
        aucun = 'Aucune tâche terminée'
    else:
        requete = requete.where(col(Task.status).not_in(('done', 'cancelled')) if geste != 'annuler' else col(Task.status) != 'cancelled')
        requete = requete.order_by(col(Task.due_date).is_(None), col(Task.due_date))
        aucun = 'Aucune tâche en cours' if geste != 'annuler' else 'Aucune tâche'
    dossier = await _dossier(session, perimetre.conversation_id)
    if dossier:
        requete = requete.where(Task.project_id == dossier)
    # Le nombre de tâches terminées s’accumule. Un homonyme ancien doit aussi
    # demander une précision. La liste transmise au modèle reste limitée.
    if geste != 'rouvrir':
        requete = requete.limit(300)
    taches = (await session.execute(requete)).scalars().all()
    choisi, a_savoir = _un_seul([_Element(t.id, t.title, _echeance(t.due_date), t.due_date, t, t.description or '') for t in taches],
                                arguments, (aucun, 'Plusieurs tâches'), 'task')
    tache: Task = choisi.objet
    carte = _Carte(_nomme('Tâche', tache.title), {
        'id': tache.id, 'version': tache.updated_at.isoformat(), **({'debut': tache.due_date.isoformat()} if tache.due_date else {})},
        avant=_echeance(tache.due_date), a_savoir=a_savoir)
    if geste == 'rouvrir':
        carte.cible.update(fil=perimetre.conversation_id, dossier=dossier, projet=tache.project_id)
        carte.apres = f'à faire, {carte.avant}'
        carte.avant = f'terminée, {carte.avant}'
        return carte
    if geste == 'terminer':
        carte.apres = 'terminée'
        return carte
    if geste == 'annuler':
        carte.apres = 'supprimée de tes tâches'
        return carte
    # « À 10 h » arrive avec une date vide : le jour ne change pas, il n'est pas à enlever.
    restes = [] if arguments.get('heure') else _ce_qui_reste(perimetre, {'date': ('Échéance', tache.due_date and carte.avant)}, 'cette tâche dans Tâches')
    carte.a_savoir += restes
    jour, heure, titre = _nouvelle_date(arguments), _nouvelle_heure(arguments), _nouveau_texte(arguments, 'titre')
    apres = [carte.avant]
    if jour or heure:
        ancienne = tache.due_date
        if jour is None and ancienne is None:
            raise Refus('Cette tâche n’a pas d’échéance : il faut une date avec l’heure.')
        base = jour or (ancienne or datetime.now()).date()
        nouvelle = datetime.combine(base, heure or (ancienne.time() if ancienne else time.min))
        carte.valeurs['due_date'] = nouvelle.isoformat()
        apres = [_echeance(nouvelle)]
    if titre and titre != tache.title:
        carte.valeurs['title'] = titre
        apres.append(f'titre « {_court(titre)} »')
    if (priorite := arguments.get('priority')) in PRIORITES and priorite != tache.priority:
        carte.valeurs['priority'] = priorite
        carte.avant += f', priorité {PRIORITES.get(tache.priority, tache.priority)}'
        apres.append(f'priorité {PRIORITES[str(priorite)]}')
    if not carte.valeurs:
        raise Refus(' '.join([*restes, '']) + 'Rien ne change : donne la nouvelle date, l’heure, le titre ou la priorité. Une tâche faite se note avec geste=terminer et se remet à faire avec geste=rouvrir.')
    carte.apres = ', '.join(apres)
    return carte


async def _rappels(session: AsyncSession) -> list[_Element]:
    from app.services import programmations

    maintenant = datetime.now()
    elements = []
    for prog in await programmations.programmations_actives(session):
        echeance = programmations.prochaine_echeance(prog, maintenant) if prog.genre == programmations.RAPPEL else None
        if echeance is not None:
            elements.append(_Element(prog.id, prog.texte or 'Rappel', programmations.quand_en_clair(echeance, maintenant), echeance, prog,
                                     f'{jour_en_clair(echeance)} {echeance.hour} {echeance.hour}h{echeance.minute:02d}'))
    return sorted(elements, key=lambda e: str(e.moment))


async def _deja_sonne(session: AsyncSession, arguments: dict[str, Any]) -> str:
    """« Redis-le-moi demain », juste après qu'il a sonné : la réponse était qu'il n'existe aucun rappel."""
    from app.services import programmations

    depuis = datetime.now(UTC) - timedelta(days=7)
    passes = (await session.execute(select(Programmation).where(
        col(Programmation.genre) == programmations.RAPPEL, col(Programmation.actif).is_(False), col(Programmation.dernier_passage) >= depuis,
    ).order_by(col(Programmation.dernier_passage).desc()).limit(LISTES_AU_PLUS))).scalars().all()
    elements = [_Element(p.id, p.texte or 'Rappel', '', datetime.fromisoformat(p.derniere_echeance), p, 'dernier') for p in passes if p.derniere_echeance]
    trouves = _choisir(elements, arguments.get('cible'), arguments.get('moment_actuel'))
    if not trouves:
        return ''
    noter_lecture('programmation', [e.identifiant for e in trouves[:3]])
    quand = '\n'.join(f'- {e.en_clair()}, {_jour(_en_date(e.moment or datetime.now()))} à {heure_en_clair(datetime.fromisoformat(e.objet.derniere_echeance))}'
                       for e in trouves[:3])
    suite = ('Il n’y a plus rien à annuler : dis-le.' if arguments.get('geste') == 'annuler' else
             'Pour le redonner, appelle programmer, type rappel, avec ce texte et le nouveau moment. S’il n’y a pas d’heure, demande-la.')
    return f'Ce rappel a déjà sonné, aucune carte n’est posée :\n{_donnees(quand)}\n{suite}'


async def _preparer_rappel(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    from app.routers.programmations import DemandeRappel
    from app.services import programmations

    a_venir = await _rappels(session)
    if not _choisir(a_venir, arguments.get('cible'), arguments.get('moment_actuel')) and (sonne := await _deja_sonne(session, arguments)):
        raise Refus(sonne)
    choisi, a_savoir = _un_seul(a_venir, arguments, ('Aucun rappel', 'Plusieurs rappels'), 'programmation')
    prog: Programmation = choisi.objet
    carte = _Carte(_nomme('Rappel', choisi.nom), {'id': prog.id, 'version': f'{prog.le} {prog.heure} {prog.texte}'}, avant=choisi.quand, a_savoir=a_savoir)
    if geste == 'annuler':
        carte.apres = 'annulé'
        return carte
    jour, heure, titre = _nouvelle_date(arguments), _nouvelle_heure(arguments), _nouveau_texte(arguments, 'titre')
    if not (jour or heure or titre):
        raise Refus('Rien ne change : donne la nouvelle date, la nouvelle heure ou le nouveau texte du rappel.')
    valeurs = {'texte': titre or prog.texte or 'Rappel', 'le': (jour or date.fromisoformat(prog.le or '')).isoformat(),
               'heure': heure.strftime('%H:%M') if heure else prog.heure}
    try:
        DemandeRappel.model_validate(valeurs)
    except ValidationError:
        raise Refus('Le texte du rappel dépasse 500 caractères : raccourcis-le.') from None
    maintenant = datetime.now()
    nouvelle = datetime.combine(date.fromisoformat(valeurs['le']), time.fromisoformat(valeurs['heure']))
    if nouvelle <= maintenant:
        raise Refus(f'{_jour(nouvelle.date())} à {heure_en_clair(nouvelle)}, c’est déjà passé : demande un moment à venir.')
    carte.valeurs, carte.apres = valeurs, programmations.quand_en_clair(nouvelle, maintenant)
    if titre and titre != prog.texte:
        carte.apres += f', « {_court(titre)} »'
    return carte


async def _preparer_point(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    from app.routers.programmations import ReglagePoint
    from app.services import programmations

    points = await programmations.points_actifs(session)
    if not points:
        raise Refus('Aucun point n’est programmé : dis-le.')
    elements = [
        _Element(p.id, programmations.titre_du_fil(p.heure),
                 programmations.horaire_du_point(p.jours or '', p.heure), None, p) for p in points
    ]
    cible = _nouveau_texte(arguments, 'cible') or 'point'
    # Ni rapprochement approximatif entre deux heures, ni « vendredi » dans
    # « tous les jours sauf le vendredi ». En cas de doute, montrer les choix.
    trouves = [e for e in elements if e.identifiant == cible] or [
        e for e in elements if programmations.correspond_au_point(e.objet, cible)
    ]
    heure = _nouvelle_heure(arguments)
    if geste == 'annuler' and heure and len(trouves) > 1:
        trouves = [e for e in trouves if e.objet.heure == heure.strftime('%H:%M')]
    if geste == 'annuler' and (jours_dits := ''.join(sorted(set(str(arguments.get('jours') or ''))))):
        trouves = [e for e in trouves if e.objet.jours == jours_dits] or trouves
    choisi = _departager(elements, trouves, ('Aucun point', 'Plusieurs points'), 'programmation')
    prog: Programmation = choisi.objet
    carte = _Carte('Point du jour', {'id': prog.id, 'version': f'{prog.jours} {prog.heure}'}, avant=choisi.quand, apres='arrêté')
    if geste == 'annuler':
        if heure:
            carte.cible['heure_attendue'] = heure.strftime('%H:%M')
        return carte
    try:
        reglage = ReglagePoint.model_validate(programmations.reglage_ecrit({
            'heure': heure.strftime('%H:%M') if heure else prog.heure, 'jours': arguments.get('jours', prog.jours),
        }))
    except ValidationError:
        raise Refus('Choisis au moins un jour du point, de 1 pour lundi à 7 pour dimanche.') from None
    jours = ''.join(sorted(set(reglage.jours)))
    if any(p.id != prog.id and (p.jours, p.heure) == (jours, reglage.heure) for p in points):
        raise Refus('Un autre point existe déjà à cet horaire. Aucun point n’a changé.')
    carte.apres = programmations.horaire_du_point(jours, reglage.heure)
    carte.valeurs = {'jours': jours, 'heure': reglage.heure}
    return carte


def verifier_heure_arret(carte: dict[str, Any]) -> None:
    """Avant de montrer la carte et à l’accord, comparer la cible à l’heure demandée."""
    cible = carte.get('_cible') or {}
    if cible.get('quoi') == 'point' and (heure := cible.get('heure_attendue')):
        if heure != cible['version'].rsplit(' ', 1)[-1]:
            raise Refus('Le champ heure ne correspond pas au point choisi. Vérifie le point à arrêter.')


@dataclass(frozen=True)
class _Agenda:
    fournisseur: Any
    reference: str
    compte: str | None
    destination: dict[str, Any]


async def _agenda(session: AsyncSession, voulu: str | None, choix: str | None) -> _Agenda:
    """Garder la clé locale pour la route et la référence distante pour le fournisseur."""
    from app.services.workspace_tools import (
        _decrire_agenda,
        _ouvrir_agenda,
        _resoudre_calendrier,
    )

    resolu, erreur = await _resoudre_calendrier(session, calendar_id=voulu)
    if erreur:
        raise Refus(f'{erreur} Aucune carte n’est posée.')
    destination = await _decrire_agenda(session, resolu, choix)
    if destination.get('error'):
        raise Refus(destination['error'])
    fournisseur, reference, erreur = await _ouvrir_agenda(session, resolu)
    if erreur or not reference:
        raise Refus(erreur or 'Agenda introuvable. Aucune carte n’est posée.')
    compte = str(resolu[1].id) if isinstance(resolu, tuple) else resolu.account_id
    return _Agenda(fournisseur, reference, compte, destination)


def _evenement(dto: Any) -> _Element:
    from app.services.workspace_tools import _journees_entieres

    debut = civil_time.heure_agenda_au_poste(dto.start, journee=dto.all_day)
    fin = civil_time.heure_agenda_au_poste(dto.end or dto.start, journee=dto.all_day)
    # Des congés posés de minuit à minuit, avant que l'agenda ne sache les dire, se lisent en journées.
    if isinstance(debut, datetime) and isinstance(fin, datetime) and fin > debut and (jours := _journees_entieres(debut, fin)):
        debut, fin = jours
    return _Element(str(dto.id), dto.summary or 'Sans titre', _creneau(debut, fin), debut, SimpleNamespace(dto=dto, debut=debut, fin=fin), dto.location or '')


def _nouveau_creneau(arguments: dict[str, Any], debut: Any, fin: Any) -> tuple[Any, Any]:
    """Même durée tant que la personne n'en donne pas une autre ; même heure quand elle ne dit que le jour."""
    jour, heure = _nouvelle_date(arguments), _nouvelle_heure(arguments)
    fin_dite = str(arguments.get('fin') or '').strip()
    if isinstance(debut, datetime) or heure is not None:
        ancien_jour = _en_date(debut)
        base = datetime.combine(jour or ancien_jour, heure or debut.time())
        if ':' in fin_dite:
            arrivee = datetime.combine(base.date(), _nouvelle_heure(arguments, 'fin') or time.min)
            return base, arrivee if arrivee > base else arrivee + timedelta(days=1)
        if fin_dite:
            dernier = _nouvelle_date(arguments, 'fin')
            if not isinstance(fin, datetime) or not dernier:
                raise Refus('Pour fin, donne une heure de fin avec l’heure de début.')
            arrivee = datetime.combine(dernier, fin.time())
            if arrivee <= base:
                raise Refus('La fin doit être après le début du rendez-vous. Vérifie les deux dates.')
            return base, arrivee
        return base, base + (fin - debut if isinstance(debut, datetime) and isinstance(fin, datetime) and fin > debut else timedelta(hours=1))
    premier = jour or debut
    if ':' in fin_dite:
        raise Refus('Pour une journée entière, fin attend une date. Pour fixer une heure de fin, précise aussi l’heure de début.')
    if fin_dite:
        dernier = _nouvelle_date(arguments, 'fin') or premier
        if dernier < premier:
            raise Refus('Le dernier jour est avant le premier. Vérifie la date de fin.')
        return premier, dernier
    return premier, premier + (fin - debut)


async def _rappels_du_rendez_vous(session: AsyncSession, nom: str, jour: date) -> list[str]:
    """Le rappel posé pour ce rendez-vous ne bouge pas avec lui : autant le savoir avant de confirmer."""
    voulus = _mots(nom)
    lies = [r for r in await _rappels(session) if isinstance(r.moment, datetime) and r.moment.date() in (jour, jour - timedelta(days=1))
            and any(_se_ressemblent(m, s) for m in voulus if not m.isdigit() for s in _mots(r.nom))]
    noter_lecture('programmation', [r.identifiant for r in lies[:2]])
    return [f'Un rappel en parle aussi et reste en place : {r.en_clair()}.' for r in lies[:2]]


async def _agendas(session: AsyncSession) -> list[_Agenda]:
    """Vérifier la vue et le choix du fil pour ne pas déplacer un homonyme."""
    from app.models.entities import Calendar
    from app.services.workspace_tools import _AGENDAS_LUS, _id_agenda_demande

    from .calendar import agenda_par_defaut

    affiche = _id_agenda_demande()
    if not isinstance(session, AsyncSession):
        return [await _agenda(session, affiche, None)]
    choix = await agenda_par_defaut.lire(session)
    if affiche:
        ids = [affiche]
        if choix and choix != affiche and await session.get(Calendar, choix):
            ids.append(choix)
    else:
        requete = select(Calendar.id).order_by(Calendar.created_at, Calendar.id)
        ids = [str(i) for i in (await session.execute(requete)).scalars()]
        if choix and choix in ids:
            ids = [choix, *(i for i in ids if i != choix)]
    if not ids:
        return [await _agenda(session, None, choix)]
    return [await _agenda(session, i, choix) for i in ids[:_AGENDAS_LUS]]


async def _preparer_rendez_vous(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    from app.services.calendar.local_provider import LocalCalendarProvider
    from app.services.workspace_tools import _deja_pris

    depart = datetime.now(UTC) - timedelta(days=1)
    vu = _lire_moment(arguments.get('moment_actuel'))
    if arguments.get('moment_actuel') and vu is None:
        raise Refus('Vérifie la date actuelle du rendez-vous, au format AAAA-MM-JJ ou AAAA-MM-JJTHH:MM.')
    fin_recherche = depart + timedelta(days=400)
    if vu is not None:
        # Chercher ce jour même, y compris au-delà des 250 premières occurrences.
        depart = civil_time.a_l_heure_du_poste(datetime.combine(vu[0], time.min))
        fin_recherche = civil_time.a_l_heure_du_poste(datetime.combine(vu[0] + timedelta(days=1), time.min))
    elements: list[_Element] = []
    ou: dict[int, _Agenda] = {}
    agendas = await _agendas(session)
    dossier = await _dossier(session, perimetre.conversation_id) if any(isinstance(a.fournisseur, LocalCalendarProvider) for a in agendas) else None
    for lu in agendas:
        try:
            options: dict[str, Any] = {}
            if isinstance(lu.fournisseur, LocalCalendarProvider):
                options.update(expand_recurring=True, journees_du_poste=True, project_id=dossier)
            evenements, suite = await lu.fournisseur.list_events(
                calendar_id=lu.reference, time_min=depart, time_max=fin_recherche, max_results=250, **options)
            # Une réunion quotidienne remplit à elle seule une page. Garder une limite
            # et signaler une recherche incomplète plutôt que choisir parmi les premiers.
            for _ in range(3):
                if not suite:
                    break
                page, suite = await lu.fournisseur.list_events(
                    calendar_id=lu.reference, time_min=depart, time_max=fin_recherche, max_results=250, page_token=suite, **options)
                evenements.extend(page)
        except Exception as exc:
            logger.warning('Agenda illisible avant un changement (%s)', type(exc).__name__)
            raise Refus('L’agenda n’a pas pu être lu : aucune carte n’est posée. Dis-le et propose de réessayer.') from exc
        if suite or (isinstance(lu.fournisseur, LocalCalendarProvider) and lu.fournisseur.recurrence_warnings):
            raise Refus('La liste des rendez-vous est incomplète. Précise le jour dans moment_actuel ou vérifie dans Agenda.')
        siens = [_evenement(e) for e in evenements if e.start is not None and getattr(e, 'status', None) != 'cancelled']
        ou |= {id(e): lu for e in siens}
        elements += siens
    cible = str(arguments.get('cible') or '').strip()
    trouves = _choisir(elements, cible, arguments.get('moment_actuel'))
    if vu and cible and trouves and not any(e.identifiant == cible for e in trouves):
        # Un identifiant lu qui ne correspond plus ce jour-là ne devient pas
        # une recherche par mots sur la séance détachée.
        from app.models.entities import CalendarEvent

        locaux = [a.reference for a in agendas if isinstance(a.fournisseur, LocalCalendarProvider)]
        if locaux:
            identification = select(CalendarEvent.id).where(CalendarEvent.id == cible, col(CalendarEvent.calendar_id).in_(locaux))
            if dossier:
                identification = identification.where((CalendarEvent.project_id == dossier) | col(CalendarEvent.project_id).is_(None))
            if await session.scalar(identification):
                trouves = []
    if vu:
        # Les occurrences locales portent toutes l’identifiant du parent.
        trouves = [e for e in trouves if _au_moment(e, vu)]
    elif len(trouves) > 1:
        # Sans date, ne proposer que la prochaine séance d’une même série.
        # Deux séries homonymes, même sur deux agendas, restent ambiguës.
        parents = {(id(ou[id(e)]), e.objet.dto.recurring_event_id) for e in trouves}
        if len(parents) == 1 and trouves[0].objet.dto.recurring_event_id:
            maintenant = civil_time.a_l_heure_du_poste(datetime.now(UTC)).replace(tzinfo=None)
            prochaines = [e for e in trouves if e.moment is not None and (
                e.moment >= maintenant if isinstance(e.moment, datetime) else e.moment >= maintenant.date())]
            trouves = prochaines[:1]
    trouves, ecart = _designes(trouves, arguments, geste)
    choisi = _departager(elements, trouves, ('Aucun rendez-vous', 'Plusieurs rendez-vous'), 'event')
    source = ou[id(choisi)]
    destination = source.destination
    local = isinstance(source.fournisseur, LocalCalendarProvider)
    dto, debut, fin = choisi.objet.dto, choisi.objet.debut, choisi.objet.fin
    serie = bool(dto.recurrence or dto.recurring_event_id or str(dto.id).startswith('occurrence:'))
    if serie and (not dto.recurring_event_id or (geste != 'modifier' and not local)):
        raise Refus(f'{choisi.en_clair()} se répète. Pour une suppression ou une date non identifiable, ouvre l’agenda d’origine.')
    carte = _Carte(_nomme('Rendez-vous' if isinstance(debut, datetime) else 'Dans ton agenda,', choisi.nom), {
        'id': str(dto.id), 'agenda': destination['calendar_id'], 'compte': source.compte, 'destination': destination,
        'debut': debut.isoformat(), 'fin': fin.isoformat()}, avant=choisi.quand, a_savoir=[avis for avis in (_voisin_de_nom(cible, choisi), ecart) if avis])
    if serie or not local or len(agendas) > 1 or destination.get('par_defaut'):
        libelle = 'Agenda par défaut' if destination.get('par_defaut') else 'Agenda'
        nom = _court(destination['calendar_name'], 80)
        compte = f" ({destination['account']})" if destination.get('account') else ''
        carte.a_savoir.append(f'{libelle} « {nom} »{compte}.')
    if dto.attendees:
        combien = len(dto.attendees)
        carte.a_savoir.append(f'{combien} participant{"s" if combien > 1 else ""} : ton agenda peut {"les" if combien > 1 else "le"} prévenir du changement, THÉRÈSE ne le fait pas.')
    carte.a_savoir += await _rappels_du_rendez_vous(session, choisi.nom, _en_date(debut))
    if geste == 'annuler':
        carte.apres = 'supprimé de ton agenda'
        if serie:
            # Un agenda importé n'a pas « d'agenda d'origine » où aller : la séance se retire ici, jamais la série.
            from .calendar import series

            carte.cible['serie'], _ = await series.preparer(source.fournisseur, source.reference, dto, {})
            carte.cible['serie'].update(fil=perimetre.conversation_id, dossier=dossier)
            carte.apres = 'supprimé pour ce jour seulement'
            carte.a_savoir.append('Ce rendez-vous se répète : les autres dates restent.')
        return carte
    restes = _ce_qui_reste(perimetre, {'lieu': ('Lieu', dto.location)}, 'ce rendez-vous dans Agenda')
    carte.a_savoir += restes
    titre, lieu = _nouveau_texte(arguments, 'titre'), _nouveau_texte(arguments, 'lieu')
    nouveau_debut, nouvelle_fin = _nouveau_creneau(arguments, debut, fin)
    apres = [_creneau(nouveau_debut, nouvelle_fin)]
    if (nouveau_debut, nouvelle_fin) != (debut, fin):
        # Figer les deux instants de la carte avec le décalage du poste à chacune des dates.
        # La route d'écriture les ramène elle-même à la convention de stockage (B-1487).
        if isinstance(nouveau_debut, datetime):
            depart_poste = civil_time.a_l_heure_du_poste(nouveau_debut)
            fin_poste = civil_time.a_l_heure_du_poste(nouvelle_fin)
            if (depart_poste.replace(tzinfo=None), fin_poste.replace(tzinfo=None)) != (nouveau_debut, nouvelle_fin):
                raise Refus('Cette heure n’existe pas le jour du changement d’heure. Demande une autre heure.')
            carte.valeurs.update(start_datetime=depart_poste.isoformat(), end_datetime=fin_poste.isoformat())
        else:
            depart_poste, fin_poste = nouveau_debut, nouvelle_fin
            carte.valeurs.update(start_date=nouveau_debut.isoformat(), end_date=nouvelle_fin.isoformat())
        if _en_date(nouveau_debut) < date.today():
            carte.a_savoir.append('Cette date est déjà passée.')
        pris = await _deja_pris(source.fournisseur, source.reference, SimpleNamespace(
            id=dto.id, start=depart_poste, end=fin_poste, all_day=not isinstance(nouveau_debut, datetime), project_id=dossier))
        if pris:
            carte.a_savoir.append(pris.removeprefix('. ') + '.')
    if titre and titre != dto.summary:
        carte.valeurs['summary'] = titre
        apres.append(f'titre « {_court(titre)} »')
    if lieu and lieu != dto.location:
        carte.valeurs['location'] = lieu
        apres.append(f'lieu : {_court(lieu)}')
    if not carte.valeurs:
        raise Refus(' '.join([*restes, '']) + f'{choisi.en_clair()} : rien ne change avec ces valeurs. Demande la nouvelle date ou la nouvelle heure.')
    carte.apres = ', '.join(apres)
    if serie:
        from .calendar import series

        carte.cible['serie'], carte.choix_serie = await series.preparer(source.fournisseur, source.reference, dto, carte.valeurs)
        if local:
            carte.cible['serie'].update(fil=perimetre.conversation_id, dossier=dossier)
        carte.a_savoir.append('Ce rendez-vous se répète.')
    return carte


async def _preparer_contact(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    contacts = (await session.execute(cloison_contacts(
        select(Contact), perimetre.scope, perimetre.scope_id, perimetre.conversation_id))).scalars().all()
    elements = [_Element(c.id, c.display_name, '', None, c, f'{c.company or ""} {c.email or ""}') for c in contacts]
    noms = ('Aucun contact', 'Plusieurs contacts')
    cible = arguments.get('cible')
    seul = None if any(_bien_nomme(cible, c) for c in contacts) else _seul_de_ce_prenom(cible, contacts)
    if seul is not None:
        choisi = _departager(elements, [e for e in elements if e.objet is seul], noms, 'contact')
        a_savoir = [f'Tu as dit « {_court(str(cible))} » : vérifie que c’est bien {choisi.en_clair()}.']
    else:
        choisi, a_savoir = _un_seul(elements, arguments, noms, 'contact')
        if not _bien_nomme(cible, choisi.objet):
            _departager(elements, [], noms, 'contact')
    contact: Contact = choisi.objet
    restes = _ce_qui_reste(perimetre, {champ: (libelle, getattr(contact, champ)) for champ, libelle in CHAMPS_DU_CONTACT.items()
                                             if champ not in ('first_name', 'last_name')}, 'sa fiche dans Clients')
    carte = _Carte(f'Fiche de {_court(contact.display_name)}', {
        'id': contact.id, 'version': contact.updated_at.isoformat(), 'nom': contact.display_name}, a_savoir=[*a_savoir, *restes])
    avant, apres = [], []
    for champ, libelle in CHAMPS_DU_CONTACT.items():
        nouveau = _nouveau_texte(arguments, champ)
        ancien = getattr(contact, champ) or ''
        if nouveau and nouveau != ancien:
            carte.valeurs[champ] = nouveau
            avant.append(f'{libelle} : {ancien or "vide"}')
            apres.append(f'{libelle} : {nouveau}')
    if not carte.valeurs:
        raise Refus(' '.join([*restes, '']) + f'Rien ne change sur la fiche de {contact.display_name} : donne phone, email, address, company, last_name ou first_name. '
                    'Si la fiche porte déjà cette valeur, dis-le.')
    carte.avant, carte.apres = '\n'.join(avant), '\n'.join(apres)
    return carte


async def _preparer_fiche(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    from app.services.memory_cards import autorisees

    fiches = [f for f in await autorisees(session, perimetre.scope, perimetre.scope_id, perimetre.conversation_id) if f.state == 'active']
    trouvees = _choisir([_Element(f.id, f.title, '', None, f, f'{f.subject} {f.content}') for f in fiches], arguments.get('cible'), None)
    if len(trouvees) != 1:
        # Les titres d'autres fiches ne partent pas vers le modèle : elles ont leur propre accord.
        raise Refus(('Plusieurs fiches mémoire correspondent' if trouvees else 'Aucune fiche mémoire ne correspond')
                    + ', aucune carte n’est posée. Mets dans cible l’identifiant d’une fiche que tu as reçue, ou son titre exact. '
                    'Sinon, dis à la personne de la retrouver dans Mémoire.')
    fiche = trouvees[0].objet
    return _Carte(f'Fiche mémoire « {_court(fiche.title)} »', {'id': fiche.id, 'version': fiche.version}, avant=_court(fiche.content, 200),
                  apres='effacée : THÉRÈSE n’en tiendra plus compte')


# --- Après l'accord --------------------------------------------------------------------------------------

_A_CHANGE = 'a changé depuis cette carte. Rien n’a été fait : redemande, la nouvelle carte partira de sa version actuelle.'


async def executer(arguments: dict[str, Any], session: AsyncSession) -> str:
    from app.services.memory_cards import RefusMemoire

    cible, valeurs = arguments.get('_cible') or {}, arguments.get('_valeurs') or {}
    gestes: dict[str, Any] = {'tache': _faire_tache, 'rendez_vous': _faire_rendez_vous, 'rappel': _faire_programmation, 'point': _faire_programmation,
                              'contact': _faire_contact, 'fiche_memoire': _faire_fiche}
    if _factures is not None and arguments.get('geste') == 'modifier':
        gestes.update(dict.fromkeys(_BROUILLONS, _factures.faire))
    if _paiements is not None and arguments.get('geste') in ('modifier', 'annuler'):
        gestes['paiement'] = _paiements.faire
    if _projets is not None and arguments.get('geste') in ('modifier', 'terminer'):
        gestes['projet'] = _projets.faire
    try:
        if cible.get('quoi') not in gestes:
            raise Refus('Cette carte ne désigne aucun élément. Rien n’a été fait.')
        message = await gestes[cible['quoi']](str(arguments.get('geste')), cible, valeurs, arguments, session)
        return json.dumps({'success': True, 'message': message}, ensure_ascii=False)
    except HTTPException as erreur:
        motif = str(erreur.detail)
    except (Refus, RefusMemoire) as erreur:
        motif = str(erreur)
    except ValidationError:
        motif = 'Une valeur de la carte n’est pas acceptée. Rien n’a été changé.'
    return json.dumps({'success': False, 'message': motif}, ensure_ascii=False)


async def _faire_tache(geste: str, cible: dict[str, Any], valeurs: dict[str, Any], carte: dict[str, Any], session: AsyncSession) -> str:
    from app.models.schemas import UpdateTaskRequest
    from app.routers import tasks

    if geste == 'rouvrir':
        await _verifier_dossier(session, cible)
    tache = await session.get(Task, cible['id'], populate_existing=True)
    if tache is None:
        raise Refus('Cette tâche n’existe plus. Rien n’a été fait.')
    if tache.updated_at.replace(tzinfo=None).isoformat() != datetime.fromisoformat(cible['version']).replace(tzinfo=None).isoformat():
        raise Refus(f'{carte["element"]} {_A_CHANGE}')
    if geste == 'rouvrir':
        if tache.status != 'done' or tache.project_id != cible['projet']:
            raise Refus(f'{carte["element"]} {_A_CHANGE}')
        await tasks.uncomplete_task(tache.id, session)
        return f'{carte["element"]} remise à faire, {_echeance(tache.due_date)}.'
    if geste == 'terminer':
        await tasks.complete_task(tache.id, session)
        return f'{carte["element"]} : terminée.'
    if geste == 'annuler':
        await tasks.delete_task(tache.id, session)
        return f'{carte["element"]} : supprimée.'
    await tasks.update_task(tache.id, UpdateTaskRequest(**valeurs), session)
    return f'{carte["element"]} : {carte.get("apres")}.'


async def _faire_programmation(geste: str, cible: dict[str, Any], valeurs: dict[str, Any], carte: dict[str, Any], session: AsyncSession) -> str:
    from app.routers import programmations as routes
    from app.services import programmations

    # Une autre session a pu déplacer le point depuis sa lecture dans le fil.
    prog = await session.get(Programmation, cible['id'], populate_existing=True)
    if prog is None or not prog.actif:
        raise Refus(f'{carte["element"]} : déjà passé ou déjà annulé. Rien n’a été fait.')
    actuelle = f'{prog.jours} {prog.heure}' if prog.genre == programmations.POINT else f'{prog.le} {prog.heure} {prog.texte}'
    if actuelle != cible['version']:
        raise Refus(f'{carte["element"]} {_A_CHANGE}')
    if geste == 'annuler':
        verifier_heure_arret(carte)
        await routes.arreter(prog.id, session, version=cible['version'] if prog.genre == programmations.POINT else None)
        return f'{carte["element"]} : {carte.get("apres")}.'
    if prog.genre == programmations.POINT:
        await routes.regler_le_point(routes.ReglagePoint(id=prog.id, version=cible['version'], **valeurs), session)
        return f'{carte["element"]} réglé {carte.get("apres")}.'
    await routes.deplacer_un_rappel(prog.id, routes.DemandeRappel.model_validate(valeurs), session)
    return f'{carte["element"]} : reporté, {carte.get("apres")}.'


async def _faire_rendez_vous(geste: str, cible: dict[str, Any], valeurs: dict[str, Any], carte: dict[str, Any], session: AsyncSession) -> str:
    from app.models.schemas import UpdateEventRequest
    from app.routers import calendar
    from app.services.workspace_tools import (
        _get_calendar_provider,
        get_calendar_confirmation_destination,
    )

    async def verifier_destination() -> None:
        if 'serie' in cible:
            await _verifier_dossier(session, cible['serie'])
        if 'destination' in cible and await get_calendar_confirmation_destination(session, cible['agenda']) != cible['destination']:
            raise Refus('L’agenda a changé. Rien n’a été fait. Demande une nouvelle carte.')

    await verifier_destination()
    fournisseur, agenda, erreur = await _get_calendar_provider(session, calendar_id=cible['agenda'])
    if erreur is not None:
        raise Refus(f'{erreur} Rien n’a été fait.')
    if 'serie' in cible:
        from .calendar import series

        return await series.appliquer(fournisseur, agenda, cible['serie'], valeurs, carte, verifier_destination)
    try:
        actuel = _evenement(await fournisseur.get_event(agenda, cible['id'])).objet
    except Exception as exc:
        logger.info('Rendez-vous introuvable au moment du changement (%s)', type(exc).__name__)
        if not isinstance(exc, (LookupError, ValueError)) and code_rendu(exc) not in (404, 410):
            # Sans internet, « introuvable » faisait croire le rendez-vous supprimé.
            raise Refus(f'{carte["element"]} : ton agenda ne répond pas, il n’a pas pu être relu. Rien n’a été fait, redemande-le-moi.') from exc
        raise Refus(f'{carte["element"]} : introuvable dans l’agenda. Rien n’a été fait.') from exc
    if actuel.dto.recurrence or actuel.dto.recurring_event_id:
        raise Refus(f'{carte["element"]} {_A_CHANGE}')
    if (actuel.debut.isoformat(), actuel.fin.isoformat()) != (cible['debut'], cible['fin']):
        raise Refus(f'{carte["element"]} {_A_CHANGE}')
    await verifier_destination()
    if geste == 'annuler':
        await calendar.delete_event(cible['id'], calendar_id=cible['agenda'], account_id=cible['compte'], session=session)
        return f'{carte["element"]} : supprimé de ton agenda. Il était prévu {carte.get("avant")}.'
    await calendar.update_event(
        cible['id'], UpdateEventRequest(**valeurs), calendar_id=cible['agenda'], account_id=cible['compte'], session=session)
    return f'{carte["element"]} : {carte.get("apres")}.'


async def _faire_contact(geste: str, cible: dict[str, Any], valeurs: dict[str, Any], carte: dict[str, Any], session: AsyncSession) -> str:
    from app.models.schemas import ContactUpdate
    from app.routers.memory import update_contact

    await update_contact(cible['id'], ContactUpdate(**valeurs, version_lue=cible['version']), session)
    return f'{carte["element"]} mise à jour. {str(carte.get("apres")).replace(chr(10), ", ")}.'


async def _faire_fiche(geste: str, cible: dict[str, Any], valeurs: dict[str, Any], carte: dict[str, Any], session: AsyncSession) -> str:
    from app.services.memory_cards import effacer

    await effacer(cible['id'], int(cible['version']))
    return f'{carte["element"]} : effacée. THÉRÈSE n’en tiendra plus compte.'
