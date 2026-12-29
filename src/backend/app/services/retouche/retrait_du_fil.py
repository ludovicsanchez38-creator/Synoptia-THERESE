"""Vérifier la correction d'un document créé dans le fil, avant la carte."""

from __future__ import annotations

import re
from typing import Any

from app.services.demande_comprise import CLE_COMPRISE, REFAIRE
from app.services.retouche.commun import cle, demande_un_retrait, sans_marques
from app.services.retouche.rang import rang_dit

_SEPARATION = re.compile(r"(?m)^[ \t]*-{3,}[ \t]*$")
_MOTS = re.compile(r"(?<!\w)[+-]?\d+(?:[.,]\d+)?|[\w]+|[%€]")


def _citation(texte: str) -> list[str]:
    """Les mots dans l'ordre, avec les montants, sans les marques de liste ou de titre."""
    return _MOTS.findall(sans_marques(texte).casefold())


def _sans_les_citations(fmt: str, contenu: str, cites: list[str], message: str) -> str | None:
    """Uniquement des unités entières, identifiées une seule fois. Ne jamais décaler une formule."""
    if not cites or (fmt == "xlsx" and "=" in contenu):
        return None
    diapos = fmt == "pptx"
    parties = _SEPARATION.split(contenu) if diapos else contenu.splitlines()
    cles = [_citation(p) for p in parties]
    retraits = set()
    for cite in cites:
        cherche = _citation(cite)
        if not cherche or cles.count(cherche) != 1:
            return None
        place = cles.index(cherche)
        if not diapos and place + 1 < len(parties) and re.fullmatch(r"[ |:\t-]+", parties[place + 1]):
            return None  # Une tête de tableau n'est pas une ligne de données.
        retraits.add(place)
    if diapos and (rang := rang_dit(message, len(parties))) is not None and retraits != {rang}:
        return None
    reste = [p for i, p in enumerate(parties) if i not in retraits]
    if not any(_citation(p) for p in reste) or (diapos and len(reste) < 2):
        return None
    return "\n\n---\n\n".join(p.strip() for p in reste) if diapos else "\n".join(reste).strip()


def retirer_les_citations(arguments: dict[str, Any], fmt: str, message: str) -> bool:
    contenu = str(arguments.get("content") or "")
    cites = (arguments.get(CLE_COMPRISE) or {}).get("a_retirer") or []
    if not (corrige := _sans_les_citations(fmt, contenu, cites, message)):
        return False
    if fmt == "pptx":
        from app.services.skills.pptx_generator import diapositives_annoncees

        # Après un retrait, deux blocs peuvent être pris pour deux pages de corps
        # précédées d'une couverture supplémentaire. Le plan initial levait ce doute.
        if diapositives_annoncees(contenu):
            arguments["_nb_diapositives"] = len(_SEPARATION.split(corrige))
    arguments["content"] = corrige
    return True


def verifier_la_reprise(arguments: dict[str, Any], fmt: str, avant: str, message: str) -> str:
    """Rendre un avis seulement si le contenu ne change pas et qu'un changement de texte est attendu."""
    demande = arguments.get(CLE_COMPRISE) or {}
    cites = demande.get("a_retirer") or []
    contenu = str(arguments.get("content") or "")
    if not avant or cle(avant) != cle(contenu) or not (cites or demande.get("reprise") or demande_un_retrait(message)):
        return ""
    if not cites and (demande.get("reprise") == REFAIRE or arguments.get("style") or arguments.get("_style_demande")
                      or any(demande.get(c) for c in ("couleur", "a_colorer", "une_page", "texte_plus_grand", "paysage"))):
        return ""
    if retirer_les_citations(arguments, fmt, message):
        return ""
    return "Le contenu est identique à celui du fichier précédent. La correction demandée n’y figure pas."
