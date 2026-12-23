"""« La quatrième ne sert à rien, retire-la » : c'est la quatrième qui part (0.93, Plateau, passe 11).

Le modèle retirait la troisième, une fois sur neuf : il comptait sans la couverture. La réponse annonçait quatre diapositives, le fichier en avait
quatre, et la mauvaise manquait. Le moteur compare le rang dit par la personne à la diapositive qui disparaît, et rend la main au modèle s'ils ne
s'accordent pas. Il ne retire rien lui-même."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

from app.services.oreille import bien_ecrit
from app.services.retouche.annonce import MARQUE_A_REVOIR
from app.services.retouche.commun import cle, ressemblance
from sqlalchemy.ext.asyncio import AsyncSession

_ORDINAUX = {"première": 1, "deuxième": 2, "seconde": 2, "troisième": 3, "quatrième": 4, "cinquième": 5, "sixième": 6, "septième": 7, "huitième": 8,
             "neuvième": 9, "dixième": 10, "avant-dernière": -2, "dernière": -1}
_RANG_RE = re.compile(
    rf"\b(?P<mot>{'|'.join(sorted(_ORDINAUX, key=len, reverse=True))})\b"
    r"|\b(?:la|diapo\w*|slide|page|num[ée]ro|n°)\s*(?P<n>\d{1,2})(?:e|è?me|ème)?\b(?!\s*(?:€|%|h\b|euros?|mois|jours?|ans?|[.,]\d))", re.IGNORECASE)


def rang_dit(message: str, combien: int) -> int | None:
    """Le rang que nomme la personne (0 pour la première), s'il n'y en a qu'un."""
    lus = {_ORDINAUX[t["mot"].casefold()] if t["mot"] else int(t["n"]) for t in _RANG_RE.finditer(bien_ecrit(message, _ORDINAUX))}
    if len(lus) != 1:
        return None
    rang = lus.pop()
    rang = rang - 1 if rang > 0 else combien + rang
    return rang if 0 <= rang < combien else None


def _diapositives(chemin: Path) -> list[list[str]]:
    from app.services.retouche.presentation import _lignes
    from pptx import Presentation

    return [[cle(x.texte) for x in _lignes(d.shapes._spTree) if not x.mobilier] for d in Presentation(str(chemin)).slides]


def _reprises(avant: list[list[str]], contenu: str) -> set[int]:
    """Les diapositives d'avant que le texte proposé garde."""
    from app.services.retouche.presentation import _proposees

    gardees: set[int] = set()
    for proposee in _proposees(contenu):
        siennes = [cle(b.texte) for b in proposee.lignes()]
        notes = [(sum(max((ressemblance(x, y) for y in siennes), default=0.0) for x in lignes) / len(lignes) if lignes else 0.0, -i)
                 for i, lignes in enumerate(avant) if i not in gardees]
        if notes and (meilleure := max(notes))[0] >= 0.6:
            gardees.add(-meilleure[1])
    return gardees


def mauvaise_diapositive(avant: list[list[str]], contenu: str, message: str) -> str | None:
    """Pour le modèle, à la place de la carte. Une seule diapositive en moins, et ce n'est pas celle que la personne a nommée."""
    rang = rang_dit(message, len(avant))
    parties = sorted(set(range(len(avant))) - _reprises(avant, contenu))
    if rang is None or len(parties) != 1 or parties[0] == rang:
        return None

    def nom(i: int) -> str:
        return avant[i][0][:80] if avant[i] else "sans texte"

    return (f"{MARQUE_A_REVOIR} : l'utilisateur parle de la diapositive {rang + 1}, « {nom(rang)} », et ton contenu enlève la {parties[0] + 1}, « {nom(parties[0])} ». "
            "La couverture compte pour la 1. Aucune carte n'est posée. Rappelle generate_document : remets celle que tu as enlevée, enlève celle qu'il a nommée, "
            "et cite son titre dans ta réponse.")


async def rang_a_revoir(arguments: dict[str, Any], session: Any, conversation_id: str | None, message: str) -> str | None:
    from app.services.retouche.geste import fichiers_du_fil

    if str(arguments.get("format") or "").strip().lower() != "pptx" or not conversation_id or not isinstance(session, AsyncSession):
        return None
    sources = await fichiers_du_fil(session, conversation_id, "pptx")
    if not sources:
        return None
    try:
        avant = await asyncio.to_thread(_diapositives, sources[0].chemin)
        return await asyncio.to_thread(mauvaise_diapositive, avant, str(arguments.get("content") or ""), message)
    except Exception:  # noqa: BLE001 - un fichier qui ne se relit pas ne retient pas la carte
        return None
