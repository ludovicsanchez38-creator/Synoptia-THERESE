"""Les personnes que la demande nomme, lues au carnet (0.94, relecture du 28/12).

L'index rapproche des textes, pas des noms. Avec trois cents clients, chaque message emportait huit fiches,
téléphone et notes compris, même « C'est quoi un DTU ? » ; et « Mme Roy, son adresse mail ? » partait sans
Mme Roy, avec huit autres. Les noms se lisent donc dans le carnet, les coordonnées dans la base, et l'index ne
garde que ce qu'il sait faire : « qui a une chaudière Frisquet ? ».

Le doute se dit : quatre Martin pour « M. Martin » partent tous les quatre, avec une phrase qui demande lequel.
« Julie Martin » n'est aucun d'eux, et « du blanc cassé » n'est pas M. Blanc.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from app.models.entities import Contact
from app.services.civilite_contact import est_civilite
from app.services.cloisonnement import cloison_contacts
from app.services.memory_cards import ADRESSES_RE, coordonnees_de, normaliser
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

#: Fiches jointes au plus à un message.
AU_PLUS = 8
#: « Boulangerie du Cours et Fils » : au-delà, ce n'est plus un nom qu'on dit d'un trait.
_MOTS_D_UN_NOM = 6
_FORMES = frozenset(["sarl", "sas", "sasu", "eurl", "sa", "sci", "snc", "scop", "scea", "gaec", "ei", "ets", "etablissements", "societe"])
#: « Du blanc », « en pierre », « le marchand » : après ces mots, sans majuscule, ce n'est pas quelqu'un.
_DETERMINANTS = frozenset(["le", "la", "les", "l", "un", "une", "du", "des", "au", "aux", "en", "ce", "cet", "cette", "ces", "mon", "ma", "mes", "ton", "ta", "tes", "son", "sa", "ses", "notre", "nos", "votre", "vos", "leur", "leurs"])
_MOT = re.compile(r"[^\W_]+")


@dataclass(frozen=True)
class _Mot:
    lu: str
    majuscule: bool
    #: Le premier mot d'une phrase : sa majuscule ne dit rien.
    debut: bool
    #: Rien d'autre qu'une espace, un tiret ou une apostrophe depuis le mot d'avant.
    colle: bool
    civilite: bool


@lru_cache(maxsize=20_000)
def _lire(mot: str) -> str:
    lu: str = normaliser(mot)
    return {"st": "saint", "ste": "sainte"}.get(lu, lu)


_civilite = lru_cache(maxsize=20_000)(est_civilite)


def _mots(texte: str) -> list[_Mot]:
    mots: list[_Mot] = []
    fin = 0
    for trouve in _MOT.finditer(texte):
        entre, brut = texte[fin:trouve.start()], trouve.group()
        apres_civilite = bool(mots) and mots[-1].civilite and bool(re.fullmatch(r"\.?\s*", entre))
        # « me » et « m » en minuscules sont d'abord des pronoms : « tu peux me la mettre », « il m’a dit ».
        civilite = est_civilite(brut) and (len(brut) > 2 or brut[0].isupper() and texte[trouve.end():trouve.end() + 1] not in ("'", "’"))
        mots.append(_Mot(_lire(brut), brut[0].isupper(), not mots or bool(re.search(r"[.!?:;\n(«\"]", entre)) and not apres_civilite,
                         apres_civilite or bool(re.fullmatch(r"[\s'’‐-]*", entre)), civilite))
        fin = trouve.end()
    return mots


def _morceaux(texte: str | None) -> list[str]:
    return [_lire(m) for m in _MOT.findall(texte or "") if not _civilite(m)]


def _cles(contact: Any) -> dict[str, str]:
    """Les façons de dire cette personne, sans espace ni tiret : « Le Goff » se dicte « legoff »."""
    nom, prenom = _morceaux(contact.last_name), _morceaux(contact.first_name)
    societe = _morceaux(contact.company)
    societe = [m for m in societe if m not in _FORMES] or societe
    cles: dict[str, str] = {}
    if nom and prenom:
        cles["".join(prenom + nom)] = cles["".join(nom + prenom)] = "entier"
    if nom:
        cles["".join(nom)] = "nom"
        if len(nom) == 2 and not prenom:
            cles[nom[1] + nom[0]] = "nom"  # « DUPONT Paul » importé dans une seule colonne.
        if len(nom) > 1 and len(nom[0]) >= 4:
            cles.setdefault(nom[0], "debut")  # « Mme Dupont » pour Dupont-Moreau, à défaut d'un vrai Dupont.
    if societe:
        cles.setdefault("".join(societe), "societe")
    if prenom:
        cles.setdefault("".join(prenom), "prenom")
    return cles


class Noms:
    """Le carnet, rangé une seule fois par façon de dire chacun : cent notes et deux mille fiches se rapprochent sans se croiser."""

    def __init__(self, contacts: Iterable[Any]) -> None:
        self.tous = {c.id: c for c in contacts}
        self.index: dict[str, list[tuple[str, str]]] = {}
        #: Un mot du nom de famille, et ceux qui le portent.
        self.familles: dict[str, list[Any]] = {}
        for identifiant, contact in self.tous.items():
            for cle, genre in _cles(contact).items():
                self.index.setdefault(cle, []).append((identifiant, genre))
            for mot in {_lire(m) for m in _MOT.findall(contact.last_name or "")}:
                self.familles.setdefault(mot, []).append(contact)
        self.prenoms = {"".join(_morceaux(c.first_name)) for c in self.tous.values()}
        self._coordonnees: dict[str, list[str]] | None = None

    def a_ce_numero(self, coordonnee: str) -> list[str]:
        if self._coordonnees is None:
            self._coordonnees = {}
            for identifiant, contact in self.tous.items():
                for sienne in coordonnees_de(f"{contact.phone or ''} ; {contact.email or ''}"):
                    self._coordonnees.setdefault(sienne, []).append(identifiant)
        return self._coordonnees.get(coordonnee, [])


def personnes_nommees(texte: str, contacts: Iterable[Any] | Noms, *, sans_doute: bool = False) -> dict[str, frozenset[int]]:
    """Les contacts nommés, et les mots de la demande qui les nomment. « Paul Martin » écarte Anne Martin ; « M. Martin » les garde.

    `sans_doute`, avant d'effacer : « Blanc cassé pour les plinthes » commence par une majuscule, ce n'est pas M. Blanc."""
    from app.services.fiches_concernees import MOTS_DE_TOUS_LES_JOURS

    # Les mots d'une adresse mail ne nomment personne : « paul.martin@… » est une seule personne, pas tous les Martin.
    mots, dites = _mots(ADRESSES_RE.sub(" ; ", texte)), coordonnees_de(texte)
    if not mots and not dites:
        return {}
    carnet = contacts if isinstance(contacts, Noms) else Noms(contacts)
    tous, index, prenoms = carnet.tous, carnet.index, carnet.prenoms
    sans_majuscule = not any(m.majuscule and not m.debut and not m.civilite for m in mots)

    def nomme(debut: int, fin: int, cle: str, genre: str) -> bool:
        fenetre, avant = mots[debut:fin], mots[debut - 1] if debut and mots[debut].colle else None
        if genre == "entier":
            return len(fenetre) > 1  # « Petitjean » n'est pas Jean Petit.
        if avant is not None and avant.civilite:
            return genre != "prenom" or fenetre[0].majuscule
        if len(cle) < 3:
            return False
        if any(m.majuscule and not m.debut for m in fenetre):
            return True
        if sans_doute:
            return False
        if cle in MOTS_DE_TOUS_LES_JOURS:
            return False
        if fenetre[0].majuscule:
            return True  # « Martin a appelé », « Zoé, sa cuisine est prête ».
        if genre == "societe":
            return len(fenetre) > 1  # « appelle les fleurs du cours ».
        return genre == "nom" and sans_majuscule and (avant is None or avant.lu not in _DETERMINANTS)

    def siens(identifiant: str) -> set[str]:
        contact = tous[identifiant]
        return {*_morceaux(contact.first_name), *_morceaux(contact.last_name), *_morceaux(contact.company)}

    def quelqu_un_d_autre(debut: int, fin: int, identifiant: str, genre: str) -> bool:
        """« Julie Martin », « Paul Ferrier » : un nom collé à celui-ci, qui n'est pas le sien."""
        if genre in ("societe", "entier"):
            return False
        a_lui = siens(identifiant)
        if fin < len(mots) and (suivant := mots[fin]).colle and suivant.majuscule and not suivant.civilite and suivant.lu not in a_lui:
            return True
        if not debut or not mots[debut].colle or (avant := mots[debut - 1]).civilite or avant.lu in a_lui:
            return False
        return avant.majuscule and not avant.debut or (avant.debut or sans_majuscule) and avant.lu in prenoms

    places: dict[str, set[int]] = {}
    # « C'est qui, le 06 12 34 56 78 ? », « réponds à zoe@… » : une coordonnée désigne sa fiche mieux qu'un nom.
    for rang, coordonnee in enumerate(dites, start=1):
        for identifiant in carnet.a_ce_numero(coordonnee):
            places.setdefault(identifiant, set()).add(-rang)
    for debut in range(len(mots)):
        cle = ""
        for fin in range(debut + 1, min(len(mots), debut + _MOTS_D_UN_NOM) + 1):
            if fin > debut + 1 and not mots[fin - 1].colle:
                break
            cle += mots[fin - 1].lu
            trouves = index.get(cle, [])
            apres_civilite = debut > 0 and mots[debut].colle and mots[debut - 1].civilite
            # « Mme Lucas » : ceux dont c'est le nom, pas ceux dont c'est le prénom. « Dupont » : un vrai Dupont avant Dupont-Moreau.
            for faibles in (("prenom", "debut") if apres_civilite else (), ("debut",)):
                trouves = [t for t in trouves if t[1] not in faibles] or trouves
            for identifiant, genre in trouves:
                if nomme(debut, fin, cle, genre) and not quelqu_un_d_autre(debut, fin, identifiant, genre):
                    places.setdefault(identifiant, set()).update(range(debut, fin))
    figees = {i: frozenset(p) for i, p in places.items()}
    distinctes = set(figees.values())
    entieres = {p for p in distinctes if not any(p < autre for autre in distinctes)}
    return {i: p for i, p in figees.items() if p in entieres}


def chercher(contacts: Sequence[Any], cherche: str) -> list[Any]:
    """Les fiches que ces mots désignent, la plus juste d'abord : « Roy » ne rend ni Leroy ni Royer quand un Roy existe,
    et « Martin » rend les Martin avant Martine Paul. Vide : rien ne porte ce nom en entier."""
    morceaux, dites = _morceaux(cherche), set(coordonnees_de(cherche))
    cle, voulus = "".join(morceaux), set(morceaux)
    if not voulus:
        return []

    def rang(contact: Any) -> int:
        if dites and dites & set(coordonnees_de(f"{contact.phone or ''} ; {contact.email or ''}")):
            return 0
        if (genre := _cles(contact).get(cle)) and (genre != "entier" or len(morceaux) > 1):  # « Petitjean » n'est pas Jean Petit.
            return {"entier": 0, "nom": 1, "societe": 2, "prenom": 3}.get(genre, 4)
        return 4 if voulus <= {*_morceaux(contact.first_name), *_morceaux(contact.last_name), *_morceaux(contact.company)} else 9

    rangs = {c.id: rang(c) for c in contacts}
    # « Paul Martin » en entier : Jean-Paul Martin n'est pas lui.
    borne = 3 if 0 in rangs.values() else 9
    justes = [c for c in contacts if rangs[c.id] < borne]
    if not justes:
        # « Paul Martin Volx », « Mme d'Hauteville et Mme Le Goff » : des noms, avec autre chose autour.
        from app.services.fiches_concernees import mots_partages

        nommees = personnes_nommees(cherche, contacts)
        rangs = {i: -len(mots_partages(cherche, f"{c.company or ''} {c.address or ''} {c.notes or ''}")) for c in contacts if (i := c.id) in nommees}
        justes = [c for c in contacts if c.id in nommees]
    return sorted(justes, key=lambda c: (rangs[c.id], c.stage != "active", normaliser(f"{c.last_name or ''} {c.first_name or ''} {c.company or ''}")))


def prenom_a_verifier(texte: str, contact: Any, places: frozenset[int]) -> bool:
    """« Julie Martin veut un devis » commence comme « Appelle Martin » : le premier mot est peut-être un prénom qui n'est pas le sien."""
    mots, debut = _mots(ADRESSES_RE.sub(" ; ", texte)), min(places)
    if debut <= 0 or not mots[debut].colle or (avant := mots[debut - 1]).civilite or not (avant.debut and avant.majuscule):
        return False
    return bool(contact.first_name) and avant.lu not in _morceaux(contact.first_name)


def texte_de_la_fiche(contact: Contact) -> str:
    """Ce que la fiche dit aujourd'hui, adresse comprise. L'index garde le texte du jour où il l'a appris."""
    from app.routers.memory import _contact_to_embedding_text

    texte: str = _contact_to_embedding_text(contact)
    return f"{texte}\nAdresse: {contact.address}" if contact.address else texte


@dataclass(frozen=True)
class Fiches:
    contacts: list[Contact]
    #: À dire au modèle quand un nom désigne plusieurs personnes, ou peut-être quelqu'un d'autre.
    doute: str = ""
    #: Le client du projet de cette conversation.
    client: str | None = None


async def contacts_du_message(
    session: AsyncSession, message: str, rapproches: Sequence[str], scope: str | None, scope_id: str | None, conversation_id: str | None,
) -> Fiches:
    """Les personnes nommées, puis celles que l'index rapproche d'une recherche parmi les gens."""
    from app.services.carnet import meme_personne
    from app.services.fiches_concernees import mots_partages, partages_attendus

    def visibles(requete: Any) -> Any:
        return cloison_contacts(requete, scope or "global", scope_id, conversation_id)

    lignes = (await session.execute(visibles(select(  # type: ignore[call-overload]
        Contact.id, Contact.first_name, Contact.last_name, Contact.company, Contact.phone, Contact.email)))).all()
    nommees = personnes_nommees(message, lignes)
    client = await _client_du_projet(session, scope, scope_id)
    if client in nommees:
        # « M. Martin », dans la conversation du projet de Paul Martin : c'est lui.
        nommees = {i: p for i, p in nommees.items() if i == client or p != nommees[client]}
    # Quelqu'un est nommé : lui seul. Sinon l'index propose, et la fiche doit porter les mots de la recherche.
    attendus = partages_attendus(message)
    voulus = list(nommees) or (list(dict.fromkeys(rapproches)) if attendus else [])
    if client and client not in voulus:
        voulus.append(client)
    if not voulus:
        return Fiches([])
    lues = {c.id: c for c in (await session.execute(visibles(select(Contact).where(col(Contact.id).in_(voulus))))).scalars().all()}

    def communs(contact: Contact) -> int:
        # Sans les intitulés : « son téléphone ? » ne rapproche pas toutes les fiches qui en ont un.
        return len(mots_partages(message, " ".join(filter(None, (contact.company, contact.notes, contact.tags, contact.address)))))

    if nommees:
        gardees = sorted((lues[i] for i in nommees if i in lues), key=lambda c: (-len(nommees[c.id]), -communs(c), c.display_name))
    else:
        gardees = [lues[i] for i in voulus if i in lues and i != client and communs(lues[i]) >= attendus]
    if client in lues and client not in nommees:
        # « Quel est son numéro ? » : le client du projet est toujours concerné, comme ses fiches mémoire. En tête si personne d'autre n'est nommé.
        gardees.insert(min(len(gardees), AU_PLUS - 1) if nommees else 0, lues[client])
    doutes = []
    for places in dict.fromkeys(nommees.values()):
        memes = [lues[i] for i, p in nommees.items() if p == places and i in lues]
        if len(memes) > 1 and not all(meme_personne(memes[0], c) for c in memes[1:]):
            doutes.append(len(memes))
    doute = "" if not doutes else (
        "Plusieurs personnes du carnet portent ce nom" + (f" ({max(doutes)} fiches, {AU_PLUS} jointes au plus)" if max(doutes) > AU_PLUS else "")
        + ". N'en choisis une que si la demande la désigne (prénom, entreprise, commune, travaux) ; sinon demande laquelle, "
          "sans écrire ni préparer quoi que ce soit au nom de l'une d'elles.")
    if any(prenom_a_verifier(message, c, nommees[c.id]) for c in gardees if c.id in nommees):
        doute = f"{doute} Vérifie le prénom : si la demande en donne un autre que celui de la fiche, c'est quelqu'un d'autre.".strip()
    return Fiches(gardees[:AU_PLUS], doute, client)


async def _client_du_projet(session: AsyncSession, scope: str | None, scope_id: str | None) -> str | None:
    from app.models.entities import Project

    projet = await session.get(Project, scope_id) if scope == "project" and scope_id else None
    return projet.contact_id if projet is not None else None


async def _projets(session: AsyncSession, message: str, rapproches: Sequence[str], scope: str | None, scope_id: str | None, conversation_id: str | None) -> list[Any]:
    """Les projets rapprochés qui concernent la demande, tels qu'ils sont aujourd'hui : un projet renommé garde son nom neuf."""
    from app.models.entities import Project
    from app.routers.memory import _project_to_embedding_text
    from app.services.fiches_concernees import projet_concerne
    from app.services.memory_tools import _cloison_projets

    if not rapproches:
        return []
    lus = {p.id: p for p in (await session.execute(_cloison_projets(
        select(Project).where(col(Project.id).in_(rapproches)), scope or "global", scope_id, conversation_id))).scalars().all()}
    return [lus[i] for i in dict.fromkeys(rapproches) if i in lus and (
        i == scope_id or projet_concerne(message, _project_to_embedding_text(lus[i])))]


async def blocs_du_carnet(
    session: AsyncSession, message: str, rapproches: dict[str, list[str]], *, scope: str | None, scope_id: str | None,
    conversation_id: str | None, documents_permis: bool,
) -> tuple[list[str], bool]:
    """Les fiches et les projets à joindre, sous enveloppe, relus en base ; vrai si l'un d'eux vient d'un document."""
    from app.routers.memory import _project_to_embedding_text
    from app.services import origines_documentaires
    from app.services.prompt_security import get_prompt_security

    fiches = await contacts_du_message(session, message, rapproches.get("contact", []), scope, scope_id, conversation_id)
    projets = await _projets(session, message, rapproches.get("project", []), scope, scope_id, conversation_id)
    documentaires = {(genre, i) for genre, lignes in (("contact", fiches.contacts), ("project", projets))
                     for i in await origines_documentaires.ids_documentaires(session, genre, [x.id for x in lignes])}
    blocs: list[str] = []
    issus = False
    for genre, ligne, texte in (
        *(("contact", c, f"**Contact**{', le client de ce projet' if c.id == fiches.client else ''}: {c.display_name}\n{texte_de_la_fiche(c)}")
          for c in fiches.contacts),
        *(("project", p, f"**Projet** ({p.status}): {p.name}\n{_project_to_embedding_text(p)}") for p in projets),
    ):
        if (genre, ligne.id) in documentaires:
            if not documents_permis:
                continue
            origines_documentaires.noter_lecture(genre, [ligne.id])
            issus = True
        blocs.append(str(get_prompt_security().sanitize_for_context(texte, source="memoire")))
    if fiches.doute and blocs:
        blocs.append(fiches.doute)
    return blocs, issus
