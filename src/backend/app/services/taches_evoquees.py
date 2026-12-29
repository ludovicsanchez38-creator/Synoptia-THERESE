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
from app.services.oreille import cle_sonore
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, or_, select

_LUES = 200
_CITEES = 3
#: « Jé eu lémailleur », « jé apelé dargile » : l'article ou le pronom collé au mot, sans apostrophe.
_COLLE_RE = re.compile(r"^(?:qu|[ldjmnst])(?=[aeiouyh]\w{4,})")
_PIECE_RE = re.compile(r"\b(?:factur(?:e[rzs]?|ation)|devis|(?:un|des|les) avoirs?|tva|ttc|ht)\b", re.IGNORECASE)
_TACHE_RE = re.compile(r"\b(?:t[aâ]ches?|coche[rz]?|marque[rz]?\b.{0,30}\b(?:fait\w*|termin\w*))\b", re.IGNORECASE)


def _sons(texte: str) -> set[str]:
    return {c for m in mots(texte) if len(m) >= 5 and not m.isdigit() and m not in _FAIBLES and len(c := cle_sonore(m)) >= 3}


def evoque(message: str, titre: str) -> bool:
    """Un mot du titre, hors son verbe (« Appeler… », « Envoyer… »), s'entend dans le message."""
    sujet = re.sub(r"^\s*\w+(?:er|ir|re)\b\s*", "", titre, count=1)
    decolle = " ".join(_COLLE_RE.sub("", m) for m in mots(message))
    return bool(_sons(sujet) & (_sons(message) | _sons(decolle)))


async def note_des_taches(session: Any, message: str, project_id: str | None = None) -> str:
    """Les tâches ouvertes que ce message évoque, pour le modèle. Rien si aucune ne ressemble."""
    if not isinstance(session, AsyncSession) or not message.strip() or not _sons(message):
        return ""
    # Un article vendu à deux personnes ne lie pas leurs commandes. Le titre
    # de la tâche de l'une devenait le libellé de la facture de l'autre.
    if _PIECE_RE.search(message) and not _TACHE_RE.search(message):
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
