"""Les totaux d'une feuille ajoutée se calculent sur les lignes d'origine.

« Ajoute une feuille avec le total des heures par salarié » : un modèle additionne de
tête, et se trompe (91,5 h pour 85,5). Quand le tableau ajouté reprend les catégories
d'une colonne du classeur et une de ses colonnes de nombres, chaque valeur écrite à la
main devient la formule qui la calcule. Le moteur ne remplace que ce qu'il reconnaît :
une valeur au moins doit déjà être juste, et les autres en être proches.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.services.retouche.commun import Bilan, cle
from openpyxl.utils import get_column_letter

_TOTAL_RE = re.compile(r"^(?:total|totaux|ensemble|somme)\b", re.IGNORECASE)
#: Une autre grandeur que la somme de la colonne.
_AUTRE_MESURE_RE = re.compile(r"\b(?:nombre|nb|jours?|moyenne|moyen|taux|part|max\w*|min\w*|dont|sup\w*|écart)\b|%", re.IGNORECASE)
_PROCHE = 0.15


@dataclass
class _Source:
    feuille: Any
    debut: int
    fin: int
    #: colonne -> ses catégories ; colonne -> son titre, pour les nombres.
    categories: dict[int, set[str]]
    nombres: dict[int, str]

    def plage(self, colonne: int) -> str:
        lettre = get_column_letter(colonne)
        nom = self.feuille.title.replace("'", "''")
        return f"'{nom}'!${lettre}${self.debut}:${lettre}${self.fin}"


def _cle(texte: Any) -> str:
    lu: str = cle(str(texte if texte is not None else "")).casefold()
    return lu


def _source(feuille: Any) -> _Source | None:
    """Le premier tableau de la feuille : un en-tête de textes, puis au moins trois lignes qui se suivent."""
    largeur = min(feuille.max_column, 60)

    def rangee(ligne: int) -> list[Any]:
        return [feuille.cell(ligne, c).value for c in range(1, largeur + 1)]

    entete = next((x for x in range(1, min(feuille.max_row, 40)) if sum(isinstance(v, str) and not v.startswith("=") for v in rangee(x)) >= 2
                   and sum(v not in (None, "") for v in rangee(x + 1)) >= 2), None)
    if entete is None:
        return None
    colonnes = [c for c, v in enumerate(rangee(entete), 1) if v not in (None, "")]
    fin = entete
    while fin < feuille.max_row and any(feuille.cell(fin + 1, c).value not in (None, "") for c in colonnes) and not any(
            _TOTAL_RE.match(_cle(feuille.cell(fin + 1, c).value)) for c in colonnes[:2]):
        fin += 1
    if fin - entete < 3:
        return None
    source = _Source(feuille, entete + 1, fin, {}, {})
    for colonne in colonnes:
        pleines = [v for x in range(entete + 1, fin + 1) if (v := feuille.cell(x, colonne).value) not in (None, "")]
        if pleines and all(_nombre(v) for v in pleines):
            source.nombres[colonne] = _cle(feuille.cell(entete, colonne).value)
        elif pleines and all(isinstance(v, str) and not v.startswith("=") for v in pleines):
            source.categories[colonne] = {_cle(v) for v in pleines}
    return source if source.categories and source.nombres else None


def calculer_les_totaux(zone: Any, feuilles: list[Any], calcul: Any, bilan: Bilan) -> None:
    """Remplace les totaux écrits à la main de la feuille ajoutée par leurs formules."""
    for source in [s for f in feuilles if (s := _source(f)) is not None]:
        if _d_apres(zone, source, calcul, bilan):
            return


def _d_apres(zone: Any, source: _Source, calcul: Any, bilan: Bilan) -> bool:
    feuille = zone.feuille
    colonnes = sorted(zone.colonnes_de.values())
    lignes = [x for x in sorted(zone.lignes_de.values()) if x > zone.entete]
    donnees = [x for x in lignes if not any(_TOTAL_RE.match(_cle(feuille.cell(x, c).value)) for c in colonnes)]
    if not donnees:
        return False
    reperes: dict[int, int] = {}
    for colonne in colonnes:
        textes = [_cle(feuille.cell(x, colonne).value) for x in donnees]
        choix = next((c for c, connues in source.categories.items() if c not in reperes.values() and all(t in connues for t in textes)), None)
        if choix is not None:
            reperes[colonne] = choix
    if not reperes:
        return False
    criteres = "".join(f",{source.plage(c)},${get_column_letter(ici)}{{ligne}}" for ici, c in reperes.items())
    formules: dict[tuple[int, int], str] = {}
    croisees: list[int] = []
    for colonne in colonnes:
        if colonne in reperes or not all(_nombre(feuille.cell(x, colonne).value) for x in donnees):
            continue
        titre = _cle(feuille.cell(zone.entete, colonne).value)
        croisee = next((c for c, connues in source.categories.items() if c not in reperes.values() and titre in connues), None)
        # Un tableau croisé additionne la seule colonne de nombres ; sinon le titre la nomme.
        somme = next(iter(source.nombres), None) if len(source.nombres) == 1 else next(
            (c for c, nom in source.nombres.items() if set(re.findall(r"\w{4,}", nom)) & set(re.findall(r"\w{4,}", titre))), None)
        if croisees and croisee is None and _TOTAL_RE.match(titre):
            voisines = f"{get_column_letter(min(croisees))}{{ligne}}:{get_column_letter(max(croisees))}{{ligne}}"
            formules |= {(x, colonne): f"=SUM({voisines.format(ligne=x)})" for x in donnees}
            continue
        if somme is None or (croisee is None and _AUTRE_MESURE_RE.search(titre)):
            continue
        lettre = get_column_letter(colonne)
        de_plus = f",{source.plage(croisee)},{lettre}${zone.entete}" if croisee is not None else ""
        candidates = {(x, colonne): f"=SUMIFS({source.plage(somme)}{criteres.format(ligne=x)}{de_plus})" for x in donnees}
        if _reconnues(feuille, candidates, calcul):
            formules |= candidates
            if croisee is not None:
                croisees.append(colonne)
    if not formules:
        return False
    for ligne in (x for x in lignes if x not in donnees and x == donnees[-1] + 1):
        for colonne in {c for _, c in formules}:
            if _nombre(feuille.cell(ligne, colonne).value):
                lettre = get_column_letter(colonne)
                formules[(ligne, colonne)] = f"=SUM({lettre}{donnees[0]}:{lettre}{donnees[-1]})"
    _poser(zone, formules, calcul, bilan)
    return True


def _nombre(valeur: Any) -> bool:
    return isinstance(valeur, int | float) and not isinstance(valeur, bool)


def _reconnues(feuille: Any, formules: dict[tuple[int, int], str], calcul: Any) -> bool:
    """Une valeur au moins est juste, les autres en sont proches : c'est bien cette somme."""
    justes = 0
    for (ligne, colonne), formule in formules.items():
        ecrite, calculee = float(feuille.cell(ligne, colonne).value), calcul(feuille, formule)
        if not _nombre(calculee) or abs(calculee - ecrite) > _PROCHE * max(1.0, abs(calculee)):
            return False
        justes += abs(calculee - ecrite) < 0.006
    return justes > 0


def _poser(zone: Any, formules: dict[tuple[int, int], str], calcul: Any, bilan: Bilan) -> None:
    feuille = zone.feuille
    avant = {place: feuille.cell(*place).value for place in formules}
    for (ligne, colonne), formule in formules.items():
        feuille.cell(ligne, colonne).value = formule
    for (ligne, colonne), formule in formules.items():
        calculee = calcul(feuille, formule)
        if _nombre(calculee) and abs(calculee - avant[(ligne, colonne)]) >= 0.006:
            nom = " ".join(str(v) for c in range(1, colonne) if isinstance(v := feuille.cell(ligne, c).value, str) and not v.startswith("="))
            bilan.ecarts.append((nom[:60], f"{avant[(ligne, colonne)]:g}".replace(".", ","), f"{calculee:g}".replace(".", ",")))
