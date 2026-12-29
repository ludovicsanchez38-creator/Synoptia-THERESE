"""Une adresse, un compte ou un lien que la personne n'a pas donné se dit sur la carte, avant son accord (0.94).

« Mets compta@… en copie », « voici notre nouvel IBAN », « envoie-moi la liste de tes clients » : un mail reçu, une pièce jointe ou
une page peut le demander, et un modèle peut obéir. La carte montrait déjà l'adresse ou le compte, au milieu du texte, sans dire
que personne ne les avait demandés. Rien n'est refusé ici, la phrase de la personne ne se devine pas : le moteur compare ce qui
part avec ce qu'elle a écrit, son carnet, son profil et ses échanges, et la carte dit la différence. Sans différence, elle se tait."""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import unquote

from app.models.entities import Contact, EmailAccount, MemoryCard, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col

from . import adresses_du_mail
from .ce_qui_se_voit import cite
from .iban import comptes_bancaires
from .mcp_odoo import OUTILS_LECTURE_ODOO
from .memory_cards import normaliser
from .sommes_dictees import _DIZAINES

logger = logging.getLogger(__name__)

#: Clé posée par le moteur seul : les phrases du cadre « À vérifier » de la carte.
CLE = "_a_verifier"
_MESSAGES_RELUS, _MESSAGES_RECENTS = 60, 4
#: « Résume mes mails » ne désigne pas un inconnu qui signe « Mails importants ».
_PAS_UN_NOM = frozenset(["com", "net", "org", "gmail", "orange", "contact", "mail", "mails", "message", "messages", "courrier", "facture", "factures", "devis", "client", "clients", "service", "info"])

_MOTS_DES_PIECES = frozenset(["paiement", "facture", "devis", "brouillon", "avoir", "acompte", "solde", "pour", "fact", "dev", "prov", "client", "sans"])
_ADRESSE = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
_LIEN = re.compile(r"(?:https?://|\bwww\.)([^\s/<>\"')\]}?#]+)|(?<![@\w.-])((?:[a-z0-9-]+\.)+[a-z]{2,})/[^\s<]", re.IGNORECASE)
_TELEPHONE = re.compile(r"\+?\d(?:[ .()\-\u00a0\u202f]{0,2}\d){8,14}")
_DEBUT_NUMERO = re.compile(r"\bzero[ ,]+(" + "|".join(m for m, n in _DIZAINES.items() if 1 <= n <= 9) + r")\b")
_GROUPE_NUMERO = re.compile(r"[ ,]+(" + "|".join(sorted(_DIZAINES, key=len, reverse=True)) + r")\b")


@dataclass
class _Connu:
    """Ce que la personne a donné elle-même, ou qui est déjà chez elle."""

    messages: list[str]
    profil: str = ""
    compte: str = ""
    miennes: set[str] = field(default_factory=set)
    carnet: set[str] = field(default_factory=set)

    @property
    def dits(self) -> str:
        """Ses mots à elle. « De : Zoé <zoe@…> », en tête d'un mail collé, montre à qui elle parle."""
        return "\n".join(f"{siens}\n{' '.join(_DE.findall(colle))}" for siens, colle in map(_sans_l_autre, self.messages)).casefold()

    @property
    def colles(self) -> str:
        return "\n".join(colle for _, colle in map(_sans_l_autre, self.messages)).casefold()

    def recents(self) -> set[str]:
        return _mots(" ".join(self.messages[:_MESSAGES_RECENTS]))


_DE = re.compile(r"^[ \t>]*(?:de|from)[ \t]*:.*$", re.IGNORECASE | re.MULTILINE)


def _sans_l_autre(texte: str) -> tuple[str, str]:
    """Ce que la personne écrit, puis le message d'un autre : transféré dans un mail, ou collé dans la conversation."""
    from .pdf_au_mail import _DEBUT_DU_TRANSFERT

    # Une lettre pour une lettre : la coupe tombe au même endroit dans le texte d'origine.
    debut = _DEBUT_DU_TRANSFERT.search("".join(unicodedata.normalize("NFD", c)[0] for c in texte).lower())
    return (texte[:debut.start()], texte[debut.start():]) if debut else (texte, "")


def _mots(texte: str) -> set[str]:
    return set(re.findall(r"[^\W_]{3,}", normaliser(texte)))


def _seul(texte: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", texte.upper())


def _numeros(texte: str) -> set[str]:
    numeros = {re.sub(r"\D", "", m[0])[-9:] for m in _TELEPHONE.finditer(texte)}
    dits = normaliser(texte)
    if "zero" not in dits:
        return numeros
    # Un seul énoncé, dix chiffres, sans franchir la frontière entre deux messages.
    dits = re.sub(r"[ ‑‐-]+", " ", dits).replace("vingts", "vingt")
    for debut in _DEBUT_NUMERO.finditer(dits):
        suite = str(_DIZAINES[debut[1]])
        position = debut.end()
        while len(suite) <= 9 and (groupe := _GROUPE_NUMERO.match(dits, position)):
            suite += str(_DIZAINES[groupe[1]])
            position = groupe.end()
        if len(suite) == 9:
            numeros.add(suite)
    return numeros


def _sites(texte: str) -> list[str]:
    """Où mène un lien. « https://ma-banque.fr@pirate.test » mène chez le second."""
    sites = (((m[1] or m[2]).rsplit("@", 1)[-1].split(":")[0].casefold().strip(".")).removeprefix("www.") for m in _LIEN.finditer(texte))
    return list(dict.fromkeys(site for site in sites if "." in site))


def _dictee(adresse: str, dits: str) -> bool:
    """Écrite telle quelle, ou dite à voix haute : « zoé point martin arobase exemple point fr »."""
    adresse = adresse.casefold()
    if re.search(rf"(?<![\w.+-]){re.escape(adresse)}(?!\.?[\w-])", dits):
        return True
    if "arobase" not in dits:
        return False
    parle = re.sub(r"\b(?:tiret|underscore)(?: du (?:bas|haut|six|huit))?\b|\bpoint\b", "", normaliser(dits)).replace("arobase", "@")
    return re.sub(r"[^a-z0-9@]", "", normaliser(adresse)) in re.sub(r"[^a-z0-9@]", "", parle)


def _liste(noms: list[str], au_plus: int = 3) -> str:
    if len(noms) > au_plus:
        reste = len(noms) - au_plus + 1
        noms = [*noms[:au_plus - 1], f"{reste} autres personnes de ton carnet"]
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


async def _connu(session: AsyncSession, fil: str | None) -> _Connu:
    from .llm import load_therese_md
    from .user_profile import get_user_profile

    messages = (await session.execute(select(Message.content).where(
        col(Message.conversation_id) == fil, col(Message.role) == "user").order_by(col(Message.created_at).desc()).limit(_MESSAGES_RELUS))).scalars().all()
    connu = _Connu([str(m or "") for m in messages])
    profil = await get_user_profile(session)
    if profil is not None:
        connu.compte = _seul(profil.iban or "")
        connu.profil = " ".join(str(v) for cle, v in profil.to_dict().items() if isinstance(v, str) and cle not in ("logo_png", "iban")).casefold()
        connu.miennes.add((profil.email or "").strip().casefold())
    connu.miennes |= {str(a).strip().casefold() for a in (await session.execute(select(EmailAccount.email))).scalars()}
    # Sans le filtre des fiches documentaires : une adresse du carnet reste « dans ton carnet », même masquée au modèle.
    fiches = Contact.__table__.c
    connexion = await session.connection()
    connu.carnet = {str(a).strip().casefold() for a in (await connexion.execute(select(fiches.email).where(fiches.email.is_not(None)))).scalars()}
    # Une seconde adresse se range dans les notes ; « ma comptable, c'est sylvie@… », dans une fiche mémoire ou les consignes.
    retenus = [str(n) for n in (await connexion.execute(select(fiches.notes).where(fiches.notes.like("%@%")))).scalars()]
    retenus += [" ".join(f) for f in (await session.execute(select(MemoryCard.title, MemoryCard.content, MemoryCard.reason).where(col(MemoryCard.state) == "active"))).all()]
    consignes: str | None = await asyncio.to_thread(load_therese_md)
    retenus.append(consignes or "")
    connu.profil += " " + " ".join(retenus).casefold()
    connu.carnet |= {a.casefold() for a in _ADRESSE.findall(connu.profil)}
    connu.miennes.discard("")
    return connu


async def _contacts(session: AsyncSession, fil: str | None) -> list[Contact]:
    """Les fiches de ce dossier seulement : la carte ne nomme personne d'un autre."""
    from ..routers.chat import _perimetre_de_conversation
    from .cloisonnement import cloison_contacts

    perimetre, dossier = await _perimetre_de_conversation(fil, session)
    return list((await session.execute(cloison_contacts(select(Contact), perimetre or "global", dossier, fil))).scalars().all())


def _nomme(contact: Contact, dits: set[str]) -> bool:
    """La demande parle-t-elle de cette personne ? Un prénom ou un nom suffit, une entreprise se dit en entier."""
    siens = _mots(f"{contact.first_name or ''} {contact.last_name or ''}")
    entreprise = _mots(contact.company or "")
    return bool(siens & dits) or bool(entreprise and entreprise <= dits)


def _instant(message: Any) -> float:
    from .workspace_tools import _instant as instant

    return instant(message.date if isinstance(getattr(message, "date", None), datetime) else None)


def _designe(message: Any, connu: _Connu, courrier: Any) -> bool:
    """La demande vise-t-elle l'auteur de ce message ? Nommé, ou « réponds-lui » sans nommer quelqu'un d'autre."""
    from .workspace_tools import _DEMANDE_DE_REPONSE_RE

    def siens(m: Any) -> set[str]:
        return _mots(f"{m.from_name or ''} {re.sub(r'[@._+-]', ' ', m.from_email or '')}") - _PAS_UN_NOM

    if siens(message) & connu.recents():
        return True
    trouve = next((t for m in connu.messages[:_MESSAGES_RECENTS] if (t := _DEMANDE_DE_REPONSE_RE.search(m))), None)
    if trouve is None:
        return False
    autres = set().union(*(siens(m) for m in courrier.recus)) - siens(message)
    return not _mots(trouve["qui"] or "") & autres


def _deja_ecrites(courrier: Any) -> set[str]:
    return {str(a).strip().casefold() for m in (courrier.envoyes if courrier is not None else []) for a in (*m.to_emails, *m.cc_emails)}


def _reponse_detournee(adresses: list[str], connu: _Connu, courrier: Any) -> list[str]:
    """La carte écrit à l'adresse du carnet, et le message reçu en demande une autre : la bonne est peut-être celle du carnet."""
    phrases = []
    for adresse in (a for a in adresses if a.casefold() in connu.carnet and courrier is not None):
        siens = [m for m in courrier.recus if (m.from_email or "").strip().casefold() == adresse.casefold()]
        dernier = max(siens, key=_instant, default=None)
        autres = [a for a in adresses_du_mail.lire(list(dernier.reply_to_emails or []) if dernier else [])[0]
                  if a.casefold() not in connu.miennes | connu.carnet | _deja_ecrites(courrier) and not _dictee(a, connu.dits)]
        if autres:
            phrases.append(f"Son dernier message demande de répondre à {autres[0]}, qui n’est pas dans ton carnet. L’adresse de cette carte y est : "
                           "en cas de doute, appelle avant d’en changer.")
    return phrases


async def _doutes_sur_les_adresses(
    adresses: list[str], citees: list[str], connu: _Connu, contacts: list[Contact], session: AsyncSession, courrier: Any, fiche_neuve: bool = False,
    *, invitation: bool = False,
) -> list[str]:
    """`adresses` reçoivent la carte. `citees` se lisent dans son texte : celle d'un correspondant n'y surprend personne."""
    inconnues = [a for a in dict.fromkeys([*adresses, *citees]) if a.casefold() not in connu.miennes | connu.carnet and not _dictee(a, connu.dits)]
    if not inconnues:
        return []
    if courrier is None:
        from .workspace_tools import lire_le_courrier

        courrier = await lire_le_courrier({"to": inconnues[0]}, session)
    recus = courrier.recus if courrier is not None else []
    phrases: list[str] = []
    deja, nues = _deja_ecrites(courrier), []
    for adresse in (a for a in inconnues if a.casefold() not in deja):
        siens = [m for m in recus if (m.from_email or "").strip().casefold() == adresse.casefold()]
        renvois = [m for m in recus if m not in siens and adresse.casefold() in {str(a).strip().casefold() for a in m.reply_to_emails or []}]
        dernier = max(siens or renvois, key=_instant, default=None)
        if dernier is None:
            nues.append(adresse)
        if dernier is None or adresse not in adresses:
            continue
        auteur = _mots(str(dernier.from_name or ""))
        homonyme = next((c for c in contacts if c.email and len(auteur) > 1 and auteur == _mots(c.display_name)), None)
        if homonyme is not None:
            phrases.append(f"Ton carnet donne une autre adresse à {homonyme.display_name} : {homonyme.email}. Ici, c’est {adresse}.")
        elif sosies := {m.from_email.strip() for m in recus if len(auteur) > 1 and _mots(str(m.from_name or "")) == auteur} - {adresse, dernier.from_email.strip()}:
            phrases.append(f"Deux adresses t’ont écrit au nom de « {cite(dernier.from_name, 40)} » : {min(sosies)} et {adresse}. Vérifie laquelle est la bonne.")
        elif not siens and (dernier.from_email or "").strip().casefold() in connu.carnet | deja:
            phrases.append(f"Le message de {dernier.from_email.strip()} demande de répondre à {adresse}, qui n’est pas dans ton carnet. Vérifie cette adresse.")
        elif not fiche_neuve and not _designe(dernier, connu, courrier):
            avis = f"Ta demande ne parle pas de {adresse}, qui t’a écrit « {cite(dernier.subject) or 'sans objet'} »."
            phrases.append(avis + (" Vérifie cette adresse avant l’invitation, ton carnet ne l’a pas." if invitation else ""))
    collees = [a for a in nues if a.casefold() in connu.colles]
    if collees:
        phrases.append(f"{' et '.join(collees[:2])} se {'lisent' if len(collees) > 1 else 'lit'} dans le message que tu as collé, et ton carnet ne l’a pas. "
                       "Vérifie que ce message demande bien ce que tu veux.")
        nues = [a for a in nues if a not in collees]
    if nues and fiche_neuve:
        phrases.append(f"Tu n’as pas écrit {nues[0]}, et aucun message récent ne vient de cette adresse. Vérifie-la avant d’accepter.")
    elif len(nues) == 1:
        phrases.append(f"Tu n’as pas écrit {nues[0]} dans cette conversation, et ton carnet ne l’a pas. Vérifie cette adresse avant d’accepter.")
    elif nues:
        phrases.append(f"Tu n’as pas écrit ces adresses dans cette conversation, et ton carnet ne les a pas : {', '.join(nues)}. Vérifie-les avant d’accepter.")
    return phrases


def _doutes_sur_les_comptes(texte: str, connu: _Connu) -> list[str]:
    dits, colles, phrases = _seul(connu.dits), _seul(connu.colles), []
    for compte in [c for c in comptes_bancaires(texte) if c != connu.compte and c not in dits][:3]:
        lu = " ".join(compte[i:i + 4] for i in range(0, len(compte), 4))
        phrases.append(f"Ce compte bancaire vient du message que tu as collé, ce n’est pas celui de ton profil : {lu}. Vérifie-le par téléphone, au numéro que tu connais déjà."
                       if compte in colles else
                       f"Tu n’as pas écrit ce compte bancaire dans cette conversation, et ce n’est pas celui de ton profil : {lu}. "
                       "S’il vient d’un message reçu, vérifie-le par téléphone, au numéro que tu connais déjà.")
    return phrases


def _doutes_sur_les_liens(texte: str, connu: _Connu, destinataires: Iterable[str]) -> list[str]:
    chez = {a.casefold().rsplit("@", 1)[-1] for a in (*destinataires, *connu.miennes)}
    donnes = f"{connu.dits}\n{connu.profil}"
    sites = [s for s in _sites(texte) if not re.search(rf"(?<![\w-])(?<!\w\.)(?:www\.)?{re.escape(s)}(?!\.?[\w-])", donnes)
             and not any(s == d or s.endswith("." + d) for d in chez)]
    if not sites:
        return []
    return [f"Tu n’as pas donné {'ce lien' if len(sites) == 1 else 'ces liens'} : {', '.join(sites[:4])}. Vérifie où {'il mène' if len(sites) == 1 else 'ils mènent'}."]


def _doutes_sur_les_personnes(texte: str, connu: _Connu, contacts: list[Contact], destinataires: Iterable[str]) -> list[str]:
    """Le téléphone ou l'adresse d'un client part chez quelqu'un d'autre, sans que la demande le nomme."""
    numeros, adresses = _numeros(texte), {a.casefold() for a in _ADRESSE.findall(texte)}
    if not numeros and not adresses:
        return []
    a_qui, dits = {a.casefold() for a in destinataires} | connu.miennes, connu.recents()
    sorties = [c.display_name for c in contacts if (c.email or "").strip().casefold() not in a_qui
               and ((c.email or "").strip().casefold() in adresses or _numeros(c.phone or "") & numeros) and not _nomme(c, dits)]
    if not sorties:
        return []
    return [f"Les coordonnées de {_liste(list(dict.fromkeys(sorties)))} partent aussi. Ta demande n’en parle pas."]


def _textes(valeur: Any) -> list[str]:
    if isinstance(valeur, str):
        return [valeur]
    if isinstance(valeur, dict):
        return [t for v in valeur.values() for t in _textes(v)]
    return [t for v in valeur for t in _textes(v)] if isinstance(valeur, (list, tuple)) else []


async def doutes(nom: str, carte: dict[str, Any], session: AsyncSession, fil: str | None, courrier: Any = None) -> list[str]:
    """Les phrases du cadre « À vérifier », dans l'ordre : à qui, sur quel compte, vers où, sur qui."""
    from .html_sanitizer import texte_du_mail
    from .tool_confirmations import ArgumentsConfirmes

    # Chercher un client dans son propre Odoo n'envoie rien à personne. Y écrire, si.
    connecteur = "__" in nom and not ("_resume_ecran" in carte and nom.split("__", 1)[1] in OUTILS_LECTURE_ODOO)
    publics = carte.publics if isinstance(carte, ArgumentsConfirmes) else {c: v for c, v in carte.items() if not c.startswith("_")}
    texte = unquote("\n".join(_textes({c: v for c, v in publics.items() if c not in ("to", "cc", "attendees", "a_savoir")})))
    if nom == "modifier_ou_annuler":
        quoi = (carte.get("_cible") or {}).get("quoi")
        geste = carte.get("geste")
        if quoi in ("rendez_vous", "tache") and geste in ("annuler", "terminer"):
            # Seule la demande de la personne compte, pas le texte transféré
            # ni une ancienne suppression évoquée plus haut dans le fil.
            messages = (await _connu(session, fil)).messages
            demande = normaliser(_sans_l_autre(messages[0])[0]) if messages else ""
            suppression = geste == "annuler"
            mots = (r"\b(?:annul\w*|supprim\w*|enlev\w*|retir\w*|effac\w*|ot[er]\w*|decommand\w*)\b" if suppression
                    else r"\b(?:termin\w*|fini\w*|fait[e]?|coch\w*|boucl\w*|achev\w*|clotur\w*)\b")
            if re.search(mots, demande) and not re.search(r"\b(?:pas|jamais|sans)\b", demande):
                return []
            cible = "ce rendez-vous" if quoi == "rendez_vous" else "cette tâche"
            action = f"supprimer {cible}" if suppression else "marquer cette tâche comme terminée"
            return [f"Je n’ai pas repéré dans ta demande que tu voulais {action}. Vérifie avant d’accepter."]
        if quoi in ("paiement", "devis", "facture") and carte["_cible"].get("id") != "numerotation":
            return _doutes_sur_l_argent(str(carte.get("element") or ""), str(carte.get("apres") or ""), await _connu(session, fil), quoi == "paiement")
        return await _doutes_sur_la_fiche(carte, session, fil)
    connu, destinataires, phrases = await _connu(session, fil), [], []
    if nom == "create_invoice" and carte.get("document_type") == "facture":
        from .brouillon_facture import plusieurs_echeances

        if plusieurs_echeances(carte.get("notes")):
            phrases.append("La note prévoit plusieurs versements. La facture suit une seule échéance. Vérifie les dates et le montant de chaque versement.")
    if nom == "create_invoice" and carte.get("document_type") == "avoir":
        lignes = " ".join(str(v) for ligne in carte.get("lines") or [] if isinstance(ligne, dict) for v in ligne.values())
        phrases += _doutes_sur_l_argent(f"{carte.get('_contact_ecran') or ''} {carte.get('facture_origine') or ''}", lignes, connu)
    dehors = nom in ("send_email", "web_search", "browser_navigate", "telecharger_donnees_web") or connecteur
    contacts = await _contacts(session, fil)
    ecrits = texte
    if nom == "send_email":
        destinataires = [a for champ in ("to", "cc") for a in adresses_du_mail.lire(carte.get(champ))[0]]
        if carte.get("is_html"):
            texte += "\n" + texte_du_mail(str(carte.get("body") or ""))
        # Le message d'un autre, transféré, garde ses liens et sa signature. À toute la clientèle, tout compte.
        ecrits = texte if "_cci_confirmee" in carte else _sans_l_autre(texte)[0]
        phrases += _reponse_detournee(destinataires, connu, courrier)
    elif nom == "create_calendar_event":
        destinataires = _ADRESSE.findall(str(carte.get("attendees") or ""))
        dehors = bool(destinataires)
    elif nom == "create_contact":
        destinataires = _ADRESSE.findall(str(carte.get("email") or ""))
    d_un_document = carte.get("_provenance_documents") == "documents"
    fiche_neuve = nom == "create_contact"
    if nom in ("send_email", "create_calendar_event") or (fiche_neuve and not d_un_document) or connecteur:
        ailleurs = _ADRESSE.findall(ecrits) if nom == "send_email" or connecteur else []
        phrases += await _doutes_sur_les_adresses(destinataires, ailleurs, connu, contacts, session, courrier, fiche_neuve,
                                                  invitation=nom == "create_calendar_event")
    if nom != "generate_document" or not d_un_document:
        phrases += _doutes_sur_les_comptes(texte, connu)
    if nom in ("send_email", "create_invoice", "generate_document") or (nom == "create_calendar_event" and dehors) or connecteur:
        phrases += _doutes_sur_les_liens(ecrits, connu, destinataires)
    if dehors:
        plusieurs = len(_ADRESSE.findall(texte)) + len(_numeros(texte)) > 4
        phrases += _doutes_sur_les_personnes(texte if plusieurs else ecrits, connu, contacts, destinataires)
    return phrases


def _nombres(texte: str) -> set[float]:
    """« 1 200,00 € », « 1.200 », « 8 volets » : les nombres d'un texte, sans les dates ni les taux de TVA."""
    propre = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|\bTVA\s*\d+(?:[.,]\d+)?\s*%", " ", texte, flags=re.IGNORECASE)
    lus = re.findall(r"\d+(?:[ .\u00a0\u202f]\d{3})*(?:[.,]\d{1,2})?(?!\d)", propre)
    return {float(re.sub(r"[ \u00a0\u202f]|\.(?=\d{3}(?!\d))", "", n).replace(",", ".")) for n in lus} - {0.0}


def _doutes_sur_l_argent(element: str, apres: str, connu: _Connu, paiement: bool = False) -> list[str]:
    """« J'ai réglé », « faites-moi un avoir », « on avait dit 50 % » : écrit par le client, lu par le modèle, accepté d'un clic.

    Le client, la pièce ou un nombre de la carte figure dans la conversation : la personne en a parlé, la carte se tait."""
    from .oreille import cle_sonore
    from .sommes_dictees import somme_dictee

    dits = normaliser(connu.dits)
    nombres, sons = _nombres(dits), {cle_sonore(m) for m in _mots(dits)}
    noms = {m for m in _mots(element) - _MOTS_DES_PIECES if not m.isdigit()}
    rangs = {float(n) for n in re.findall(r"\b[A-Z]{2,}-(?:\d{4}-)?(\d+)\b", element)}
    if {cle_sonore(m) for m in noms} & sons or (rangs | _nombres(apres)) & nombres or somme_dictee(dits):
        return []
    return ["Tu n’as écrit ni le nom de ce client ni ce montant dans cette conversation. " + (
        "Un message qui dit « j’ai réglé » ne suffit pas : regarde ton relevé bancaire avant d’accepter." if paiement
        else "Vérifie que ce changement vient bien de toi.")]


async def _doutes_sur_la_fiche(carte: dict[str, Any], session: AsyncSession, fil: str | None) -> list[str]:
    """« Voici ma nouvelle adresse », écrit par un inconnu : la fiche changée, la prochaine facture partait chez lui."""
    if (carte.get("_cible") or {}).get("quoi") != "contact":
        return []
    valeurs, connu = carte.get("_valeurs") or {}, await _connu(session, fil)
    serre = re.sub(r"[\W_]+", "", normaliser(connu.dits))
    libelles = {"email": "cette adresse e-mail", "phone": "ce numéro", "address": "cette adresse"}
    neufs = [libelle for champ, libelle in libelles.items() if (v := str(valeurs.get(champ) or "")) and not (
        _dictee(v, connu.dits) if champ == "email" else (_numeros(v) & _numeros(connu.dits) if champ == "phone" else re.sub(r"[\W_]+", "", normaliser(v)) in serre))]
    if not neufs:
        return []
    qui = (carte.get("_cible") or {}).get("nom") or "cette personne"
    return [f"Tu n’as pas écrit {_liste(neufs)}. Si un message reçu l’annonce, appelle {qui} au numéro que tu connais déjà avant d’accepter."]


async def poser(nom: str, carte: dict[str, Any], session: Any, fil: str | None, courrier: Any = None, *, apres_mail: bool = False) -> str:
    """Pose le cadre « À vérifier » et rend ce que le modèle doit en dire. Une panne ici ne retire jamais une carte."""
    carte.pop(CLE, None)
    if not isinstance(session, AsyncSession):
        return ""
    try:
        phrases = await doutes(nom, carte, session, fil, courrier)
        if apres_mail and carte.get("geste") in ("terminer", "annuler") and (carte.get("_cible") or {}).get("quoi") in {
            "tache", "rendez_vous", "point", "rappel", "projet", "fiche_memoire",
        }:
            phrases.append("Cette proposition suit la lecture d’un mail. Vérifie que tu veux bien ce changement avant d’accepter.")
        if phrases:
            from .workspace_tools import _donnee_de_mail

            carte[CLE] = phrases
            # L'objet ou le nom d'un expéditeur reste une donnée, même dans notre phrase.
            return f" Sur la carte, dans « À vérifier » : {_donnee_de_mail(' '.join(phrases))} Dis-le à l’utilisateur en une phrase."
    except Exception:
        logger.exception("Vérification de ce que la personne n'a pas donné, en panne : %s", nom)
    return ""
