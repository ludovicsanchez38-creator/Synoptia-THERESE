"""Ne pas imprimer les arguments d’une carte de document dans la réponse en flux."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .notes_du_logiciel import FiltreTexteDuClasseur
    from .providers.base import ToolCall
    from .tarifs import FiltreTarifs


_OUVERTURE = "```json"
_BLOC = re.compile(r"^```json[ \t]*\r?\n(.*?)^```[ \t]*(?=\r?$)", re.IGNORECASE | re.DOTALL | re.MULTILINE)


def _repris_dans_la_carte(brouillon: str, final: object) -> bool:
    """Le texte de la carte peut omettre des précisions du brouillon, en gardant l’ordre."""
    if not isinstance(final, str) or not final.strip():
        return False
    reste = iter(brouillon)
    return all(caractere in reste for caractere in final)


def _sans_appel(texte: str, appels: list[ToolCall]) -> str:
    documents = [a.arguments for a in appels if a.name == "generate_document" and not getattr(a, "arguments_invalides", False)]
    if not documents:
        return texte

    def garder_exemple(bloc: re.Match[str]) -> str:
        try:
            objet = json.loads(bloc[1])
        except (ValueError, RecursionError):
            return bloc[0]
        if not isinstance(objet, dict) or objet.get("action", "generate_document") != "generate_document":
            return bloc[0]
        # Le brouillon et les arguments finaux peuvent différer de quelques mots.
        # Seule la carte du même tour, du même titre et du même format fait foi.
        if all(isinstance(objet.get(cle), str) and objet[cle].strip() for cle in ("format", "title", "content")):
            for document in documents:
                if (document.get("format") == objet["format"] and document.get("title") == objet["title"]
                        and _repris_dans_la_carte(objet["content"], document.get("content"))):
                    return ""
        return bloc[0]

    return _BLOC.sub(garder_exemple, texte)


class FiltreAppelDeDocument:
    """L’appel peut arriver après le texte. Seul un début de bloc JSON attend le verdict du tour."""

    def __init__(self, filtre: FiltreTarifs | FiltreTexteDuClasseur, appels: list[ToolCall]) -> None:
        self._filtre = filtre
        self._appels = appels
        self._debut = True
        self._amorce = ""
        self._suite: list[str] = []

    @property
    def recu_repris(self) -> bool:
        return bool(self._filtre.recu_repris)

    def pousser(self, morceau: str) -> str:
        if self._suite:
            self._suite.append(morceau)
            return ""
        texte = self._amorce + morceau
        self._amorce = ""
        for marque in re.finditer(r"^`", texte, re.MULTILINE):
            i = marque.start()
            if i == 0 and not self._debut:
                continue
            debut = texte[i:i + len(_OUVERTURE)].lower()
            if debut == _OUVERTURE:
                self._suite.append(texte[i:])
            elif _OUVERTURE.startswith(debut):
                self._amorce = texte[i:]
            else:
                continue
            texte = texte[:i]
            break
        if texte:
            self._debut = texte.endswith("\n")
        return self._filtre.pousser(texte)

    def vider(self) -> str:
        fin = _sans_appel("".join(self._suite), self._appels) if self._suite else self._amorce
        self._suite.clear()
        self._amorce = ""
        self._debut = True
        return self._filtre.pousser(fin) + self._filtre.vider()
