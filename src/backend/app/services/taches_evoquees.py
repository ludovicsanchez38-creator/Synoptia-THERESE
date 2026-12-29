"""« J'ai enfin eu le tonnelier, une bonne chose de faite » : la tâche ouverte dont il parle (0.93, Plateau, passe 9).

La consigne disait de chercher la tâche quand la personne dit « c'est fait ». Dit autrement, ou avec une faute
(« g eu le tonelier »), THÉRÈSE répondait « parfait » et la tâche restait ouverte. Le moteur rapproche ici le message des
titres des tâches, par leurs mots et par leur son, sans regarder la tournure ; le modèle juge si la chose est faite."""

from __future__ import annotations

import re
from typing import Any

from app.models.entities import Task
from app.services.fiches_concernees import _FAIBLES
from app.services.memory_cards import mots
from app.services.oreille import cle_sonore, note_de_lecture
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, or_, select

_LUES = 200
_CITEES = 3
#: « Jé eu lémailleur », « jé apelé dargile » : l'article ou le pronom collé au mot, sans apostrophe.
_COLLE_RE = re.compile(r"^(?:qu|[ldjmnst])(?=[aeiouyh]\w{4,})")
_PIECE_RE = re.compile(r"\b(?:factur(?:e[rzs]?|ation)|devis|(?:un|des|les) avoirs?|tva|ttc|ht)\b", re.IGNORECASE)
_TACHE_RE = re.compile(r"\b(?:t[aâ]ches?|coche[rz]?|marque[rz]?\b.{0,30}\b(?:fait\w*|termin\w*))\b", re.IGNORECASE)


def _sons(texte: str, minimum: int = 5) -> set[str]:
    return {c for m in mots(texte) if len(m) >= minimum and not m.isdigit() and m not in _FAIBLES and len(c := cle_sonore(m)) >= 3}


def evoque(message: str, titre: str) -> bool:
    """Un mot du titre, hors son verbe (« Appeler… », « Envoyer… »), s'entend dans le message."""
    # Un article vendu à deux personnes ne lie pas leurs commandes. Le titre
    # de la tâche de l'une devenait le libellé de la facture de l'autre.
    if _PIECE_RE.search(message) and not _TACHE_RE.search(message):
        return False
    sujet = re.sub(r"^\s*\w+(?:er|ir|re)\b\s*", "", titre, count=1)
    decolle = " ".join(_COLLE_RE.sub("", m) for m in mots(message))
    if _sons(sujet) & (_sons(message) | _sons(decolle)):
        return True
    # Un nom court seul serait trop vague. Il faut aussi entendre le verbe du titre.
    verbe = titre.removesuffix(sujet).strip()
    return bool(verbe and _sons(sujet, 4) & _sons(message, 4) and cle_sonore(verbe) in {cle_sonore(m) for m in mots(message)})


def relecture_de_tache(message: str, reponse: str, note: str) -> str:
    """Un accusé de réception peut avoir reformulé la dictée sans proposer la carte."""
    if not note or not note_de_lecture([message]) or "?" in message or _PIECE_RE.search(message):
        return ""
    citations = re.findall(r'[«“"]([^»”"\n]{4,250})[»”"]', reponse)
    if len(citations) != 1 or re.search(r"\?|\b(?:pas?|jamais|rien|sans|plus|aucun|non)\b", message + " " + citations[0], re.I):
        return ""
    lecture = citations[0]
    if not re.search(r"\bj(?:['’]ai|e (?:l['’]ai|les ai))\s+\w+é(?:e?s?)\b", lecture, re.I):
        return ""
    titres = [t for t in re.findall("« ([^»]+) »", note) if evoque(lecture, t) and evoque(message, t)]
    if len(titres) != 1:
        return ""
    return (f"\nRelis la demande de la personne. La tâche ouverte « {titres[0]} » semble correspondre. "
            "Si elle dit avoir accompli cette tâche, propose uniquement modifier_ou_annuler avec quoi=tache, geste=terminer et son titre exact. "
            "En cas de doute, n’appelle aucun outil.")


async def note_des_taches(session: Any, message: str, project_id: str | None = None) -> str:
    """Les tâches ouvertes que ce message évoque, pour le modèle. Rien si aucune ne ressemble."""
    if not isinstance(session, AsyncSession) or not message.strip() or not _sons(message, 4):
        return ""
    lignes = (await session.execute(
        select(Task).where(col(Task.status).in_(("todo", "in_progress")),
                           or_(col(Task.project_id).is_(None), col(Task.project_id) == project_id))
        .order_by(col(Task.due_date).is_(None), col(Task.due_date)).limit(_LUES)
    )).scalars().all()
    trouvees = [t for t in lignes if evoque(message, t.title)][:_CITEES]
    if not trouvees:
        return ""
    # Un titre reste sur sa ligne : un saut de ligne y ouvrirait une consigne.
    dites = " ; ".join(f"« {' '.join(t.title.split())[:120]} »" for t in trouvees)
    return (f"\nTâche(s) ouverte(s) dont ce message parle peut-être : {dites}. Si l'utilisateur raconte que la chose est faite, prépare "
            "modifier_ou_annuler avec geste=terminer dans cette réponse. Sinon, n'en parle pas. "
            "N’utilise aucun détail de ce titre pour compléter un autre document ou message.\n")
