"""Une annonce à toute la clientèle. Le carnet du fil, jamais une liste recopiée par le modèle."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

from ..models.entities import Contact, Conversation, EmailAccount, Invoice
from ..models.schemas import adresse_unique_valide
from . import carnet, origines_documentaires
from .changements import Refus
from .cloisonnement import cloison_contacts
from .memory_cards import normaliser

GROUPE = "tous_mes_clients"
PRIVE = "_cci_confirmee"
ECRAN = "_cci_ecran"
_REPRENDRE = (
    "Pour une annonce à tous les clients, appelle une seule fois send_email avec to=tous_mes_clients et portee_clients=tous, "
    "sans copier les adresses. Prépare un texte commun et laisse la carte compter les destinataires en copie cachée."
)
_CLIENTS = r"(?:(?:mes?|nos|les) clien(?:ts?)?|(?:ma|notre|la) clientele)"
_CIBLE = re.compile(rf"\b(?:tou(?:s|te|t)? )?{_CLIENTS}\b")
_ECRIRE = re.compile(
    r"\b(?:ecri\w*|preven\w*|previen\w*|inform\w*|annonc\w*|envoi\w*|envoy\w*|dis?|dire|dites|averti\w*|"
    r"mail|courriel|message|mot)\b"
)
_SELECTION = re.compile(r"\b(?:sauf|hormis|excepte|uniquement|seulement|exclu\w*|a part|a l.exception)\b")
_RELIRE = re.compile(
    r"\b(?:montre\w*|retrouv\w*|recherch\w*|cherche\w*|lis|lire|relis|relire|affich\w*|as[- ]tu|avez[- ]vous)\b"
    r"|\b(?:ai|as|a|avez|avons|ont|avais|avait) (?:deja )?(?:envoye|ecrit|adresse|prevenu)\b"
)
_NEGATION = re.compile(r"\b(?:pas|jamais|ne|aucun|sans)\b")


def demande_collective(demande: str) -> bool:
    """Indice de priorité pour les petites fenêtres locales, jamais une autorisation d’envoi."""
    from .oreille import note_de_lecture

    texte = " ".join(normaliser(demande).split())
    cible = _CIBLE.search(texte)
    if _SELECTION.search(texte):
        return False
    if not cible:
        # Une dictée ou un singulier peut encore demander les trois outils.
        return bool(_ECRIRE.search(texte) and ("client" in texte or note_de_lecture([demande])))
    avant = re.split(r"[.!?;:]", texte[:cible.start()])[-1].strip()
    if _RELIRE.search(avant):
        return False
    suite = texte[cible.end():].lstrip()
    # « Mes clients doivent le savoir. Écris-leur à tous. » La cible peut précéder le verbe.
    if re.match(r"(?:le )?sachent\b", suite) and "tous " in cible[0]:
        return not _NEGATION.search(avant)
    if re.match(r"(?:ne |\w+ent\b|[.,:;!?])", suite):
        for phrase in re.split(r"[.!?;:]", suite):
            if (re.search(r"\bleur\b.*\ba tous\b", phrase) and _ECRIRE.search(phrase)
                    and not _NEGATION.search(phrase)):
                return True
    # « Les messages de tous mes clients » est une lecture. « Clients de Volx »,
    # « clients fidèles » et « clients qui ont réservé » désignent une sélection.
    if _NEGATION.search(avant):
        return False
    if _ECRIRE.search(suite):
        return True
    if not _ECRIRE.search(avant):
        return False
    # Le verbe ou le nom du message peut être éloigné de sa cible.
    if not re.search(r"\b(?:a|preven\w*|previen\w*|inform\w*|averti\w*)$", avant):
        return bool(re.search(r"\b(?:mail|courriel|message|mot)\b", avant))
    return bool(re.match(r"^(?:$|[.,:;!?]|(?:qu[e'’]|ke|kon|pour|par|en copie|a propos|au sujet|un|une|de la fermeture)\b)", suite))


@dataclass(frozen=True)
class CopieCachee:
    fil: str
    perimetre: tuple[str, str | None]
    adresses: tuple[str, ...]
    sans_adresse: tuple[str, ...]

    def ecran(self) -> dict[str, Any]:
        return {"nombre": len(self.adresses), "adresses": list(self.adresses), "sans_adresse": list(self.sans_adresse)}

    def destinataires(self) -> str:
        n = len(self.adresses)
        return f"{n} destinataire{'s' if n > 1 else ''} en copie cachée"


async def _liste(session: AsyncSession, fil: str) -> CopieCachee:
    from ..routers.chat import _PERIMETRE_INDETERMINE, _perimetre_de_conversation

    scope, dossier = await _perimetre_de_conversation(fil, session)
    if not scope or dossier == _PERIMETRE_INDETERMINE:
        raise Refus("Le dossier de cette conversation est introuvable. Aucun mail préparé.")
    # Même règle que carnet.est_client et la lecture du carnet. Aucune limite de présentation.
    factures = select(Invoice.contact_id).where(
        col(Invoice.document_type) == "facture", col(Invoice.status) != "draft", col(Invoice.issue_date).is_not(None),
    )
    requete = cloison_contacts(
        select(Contact).where(or_(col(Contact.stage) == "active", col(Contact.id).in_(factures))), scope, dossier, fil,
    )
    clients = (await session.execute(requete.execution_options(populate_existing=True))).scalars().all()
    if origines_documentaires.fiches_masquees():
        # Seul le nombre dans ce périmètre est comparé au total local. La session
        # garde son filtre documentaire. Aucune fiche masquée n'est chargée.
        total = select(func.count()).select_from(requete.with_only_columns(col(Contact.id)).subquery())
        connexion = await session.connection()
        if len(clients) != await connexion.scalar(total):
            raise Refus("Je ne peux pas vérifier toute la liste sans l’accord « documents » pour ce fournisseur. Aucun mail préparé.")
    # Une adresse commune ne reçoit qu'un mail. Deux adresses différentes restent deux destinations.
    adresses: dict[str, str] = {}
    joignables: set[str] = set()
    for c in clients:
        adresse = (c.email or "").strip()
        if adresse_unique_valide(adresse):
            cle = adresse.casefold()
            adresses[cle] = min(adresse, adresses.get(cle, adresse), key=lambda a: (a != cle, a))
            joignables.add(c.id)
    # Une fiche sans adresse peut être le double d'une autre, joignable.
    absents = {c.id: carnet.nom(c) for c in clients if c.id not in joignables}
    for lot in carnet.doublons(clients):
        if any(c.id in joignables for c in lot):
            for c in lot:
                absents.pop(c.id, None)
    return CopieCachee(fil, (scope, dossier), tuple(adresses[k] for k in sorted(adresses)), tuple(sorted(absents.values())))


def _adresses_visibles(mail: dict[str, Any], autres: list[dict[str, Any]]) -> set[str]:
    """Envoi commun recopié dans À, Cc ou plusieurs appels identiques du même tour."""
    adresses: set[str] = set()
    for envoi in [mail, *autres]:
        if envoi.get("subject") != mail.get("subject") or envoi.get("body") != mail.get("body"):
            continue
        for champ in ("to", "cc"):
            valeur = envoi.get(champ)
            for ligne in valeur if isinstance(valeur, list) else [valeur]:
                if isinstance(ligne, str):
                    adresses.update(a.strip().casefold() for a in re.split("[,;]", ligne) if "@" in a)
    return adresses


async def preparer(
    mail: dict[str, Any], session: AsyncSession, fil: str | None, demande: str = "", *, carnet_offert: bool,
    autres: list[dict[str, Any]] | None = None,
) -> CopieCachee | None:
    if PRIVE in mail or ECRAN in mail:
        raise Refus("Les destinataires en copie cachée sont choisis dans le carnet par l’application.")
    # Le modèle désigne le public. Le carnet et la carte établissent la liste.
    # Le paramètre de l’ancien appel reste accepté, sans relire la phrase.
    portee = mail.pop("portee_clients", "")
    if portee not in ("", "tous", "selection"):
        raise Refus("Aucun mail préparé. Vérifie à qui la personne souhaite écrire.")
    if mail.get("to") != GROUPE:
        if portee == "tous":
            raise Refus(_REPRENDRE)
        if fil and carnet_offert and len(visibles := _adresses_visibles(mail, autres or [])) > 1:
            groupe = await _liste(session, fil)
            if len(groupe.adresses) > 1 and all(a.casefold() in visibles for a in groupe.adresses):
                raise Refus(_REPRENDRE)
        return None
    if portee == "selection":
        raise Refus("Une sélection ne peut pas viser tout le carnet. Indique uniquement les destinataires choisis.")
    if portee != "tous":
        raise Refus("Précise la portée dans l’outil sans redemander d’accord. " + _REPRENDRE)
    if not fil or not carnet_offert:
        raise Refus("Aucun mail préparé. Le carnet n’est pas disponible dans cette conversation.")
    if mail.get("cc") or any(k in mail for k in (
            "bcc", "cci", "reply_to", "attachments", "attachment", "piece_jointe", "piece_facturation", "prevenir_sans_reponse_le")):
        raise Refus("Prépare un message commun, sans copie supplémentaire, pièce individuelle ni suivi de réponse.")
    if not mail.get("_compte_ecran") or not (mail.get("_confirmation_destination") or {}).get("account"):
        raise Refus("Choisis un compte d’envoi dans Mail avant de préparer cette annonce.")
    objet, texte = mail.get("subject"), mail.get("body")
    if (not isinstance(objet, str) or not objet.strip() or re.search(r"[\r\n]", objet)
            or not isinstance(texte, str) or not texte.strip()):
        raise Refus("Précise l’objet et le texte du message commun.")
    try:
        liste = await _liste(session, fil)
    except Refus:
        raise
    except Exception as erreur:
        raise Refus("Le carnet n’a pas pu être vérifié. Aucun mail préparé.") from erreur
    if not liste.adresses:
        raise Refus("Aucun mail préparé. Aucune adresse valide parmi les clients de ce carnet. Complète leurs fiches dans Clients.")
    visible = f"{objet} {texte}".casefold()
    if mail.get("is_html"):
        visible += " " + unescape(texte).casefold() + " " + unescape(re.sub(r"<[^>]*>", "", texte)).casefold()
    if any(a.casefold() in visible for a in liste.adresses):
        raise Refus("Retire les adresses des clients du texte et de l’objet du mail. " + _REPRENDRE)
    mail.pop("to")
    mail[PRIVE] = liste
    return liste


async def toujours_valide(session: AsyncSession, mail: dict[str, Any], fil: str | None) -> bool:
    liste = mail.get(PRIVE)
    if not isinstance(liste, CopieCachee) or not fil or liste.fil != fil:
        return False
    try:
        # Le fournisseur peut encore détenir les versions en mémoire au début de la connexion.
        compte = await session.get(EmailAccount, mail["_compte_ecran"], populate_existing=True)
        destination = mail["_confirmation_destination"]
        if not compte or (compte.id, compte.email, compte.provider) != (
            destination["account_id"], destination["account"], destination["provider"],
        ):
            return False
        conversation = await session.get(Conversation, fil, populate_existing=True)
        return bool(conversation and liste == await _liste(session, fil))
    except Exception:
        return False
