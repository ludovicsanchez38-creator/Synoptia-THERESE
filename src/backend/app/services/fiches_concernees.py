"""Quelles fiches mémoire concernent ce message ? (0.93, décision de Ludo du 22/12)

Toute préférence, toute correction et toute fiche liée à un client partaient avec chaque
message : au bout de deux heures, le numéro d'une cliente et un tarif accompagnaient
« quel temps de séchage pour cette peinture ? ». Une fiche part maintenant quand :

- elle parle d'une personne, et la demande la nomme (nom, prénom, entreprise), ou l'outil
  vient de lire sa fiche ;
- elle donne une valeur (tarif, congés, jours de travail, SIRET…), et la demande en a
  l'usage : un devis appelle le tarif, un rendez-vous appelle les jours de travail ;
- elle dit comment répondre (« tutoie-moi », « des phrases courtes ») : toujours, puisque
  rien dans la demande ne la réclamerait ;
- sinon, elle partage un vrai mot avec la demande.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from app.models.entities import Contact, MemoryCard
from app.services.memory_cards import _MOTS_COMMUNS, MOTS_VIDES, _donnees_nommees, mots, normaliser

if TYPE_CHECKING:
    from app.services.contacts_du_message import Noms

#: Au-delà, l'outil a lu une liste : il ne parle de personne en particulier.
_PERSONNES_LUES = 3


def _liste(texte: str) -> frozenset[str]:
    return frozenset(normaliser(texte).split())


#: Des mots de toutes les demandes : ils ne disent pas de quoi elle parle.
_FAIBLES = _MOTS_COMMUNS | _liste(
    "faire fais fait faut peux peut veux dis dire dit donne donner montre montrer envoie envoyer prépare préparer crée créer ajoute "
    "mets mettre prends prendre quel quelle quels quelles quoi quand comment combien son leur leurs notre votre nos sans sous vers chez "
    "entre depuis avant après encore aussi alors donc car puis ensuite bien merci bonjour salut oui non stp svp être été était sera seront ont "
    "avez avons suis cela ceci celle celui ceux trop très peu beaucoup autre autres même mêmes chaque ici jour jours semaine semaines "
    "mois année années ans euro euros petit petite grand grande aujourd hui demain hier")

MOTS_DE_TOUS_LES_JOURS = _FAIBLES

#: Ce qui, dans une demande, appelle une valeur qu'une fiche donne.
_USAGES: dict[str, frozenset[str]] = {
    "tarif": _liste("tarif tarifs prix taux coût coûts coûte coûtent combien chiffrer chiffrage chiffre montant montants heure heures horaire "
                    "devis facture factures facturer facturation avoir proposition offre prestation prestations euros ttc remise acompte budget"),
    "conge": _liste("congé congés vacances absence absences absent absente agenda rendez rdv dispo disponible disponibilité disponibilités planning "
                    "semaine demain libre libres créneau créneaux visite visiter réunion livraison passage passer venir "
                    "horaire horaires heure matin soir midi caler cale planifier reporter décaler déplacer rencontrer intervention commencer délai "
                    "lundi mardi mercredi jeudi vendredi samedi dimanche janvier février mars avril mai juin juillet août septembre octobre novembre "
                    "décembre été"),
}
_USAGES["siret"] = _USAGES["rib"] = _liste(
    "siret siren rib iban facture factures devis virement virements paiement payer payé régler réglé règlement banque")
_USAGES["telephone"] = _USAGES["mail"] = _USAGES["adresse"] = _liste(
    "téléphone numéro numéros portable mobile fixe mail mails email courriel courrier lettre signature signer coordonnées contact adresse "
    "écris écrire réponds répondre envoie envoyer appeler appelle rappeler joindre document word devis facture factures attestation")

#: « Je ne travaille jamais le mercredi » se rappelle quand on parle d'agenda, pas de peinture.
_HORAIRE_RE = re.compile(
    r"\b(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|matin|matinee|apres-midi|soiree?|disponib\w*|travaille\w*|horaires|fermee?s?|ouverte?s?)\b")
_CIVILITE_RE = re.compile(r"\b(?:m\.|mr\.?|mme\.?|mlle|dr\.?|monsieur|madame|mademoiselle|docteur|maitre)\s+(?=\w)")
#: « Envoie-lui », « son numéro » : la personne est dans la réponse précédente.
_REPRISE_RE = re.compile(r"\b(?:lui|elle|il|son|sa|ses|eux|elles|ils|leur|leurs)\b|-l[ae]s?\b")


def noms_de(contact: Contact) -> set[str]:
    noms: set[str] = mots(" ".join(p for p in (contact.first_name, contact.last_name, contact.company) if p))
    return noms


@dataclass
class Demande:
    """Le message, et ce qui aide à savoir de qui il parle."""

    texte: str
    #: La réponse précédente : « envoie-lui » y trouve sa personne.
    reponse_precedente: str = ""
    #: Ce que les outils ont rendu pendant ce tour : la fiche du contact qu'ils viennent de lire.
    outils: str = ""
    #: Le message de la personne à ce tour : une fiche qu'il a fait écrire le concerne.
    message_id: str | None = None
    termes: set[str] = field(init=False)
    forts: set[str] = field(init=False)
    noms: set[str] = field(init=False)

    def __post_init__(self) -> None:
        self.termes = mots(self.texte)
        self.forts = _forts(self.termes)
        self.noms = _noms_possibles(self.texte)


def _noms_possibles(texte: str) -> set[str]:
    """« M. Petit » nomme quelqu'un, « un petit devis » non : un mot de tous les jours demande sa majuscule."""
    majuscules = {normaliser(m) for m in re.findall(r"[^\W\d_]+", texte) if m[0].isupper()}
    noms: set[str] = {m for m in mots(texte) if m not in _FAIBLES or m in majuscules} - MOTS_VIDES
    return noms


def _forts(termes: Iterable[str]) -> set[str]:
    # Un nombre seul ne rapproche rien : « 2 mars » et « deux copies, 2 pages ».
    forts: set[str] = {m for m in termes if not m.isdigit()} - _FAIBLES
    return forts


def _texte(f: MemoryCard) -> str:
    # L'index ne porte pas le sujet. Vide (fiche ancienne ou importée), les propres mots de la fiche décident.
    return f"{normaliser(f.subject)} {f.search_text or normaliser(f'{f.title} {f.content}')}"


def personne_de(f: MemoryCard, carnet: Noms) -> tuple[Contact | None, set[str]] | None:
    """La personne dont parle la fiche, ou ses seuls noms si le carnet ne la connaît pas ; None : la fiche ne parle de personne."""
    if f.contact_id:
        contact = carnet.tous.get(f.contact_id)
        return contact, noms_de(contact) if contact else mots(f.subject)
    sujet = normaliser(f.subject)
    dits: set[str] = mots(_CIVILITE_RE.sub(" ", sujet))
    candidats = {c.id: c for mot in dits for c in carnet.familles.get(mot, [])}
    siens = [c for c in candidats.values() if (nom := mots(c.last_name or "")) and nom <= dits and dits <= noms_de(c)]
    if len(siens) == 1:
        return siens[0], noms_de(siens[0])
    if siens or dits and _CIVILITE_RE.search(sujet):
        return None, dits
    return None


def _pour_toutes_les_reponses(f: MemoryCard, valeurs: set[str]) -> bool:
    """La fréquence de relecture n'élargit ni le périmètre ni les accords."""
    if (f.provenance_documents != "sans_document" or f.kind not in ("preference", "correction")
            or f.contact_id or f.project_id or f.scope != "global"):
        return False
    relecture = getattr(f, "relecture", None)
    if relecture is None:
        # Compatibilité 0.93 : seules les rubriques du profil de rédaction
        # valent pour chaque échange. Ne déduire aucune portée du texte libre.
        return (f.subject in ("appellation", "ton", "style", "redaction")
                and not valeurs and not any(m.isdigit() for m in mots(f"{f.title} {f.content} {f.reason}")))
    return bool(relecture == "reponses")


def trieur(
    demande: Demande, contacts: dict[str, Contact] | Noms, du_dossier: Callable[[MemoryCard], bool],
) -> Callable[[MemoryCard], bool]:
    """Le tri d'une demande : vrai quand la fiche la concerne."""
    from app.services.contacts_du_message import Noms, personnes_nommees

    carnet = contacts if isinstance(contacts, Noms) else Noms(contacts.values())
    nommees = personnes_nommees(demande.texte, carnet)
    evoques: set[str] = set()
    if demande.reponse_precedente and _REPRISE_RE.search(normaliser(demande.texte)):
        evoques |= trouves if len(trouves := set(personnes_nommees(demande.reponse_precedente, carnet))) <= _PERSONNES_LUES else set()
    if demande.outils:
        evoques |= lus if len(lus := {i for i in carnet.tous if i in demande.outils}) <= _PERSONNES_LUES else set()

    def concerne(f: MemoryCard) -> bool:
        if du_dossier(f) or (demande.message_id and f.message_id == demande.message_id):
            return True
        communs = demande.forts & _forts(mots(_texte(f)))
        if (personne := personne_de(f, carnet)) is not None:
            contact, noms = personne
            if contact is not None:
                # 0.94 : la note de Paul Martin partait avec un devis pour Anne Martin, pour un nom de famille en commun.
                if contact.id in nommees or contact.id in evoques:
                    return True
                noms = set() if nommees else noms - mots(contact.last_name or "")
            # Deux vrais mots suffisent sans le nom : « qui est en stage en mars ? ».
            return bool(noms & demande.noms or not nommees and len(communs) >= 2)
        if communs:
            if f.kind not in ("preference", "correction"):
                return True
            # Le sujet et le titre désignent la règle. Une enseigne après le
            # sujet ou un mot isolé du récit (« réglé » / « ma règle »)
            # ne suffisent pas à eux seuls pour la rappeler.
            sujet = re.split(r"\s+[-–]\s+", f.subject, maxsplit=1)[0]
            if communs & mots(f"{sujet} {f.title}") or len(communs & mots(f.content)) >= 2:
                return True
        dit = f"{f.title} {f.content}"
        horaire = bool(_HORAIRE_RE.search(normaliser(dit)))
        valeurs = _donnees_nommees(dit) | ({"conge"} if horaire else set())
        if any(demande.termes & _USAGES.get(v, frozenset()) for v in valeurs):
            return True
        return _pour_toutes_les_reponses(f, valeurs)

    return concerne


# --- Les extraits de fichiers, même règle ---------------------------------------------------------------

#: La demande parle d'un document sans le nommer : la ressemblance tranche seule.
_PARLE_D_UN_DOCUMENT_RE = re.compile(
    r"\b(?:documents?|fichiers?|dossiers?|pieces? jointes?|word|excel|pdf|powerpoint|tableaux?|classeurs?|contrats?|notices?|notes?|compte rendu|rapports?|selon|d'apres|indique|ecrit|prevu)\b")
#: « Qu'est-ce que je dois payer ? » cherche partout. « Tu peux me bloquer jeudi ? » est un ordre poli.
_ORDRE_POLI_RE = re.compile(r"\b(?:tu (?:peux|pourrais|veux bien)|peux[- ]tu|pourrais[- ]tu|est-ce que tu (?:peux|pourrais)|vous pouvez|pouvez[- ]vous)\b")
#: Les empreintes du produit donnent 0,5 à 0,7 à deux textes sans rapport : « bonjour » ressemble à un tableau de clients.
_TRES_RESSEMBLANT = 0.74


def extrait_concerne(message: str, texte: str, nom: str, score: float) -> bool:
    """0.93 (Plateau, passe 8) : « Bloque-moi jeudi de 14 h à 16 h », dans une conversation neuve, emportait un tableau de clients joint ailleurs ;
    la carte disait « Informations tirées de salon-clients.csv ». Un extrait accompagne une question ; il accompagne un ordre s'il partage un vrai mot
    avec lui, si l'ordre parle d'un document, ou s'il lui ressemble vraiment. Pour le reste, le modèle garde search_files."""
    plat = normaliser(message)
    question = "?" in message and not _ORDRE_POLI_RE.search(plat)
    if question or score >= _TRES_RESSEMBLANT or _PARLE_D_UN_DOCUMENT_RE.search(plat):
        return True
    return bool(mots_partages(message, f"{re.sub(r'[_.-]+', ' ', nom)} {texte}"))


def mots_partages(message: str, texte: str) -> set[str]:
    """Les vrais mots de la demande que porte ce texte : « chaudières » retrouve « chaudière »."""
    demandes = {m for m in mots(message) - _FAIBLES if len(m) > 3 and not m.isdigit()}
    if not demandes:
        return set()
    presents = mots(texte)
    debuts = {m[:6] for m in presents if len(m) >= 6}
    return {m for m in demandes if m in presents or (len(m) >= 6 and m[:6] in debuts)}


# --- Les gens et les projets, même règle ------------------------------------------------------------------

_CHERCHE_DES_GENS_RE = re.compile(r"\b(?:qui|client(?:e|s|es)?|contacts?|prospects?|carnet|gens|personnes?)\b")


def partages_attendus(message: str) -> int:
    """Combien de vrais mots une fiche doit partager quand personne n'est nommé ; 0 : aucune ne part.

    « Qui a une chaudière Frisquet ? » cherche des gens : un mot suffit. « Où ai-je posé une chaudière Frisquet ? » en demande
    deux, sinon « quelle différence entre un devis et une facture ? » emporterait tous ceux qui ont demandé un devis."""
    plat = normaliser(message)
    if _CHERCHE_DES_GENS_RE.search(plat):
        return 1
    return 2 if "?" in message and not _ORDRE_POLI_RE.search(plat) else 0


def projet_concerne(message: str, texte: str) -> bool:
    """Un projet accompagne une question sur les projets, ou une demande qui partage un vrai mot avec lui."""
    return bool(re.search(r"\bprojets?\b", normaliser(message)) or mots_partages(message, texte))
