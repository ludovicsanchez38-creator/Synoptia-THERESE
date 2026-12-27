"""L’agenda des nouveaux rendez-vous du fil est une préférence du profil, indépendante du fournisseur."""

import json
import re
import unicodedata
from datetime import UTC, datetime
from hashlib import sha256

from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

from ...models.entities import Calendar, EmailAccount, Preference

CLE = "agenda_par_defaut"
INDISPONIBLE = "L’agenda par défaut est introuvable. Dans Agenda, choisis celui à utiliser pour les rendez-vous du fil."


async def lire(session: AsyncSession) -> str | None:
    valeur = await session.scalar(select(col(Preference.value)).where(col(Preference.key) == CLE))
    if valeur is None:
        return None
    try:
        choix = json.loads(valeur)
    except ValueError:
        return ""  # Un réglage illisible ne vaut pas une autorisation de changer d’agenda.
    if choix is None:
        return None
    return choix if isinstance(choix, str) else ""


def disponible(agenda: Calendar, compte: EmailAccount | None) -> bool:
    if agenda.provider == "google":
        return compte is not None and compte.provider in ("google", "gmail")
    if agenda.provider == "microsoft":
        return compte is not None and compte.provider == "microsoft"
    return agenda.provider in ("local", "caldav")


async def choisir(session: AsyncSession, identifiant: str | None) -> bool:
    """Vérifier sur le poste, sans synchroniser ni modifier le calendrier principal du compte."""
    if identifiant is not None:
        agenda = await session.get(Calendar, identifiant)
        if not agenda:
            return False
        compte = await session.get(EmailAccount, agenda.account_id) if agenda.account_id else None
        if not disponible(agenda, compte):
            return False
    valeur = json.dumps(identifiant)
    ajout = insert(Preference).values(key=CLE, category="calendar", value=valeur)
    await session.execute(ajout.on_conflict_do_update(
        index_elements=["key"], set_={"value": valeur, "updated_at": datetime.now(UTC)},
    ))
    await session.commit()
    return True


CARTE_PERIMEE = "L’agenda a changé. Aucun rendez-vous enregistré. Demande une nouvelle carte pour vérifier la destination."


def repere(agenda: Calendar | EmailAccount) -> str:
    """Comparer la cible distante sans publier sa référence ni l’adresse du serveur sur la carte."""
    cible: list[str | None] = [agenda.id] if isinstance(agenda, EmailAccount) else [
        agenda.account_id, agenda.remote_id, agenda.caldav_url, agenda.caldav_username,
    ]
    return sha256(json.dumps(cible).encode()).hexdigest()


def _mots(texte: str) -> str:
    lettres = unicodedata.normalize("NFD", texte.casefold())
    return " ".join(re.findall(r"\w+", "".join(c for c in lettres if unicodedata.category(c) != "Mn")))


def noms_presents(agendas: list[tuple[str, str]], message: str) -> list[str]:
    texte = f" {_mots(message)} "
    return [i for i, nom in agendas if (mots := _mots(nom)) and f" {mots} " in texte]


def designation(agendas: list[tuple[str, str]], message: str) -> list[str] | None:
    """None sans indication, liste vide en cas de doute. « Une visite perso » ne choisit pas Perso."""
    texte = _mots(message)
    presents = noms_presents(agendas, message)
    prefixe = r"\b(?:dans|sur|agenda|calendrier) (?:(?:mon|le|l) )?(?:(?:agenda|calendrier) )?"
    for i, nom in agendas:
        if i not in presents:
            continue
        mots = _mots(nom)
        if texte == mots or re.search(prefixe + re.escape(mots) + r"\b", texte):
            if re.search(r"\b(?:pas|sauf|ni|plutot que|au lieu de) " + prefixe, texte) or re.search(r"\bou (?:dans|sur)\b", texte):
                return []
            return presents
    # Ne pas remplacer un agenda inconnu par le choix habituel. Les indications
    # temporelles (« dans mon agenda jeudi ») ne sont pas des noms.
    if agendas and re.search(
        r"\b(?:dans|sur) (?:(?:mon|le|l) )?(?:agenda|calendrier) "
        r"(?!(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|demain|aujourd hui|ce|cette|le|du|un|une|pour|a|par defaut)\b)[a-z]",
        texte,
    ):
        return []
    return None
