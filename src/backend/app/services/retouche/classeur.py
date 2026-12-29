"""Reporter les différences d'un tableau dans un classeur existant.

Le modèle écrit un tableau par feuille, en-tête en ligne 1. Le moteur retrouve
ce tableau dans le classeur (où qu'il commence), puis reporte les valeurs
changées, les lignes et les colonnes ajoutées. Les formules d'origine restent ;
celles du modèle sont traduites vers les adresses du classeur.
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

from app.services.file_parser import _valeur_xlsx
from app.services.retouche.affichage import (
    cases_repetees,
    en_jours,
    est_une_heure,
    heure_affichee,
    lire_une_heure,
    masque_de_chiffres,
)
from app.services.retouche.annonce import montants
from app.services.retouche.calcul import valeurs_manquantes
from app.services.retouche.commun import (
    Bilan,
    Bloc,
    NonRetouchable,
    Permis,
    aligner,
    blocs,
    cle,
    passage_deplace,
    ressemblance,
    sans_marques,
)
from app.services.retouche.commun import mots as _mots
from app.services.retouche.ecriture_classeur import Ecriture, dependances
from app.services.retouche.formules import (
    AdresseInconnue,
    Decalage,
    adresses,
    transformer,
)
from app.services.retouche.recapitulatif import calculer_les_totaux
from app.services.retouche.tableau_rassemble import remettre_en_feuilles
from app.services.skills.formules_tableur import (
    FORMAT_EUROS_CENTIMES,
    en_fraction,
    formule_refusee,
    traduire_formule,
)
from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.styles import PatternFill
from openpyxl.utils import (
    column_index_from_string,
    get_column_letter,
    range_boundaries,
)
from openpyxl.worksheet.cell_range import MultiCellRange
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.worksheet.table import TableColumn

_FEUILLE_RE = re.compile(r"^(?:feuille|onglet)\s*(?:\d+\s*)?[:–-]\s*", re.IGNORECASE)
_NOMBRE_RE = re.compile(r"^(?P<signe>[-–+]?)\s*(?P<n>\d[\d\s\u00a0\u202f.,]*)\s*(?P<unite>€|euros?|%|[A-Za-zÀ-ÿ²³/]{0,8})$")
_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_DATE_ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T]00:00(?::00)?)?$")
_INSTANT_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?$")
#: « +33612345678 », collé : un numéro de téléphone, que son plus et son zéro distinguent d'un montant.
_TELEPHONE_COLLE_RE = re.compile(r"^\+\d{9,15}$")
_ANNEE_RE = re.compile(r"^(?:19|20)\d\d$")
_LIGNES_MAX, _COLONNES_MAX = 5000, 80
_TOTAL_RE = re.compile(r"^\W*(?:sous-?\s?)?total\b", re.IGNORECASE)
_RECAPITULATIF_RE = re.compile(r"\b(?:sous-total|total|remise|rabais|escompte|tva|ttc|net|acompte|solde|reste|cumul|résultat|marge|bénéfice|différence|écart)\b", re.IGNORECASE)


@dataclass(frozen=True)
class _Pose:
    """Une ligne du tableau, comme la mise en couleur les attend."""

    feuille: str
    ligne: int
    genre: str


@dataclass
class _Propose:
    nom: str
    grille: list[list[str]]
    #: Le tableau va de `debut` à `fin` dans la grille ; son en-tête est au rang `tete`.
    #: Le modèle recopie parfois la feuille entière : titre, lignes vides, notes et second tableau.
    debut: int = 0
    fin: int = 0
    tete: int = 0
    #: Deux listes côte à côte : `grille` n'a que les cases de l'une, `entiere` est la feuille recopiée.
    entiere: list[list[str]] | None = None

    def source(self) -> list[list[str]]:
        return self.grille if self.entiere is None else self.entiere


@dataclass
class _Zone:
    """Le tableau d'une feuille : sa ligne d'en-tête, ses lignes et ses colonnes."""

    feuille: Any
    propose: _Propose
    entete: int
    lignes: list[int]
    colonnes: list[int]
    #: rang dans le tableau proposé (0 = première ligne écrite) -> ligne ou colonne de la feuille
    lignes_de: dict[int, int] = field(default_factory=dict)
    colonnes_de: dict[int, int] = field(default_factory=dict)
    #: De combien de lignes les formules du modèle visent à côté (voir `_decalage`).
    decalage: int = 0
    #: La ressemblance des en-têtes, et si la ligne trouvée en est vraiment un.
    note: float = 0.0
    titree: bool = False
    neuves: set[int] = field(default_factory=set)
    #: Les mêmes lignes, dans un autre ordre.
    triee: bool = False
    #: Les lignes gardées, dont les valeurs s'effacent (« la même, vide »).
    a_vider: set[int] = field(default_factory=set)
    colonnes_neuves: set[int] = field(default_factory=set)
    #: Les catégories sont en colonnes, avec une unité par ligne.
    categories: set[int] = field(default_factory=set)
    #: Première et dernière colonne d'une liste posée à côté d'une autre : ses lignes bougent seules.
    bande: tuple[int, int] | None = None


def _formules_lisibles(lus: list[Bloc]) -> list[Bloc]:
    """`=ROUND(7,9*1,04,2)`, `=SOMME(B2:B6)` : la formule telle qu'Excel l'écrit dans le fichier. Une formule qu'il refuserait
    ne s'écrit pas : le classeur ne s'ouvrirait plus, ou afficherait 7 € pour 8,22 €."""
    for bloc in lus:
        for rang in bloc.lignes:
            for i, texte in enumerate(rang):
                nue = texte.strip()
                if nue.startswith("=") and len(nue) > 1 and (traduite := traduire_formule(nue)) != nue:
                    rang[i] = traduite
    return lus


def _proposes(contenu: str, connues: frozenset[str] = frozenset()) -> tuple[list[_Propose], list[tuple[str, str]]]:
    """Les tableaux proposés, et les textes seuls (titre, note) avec leur feuille.
    `connues` : les feuilles du classeur. « ## Novembre », puis « Recettes de novembre 2026 » : c'est Novembre."""
    lus: list[_Propose] = []
    seuls: list[tuple[str, str]] = []
    nom = annonce = ""
    titree = False
    for bloc in _formules_lisibles(blocs(contenu)):
        if bloc.genre == "titre":
            nom, annonce = _FEUILLE_RE.sub("", sans_marques(bloc.texte)).strip(), ""
            titree = nom.casefold() in connues
        elif bloc.genre == "texte":
            annonce = _FEUILLE_RE.sub("", sans_marques(bloc.texte)).strip()
            seuls.append((nom, sans_marques(bloc.texte)))
        if bloc.genre != "tableau":
            continue
        if annonce and (annonce.casefold() in connues or not titree) and len(annonce) <= 31 and not annonce.endswith((".", ":")) and not annonce.startswith("["):
            nom = annonce  # « Tarifs », seul sur sa ligne au-dessus du second tableau.
        annonce, titree = "", False
        largeur = max(len(x) for x in bloc.lignes)
        grille = [[*x, *[""] * (largeur - len(x))] for x in bloc.lignes]
        debut = 0
        # Le modèle ouvre parfois son tableau Markdown juste après le total placé au-dessus des titres.
        # Ce total isolé appartient aux mêmes colonnes, même si sa valeur a changé.
        if lus and (haut := lus[-1]).nom == nom and haut.debut + 1 == haut.fin == len(haut.grille) and (
                len(haut.grille[-1]) == largeur and _TOTAL_RE.match(_nom_de_la_ligne(haut.grille[-1]))):
            debut = lus.pop().debut
            haut.grille.extend(grille)
            grille = haut.grille
        remplies = [[x for x in ligne if x.strip()] for ligne in grille]
        while debut < len(grille):
            fin = next((r for r in range(debut, len(grille)) if not remplies[r]), len(grille))
            if largeur > 1 and all(len(x) == 1 for x in remplies[debut:fin]):
                seuls += [(nom, x[0]) for x in remplies[debut:fin]]
            elif fin > debut:
                lus.append(_Propose(nom, grille, debut, fin, debut))
            debut = fin + 1
    return lus, seuls


def _affiche(valeur: Any, format_: str = "") -> str:
    """Une valeur telle que le modèle l'a lue, sans son unité."""
    if valeur is None:
        return ""
    if isinstance(valeur, bool):
        return "VRAI" if valeur else "FAUX"
    if isinstance(valeur, datetime | date):
        return f"{valeur:%d/%m/%Y}"
    heure: str | None = heure_affichee(valeur)
    if heure is not None:
        return heure
    masque: str | None = masque_de_chiffres(valeur, format_)
    if masque is not None and lire_un_nombre(masque) is None:
        return masque
    if isinstance(valeur, int | float):
        nombre = valeur * 100 if "%" in format_ else valeur
        return f"{round(float(nombre), 4):g}" if abs(nombre) < 1e6 else f"{round(float(nombre), 2):.2f}".rstrip("0").rstrip(".")
    texte: str = cle(str(valeur))
    return texte


def _montre(valeur: Any, format_: str = "") -> str:
    """Une valeur telle que la personne la lira : « 14 751,60 € », pas « 14751.6 »."""
    if isinstance(valeur, int | float) and not isinstance(valeur, bool) and "%" not in format_:
        if "€" in format_:
            ecrit = f"{valeur:,.2f}" if float(valeur) != int(valeur) else f"{int(valeur):,}"
            return ecrit.replace(",", "\u202f").replace(".", ",") + " €"
        if est_une_heure(format_):
            return heure_affichee(timedelta(days=float(valeur))) or ""
        return _affiche(valeur, format_).replace(".", ",")
    return valeur.strip() if isinstance(valeur, str) else _affiche(valeur, format_)


def _meme_calcul_decale(neuve: str, sienne: str) -> bool:
    """Les deux formules ne diffèrent que d'un même nombre de lignes, partout."""
    rangs = re.compile(r"(?<![A-Za-z])(\$?[A-Z]{1,3}\$?)(\d+)(?!\d)")
    if rangs.sub(r"\1#", neuve) != rangs.sub(r"\1#", sienne):
        return False
    return len({int(a[2]) - int(b[2]) for a, b in zip(rangs.finditer(neuve), rangs.finditer(sienne), strict=True)}) == 1


def _dit(valeur: Any, format_: str) -> str:
    """La même, avec son signe : « 33,48 % » dans une phrase."""
    montre = _montre(round(valeur, 4) if isinstance(valeur, float) and "%" in format_ else valeur, format_)
    return montre.replace(".", ",") + " %" if "%" in format_ and isinstance(valeur, int | float) else montre


def lire_un_nombre(texte: str) -> float | None:
    """« 1 240,50 € » -> 1240.5 ; « 12 % » -> 12 ; « EC-03 » -> None."""
    trouve = _NOMBRE_RE.match(sans_marques(texte).strip())
    if not trouve or (trouve["unite"] and re.search(r"[A-Za-zÀ-ÿ]", trouve["unite"]) and not trouve["unite"].startswith("euro")):
        return None
    ecrit = re.sub(r"[\u00a0\u202f]", " ", trouve["n"]).strip()
    if re.match(r"0\d", ecrit) or (" " in ecrit and not re.fullmatch(r"\d{1,3}(?: \d{3})+(?:[.,]\d+)?", ecrit)):
        return None  # Un numéro de téléphone, un code : pas un montant.
    n = ecrit.replace(" ", "")
    if "," in n and "." in n:
        n = n.replace("." if n.rfind(",") > n.rfind(".") else ",", "")
    elif n.count(",") > 1 or n.count(".") > 1:
        n = n.replace(",", "").replace(".", "")
    try:
        valeur = float(n.replace(",", "."))
    except ValueError:
        return None
    return -valeur if trouve["signe"] in ("-", "–") else valeur


def _sans_unite(entete: str) -> str:
    return re.sub(r"\s*\((?:€|euros?|%|h|jours?|kg|HT|TTC)[^)]*\)\s*$", "", cle(entete), flags=re.IGNORECASE).casefold()


def _note_d_entete(a: str, b: str) -> float:
    note: float = ressemblance(_sans_unite(a), _sans_unite(b))
    return note


class _Copie:
    def __init__(self, chemin: Path, permis: Permis) -> None:
        self.chemin = chemin
        self.classeur = load_workbook(chemin)
        #: Ce que contenait chaque case, et son style : seules celles qui changent seront réécrites.
        #: La case elle-même est gardée : une case effacée rendrait son numéro à une autre.
        self.origine = {id(c): (c.value, tuple(c._style or ()), c) for f in self.classeur.worksheets for c in f._cells.values()}
        self.titres = [f.title for f in self.classeur.worksheets]
        self.calques: list[tuple[Any, list[list[str]]]] = []
        #: Les cases couvertes par une fusion sur une ligne : le modèle y lit le texte de la première.
        self.couvertes = {f.title: cases_repetees([str(x) for x in f.merged_cells.ranges], partial(_contenu, f))
                          for f in self.classeur.worksheets}
        self.defusionnees: list[list[Any]] = []
        self.mots_ecrits: list[Any] = []
        self.porteuses = {id(self.classeur[titre].cell(*porteuse)) for titre, lues in self.couvertes.items() for porteuse in lues.values()}
        self.decalages: list[Decalage] = []
        #: Formules dont l'adresse a bougé ou rétréci, et cases dont la colonne ou la ligne change de taille.
        self.a_recalculer: dict[int, Any] = {}
        self.a_elargir: dict[int, Any] = {}
        self.hauteurs: dict[int, tuple[Any, float]] = {}
        self.regles = {id(r) for f in self.classeur.worksheets for x in f.conditional_formatting for r in x.rules}
        self.calcule = load_workbook(chemin, data_only=True)
        for (feuille, ligne, colonne), valeur in valeurs_manquantes(chemin).items():
            self.calcule[feuille].cell(ligne, colonne).value = valeur
        #: Ce que montrait chaque formule à l'ouverture du fichier.
        self.montrees = {i: _affiche(self.calcule[c.parent.title].cell(c.row, c.column).value, c.number_format or "")
                         for i, (v, _, c) in self.origine.items() if _texte_de_formule(v)}
        self.permis = permis
        #: Les nombres de la demande : ceux-là s'écrivent, même tout près de l'ancienne valeur.
        self.dictes = {n for x in re.findall(r"\d[\d\s\u00a0\u202f]*(?:[.,]\d+)?", permis.message) if (n := lire_un_nombre(x.strip())) is not None}
        self.bilan = Bilan()
        #: Cases d'une ligne ajoutée qui suivent la formule du dessus, et ce que le modèle y écrivait.
        self.imitees: dict[int, tuple[Any, str, str]] = {}
        #: Les feuilles qui restent à créer, les formules qui les attendent, et leurs tableaux une fois écrits.
        self.noms_a_creer: set[str] = set()
        self.a_finir: list[tuple[_Zone, Any, str]] = []
        self.zones_neuves: list[_Zone] = []
        #: Un nombre devenu formule (« =B6*0.9 ») : son résultat se dira une fois calculé.
        self.devenues: list[tuple[str, str, Any]] = []
        #: Ce que chaque case montrait avant la retouche ; elle peut changer de place.
        self.avant: dict[int, str] = {}
        #: Combien de ses formules étaient déjà en erreur.
        self.erreurs = 0
        #: Les cases en erreur au dernier compte (`_en_erreur`).
        self.fautives: list[Any] = []
        #: Formules qui lisaient une ligne ou une colonne retirée.
        self.orphelines: dict[int, Any] = {}

    # -- lire

    def _texte(self, feuille: Any, ligne: int, colonne: int) -> str:
        if not self.decalages:
            ligne, colonne = self.couvertes[feuille.title].get((ligne, colonne), (ligne, colonne))
        cellule = self.calcule[feuille.title].cell(ligne, colonne)
        return _affiche(cellule.value, cellule.number_format or "")

    def _zone(self, propose: _Propose) -> _Zone:
        meilleure: tuple[float, Any, int, dict[int, int], int, float] | None = None

        def trous(tete: int) -> float:
            """« | Réalisé | | Prévu | » au-dessus de « Poste | 2025 | 2026 | 2027 » : une ligne de groupes,
            pas un en-tête. La part des colonnes remplies dessous qu'elle laisse sans titre."""
            utiles = [b for b in range(len(propose.grille[tete])) if any(x[b].strip() for x in propose.grille[tete + 1:propose.fin])]
            return sum(not propose.grille[tete][b].strip() for b in utiles) / len(utiles) if utiles else 0.0

        tetes = [r for r in range(propose.debut, min(propose.fin, propose.debut + 8))
                 if sum(bool(t.strip()) for t in propose.grille[r]) >= min(2, len(propose.grille[r]))]
        creux = {tete: trous(tete) for tete in tetes}
        for feuille in self.classeur.worksheets:
            for ligne in range(1, min(feuille.max_row, 200) + 1):
                textes = {c: self._texte(feuille, ligne, c) for c in range(1, min(feuille.max_column, _COLONNES_MAX) + 1)}
                pleines = [c for c, t in textes.items() if t]
                if len(pleines) < 2 and len(propose.grille[0]) > 1:
                    continue
                if len(pleines) > 1 and len({textes[c] for c in pleines}) == 1:
                    continue  # « Eau chaude », fusionné sur toute la largeur, se lit six fois : le nom d'un lot, pas un en-tête.
                couvertes = sum((ligne, c) in self.couvertes[feuille.title] for c in pleines)
                for tete in tetes:
                    titres_ecrits = [_valeur_lue(t) if _DATE_ISO_RE.match(t.strip()) else t for t in propose.grille[tete]]
                    lus = [textes[c] for c in pleines]
                    couples = aligner(lus, titres_ecrits, _sans_unite, _note_d_entete)
                    if len(lus) == len(titres_ecrits) and lus != titres_ecrits:
                        places = {_sans_unite(t): a for a, t in enumerate(lus)}
                        dits = list(map(_sans_unite, titres_ecrits))
                        if len(places) == len(lus) and set(places) == set(dits):
                            couples = [(places[t], b) for b, t in enumerate(dits)]
                    couples = [(a, b) for a, b in couples if propose.grille[tete][b].strip()]
                    note = 2 * len(couples) / (len(pleines) + sum(bool(t.strip()) for t in propose.grille[tete]))
                    note += 0.05 if cle(propose.nom).casefold() == cle(feuille.title).casefold() else 0
                    # « Semaine 1 | Semaine 2 » au-dessus des douze jours : l'en-tête est la ligne la plus remplie.
                    note += 0.01 * min(len(couples), 20)
                    # « Total | 264 | 2 714,90 € » se recopie mot pour mot, un en-tête à qui on ajoute une colonne, non.
                    note -= 0.3 * sum(lire_un_nombre(textes[c]) is not None and not _ANNEE_RE.match(textes[c]) for c in pleines) / len(pleines)
                    # Les titres répétés à l'identique se départagent par leur position dans la feuille recopiée.
                    # Un bandeau fusionné au-dessus ne porte pas autant de titres que de cases.
                    choix = note - 0.3 * creux[tete] - 0.1 * couvertes / max(1, len(pleines))
                    if propose.debut and ligne == tete + 1:
                        choix += 0.001
                    if len(couples) >= max(1, len(pleines) / 2) and (meilleure is None or choix > meilleure[0] + 1e-9):
                        meilleure = (choix, feuille, ligne, {b: pleines[a] for a, b in couples}, tete, note)
        if meilleure is None or meilleure[5] < 0.5:
            raise NonRetouchable("tableau introuvable dans le classeur")
        _, feuille, entete, colonnes_de, propose.tete, note = meilleure
        titres_lus = [_sans_unite(self._texte(feuille, entete, c)) for c in range(1, feuille.max_column + 1) if self._texte(feuille, entete, c)]
        titres_dits = [_sans_unite(x) for x in propose.grille[propose.tete] if x.strip()]
        if (len(titres_lus) == len(titres_dits) and passage_deplace(titres_lus, titres_dits)
                and (len(set(titres_lus)) != len(titres_lus) or set(titres_lus) != set(titres_dits))):
            raise NonRetouchable("ordre des colonnes ambigu", 1.0)
        if len(ecarts := {c - b for b, c in colonnes_de.items()}) == 1:
            # « Taux de TVA | 20 % » dans la ligne d'en-tête : un nombre qui change garde sa colonne.
            place = ecarts.pop()
            # Autant de titres des deux côtés : « Seuil », devenu « Stock minimum », est la même colonne.
            autant = sum(bool(t.strip()) for t in propose.grille[propose.tete]) == sum(
                bool(self._texte(feuille, entete, c)) for c in range(1, feuille.max_column + 1))
            for b, titre in enumerate(propose.grille[propose.tete]):
                if b in colonnes_de or not 0 < b + place <= feuille.max_column:
                    continue
                en_tete = feuille.cell(entete, b + place).value
                if (autant or isinstance(en_tete, int | float)) and en_tete not in (None, "") if titre.strip() else en_tete in (None, ""):
                    colonnes_de[b] = b + place  # Une colonne sans titre se recopie aussi.
        colonnes = [c for c in range(1, feuille.max_column + 1) if self._texte(feuille, entete, c)]
        lignes = []
        for ligne in range(entete + 1, feuille.max_row + 1):
            if not any(self._remplie(feuille, ligne, c) for c in colonnes):
                break
            lignes.append(ligne)
            if len(lignes) > _LIGNES_MAX:
                raise NonRetouchable("tableau trop long")
        titres = [x for c in colonnes_de.values() if (x := feuille.cell(entete, c).value) not in (None, "")]
        if sum(isinstance(t, datetime) for t in titres) >= 3:  # « Équipe | lun. 04 | mar. 05… » : un planning.
            titres = [str(t) for t in titres]
        return _Zone(
            feuille, propose, entete, lignes, colonnes,
            {r: entete - propose.tete + r for r in range(propose.debut, propose.tete + 1) if entete - propose.tete + r > 0},
            dict(sorted(colonnes_de.items())), note=note,
            titree=sum(isinstance(t, str) and not t.startswith("=") for t in titres) >= max(2, 0.6 * len(titres)))

    def _zones_du_groupe(self, groupe: list[_Propose]) -> list[_Zone]:
        """Les tableaux d'une même feuille recopiée. Un bloc sans en-tête à lui (les totaux
        sous une ligne vide, les lots séparés) suit les colonnes du tableau qui le précède."""
        trouvees: list[tuple[_Propose, _Zone | None]] = []
        for propose in groupe:
            try:
                trouvees.append((propose, self._zone(propose)))
            except NonRetouchable:
                trouvees.append((propose, None))
        titrees = [z for _, z in trouvees if z is not None and z.titree]
        if not titrees:
            return [z for _, z in trouvees if z is not None][:1] if len(groupe) == 1 else []
        # Une feuille recopiée vient d'une seule feuille : celle du tableau le mieux reconnu.
        meilleure = max(titrees, key=lambda z: z.note)
        zones: list[_Zone] = []
        for propose, zone in trouvees:
            if zone is not None and zone.titree and (zone is meilleure or (
                    zone.feuille is meilleure.feuille and zone.note >= 0.85)) and not any(z.feuille is zone.feuille and z.entete == zone.entete for z in zones):
                zones.append(zone)
            elif zones:
                zones[-1].propose.fin = propose.fin
        return [liste for zone in zones for liste in self._listes_cote_a_cote(zone)]

    def _listes_cote_a_cote(self, zone: _Zone) -> list[_Zone]:
        """« Ce qu'on me doit », une colonne vide, « Ce que je dois » : deux listes, chacune avec ses lignes et son total.

        Lues comme un seul tableau, une ligne ajoutée à l'une s'écrivait par-dessus l'autre, et la surface d'une fiche de débit passait de
        11,5 à 17 m². Mais un tableau aéré par une colonne vide, où chaque ligne est une personne des deux côtés, reste d'un seul tenant."""
        feuille, tete, colonnes = zone.feuille, zone.entete, zone.colonnes
        if len(colonnes) < 4 or any(m.min_col != m.max_col and m.max_row > tete for m in feuille.merged_cells.ranges):
            return [zone]
        bas = min(feuille.max_row, tete + _LIGNES_MAX)
        blocs: list[list[int]] = [[]]
        for c in range(colonnes[0], colonnes[-1] + 1):
            if any(self._remplie(feuille, x, c) for x in range(tete, bas + 1)):
                blocs[-1].append(c)
            elif blocs[-1]:
                blocs.append([])
        places = [{b: c for b, c in zone.colonnes_de.items() if c in bloc} for bloc in blocs]
        if len(blocs) < 2 or any(len(x) < 2 or not set(x) <= set(colonnes) for x in blocs) or not all(places):
            return [zone]
        for bloc in blocs:
            autres = {c for x in blocs if x is not bloc for c in x}
            if any(a.feuille is None and not a.fixe and a.ligne == a.ligne_fin == x and a.colonne in autres
                   for x in range(tete + 1, bas + 1) for c in bloc for a in adresses(_texte_de_formule(feuille.cell(x, c).value))):
                return [zone]  # « Reste » calculé avec l'autre moitié : c'est la même ligne.
        if not self._chacune_sa_liste(zone, blocs, places, bas):
            return [zone]
        listes = []
        for bloc, miennes in zip(blocs, places, strict=True):
            grille = [[x if b in miennes else "" for b, x in enumerate(rang)] for rang in zone.propose.grille]
            propose = _Propose(zone.propose.nom, grille, zone.propose.debut, zone.propose.fin, zone.propose.tete, zone.propose.grille)
            lignes = []
            for x in range(tete + 1, bas + 1):
                if not any(self._remplie(feuille, x, c) for c in bloc):
                    break
                lignes.append(x)
            listes.append(_Zone(feuille, propose, tete, lignes, bloc, dict(zone.lignes_de), miennes, note=zone.note, titree=True, bande=(bloc[0], bloc[-1])))
        # Une colonne neuve, sans place dans le classeur, revient à la liste qu'elle prolonge.
        for b in [b for b, x in enumerate(zone.propose.grille[zone.propose.tete]) if x.strip() and b not in zone.colonnes_de]:
            hote = max(listes, key=lambda z: max((k for k in z.colonnes_de if k < b), default=-1))
            for rang, entiere in zip(hote.propose.grille, zone.propose.grille, strict=True):
                rang[b] = entiere[b]
        return listes

    def _chacune_sa_liste(self, zone: _Zone, blocs: list[list[int]], places: list[dict[int, int]], bas: int) -> bool:
        """La preuve que ces moitiés ne parlent pas des mêmes lignes : deux totaux calculés à deux hauteurs, ou une moitié que le modèle a fait
        glisser sans l'autre. Les mêmes titres des deux côtés n'en sont pas une : un planning a ses heures du matin et du soir sur la ligne du jour."""
        feuille, tete = zone.feuille, zone.entete

        def noms(bloc: list[int]) -> dict[int, str]:
            return {x: v for x in range(tete + 1, bas + 1) if isinstance(v := feuille.cell(x, bloc[0]).value, str) and not v.startswith("=")}

        def total(x: int, bloc: list[int]) -> bool:
            return any(a.feuille is None and a.ligne < a.ligne_fin < x and a.colonne in bloc for c in bloc for a in adresses(_texte_de_formule(feuille.cell(x, c).value)))

        lus = [noms(x) for x in blocs]
        totaux = [frozenset(x for x, v in lu.items() if _RECAPITULATIF_RE.search(v) and total(x, bloc)) for lu, bloc in zip(lus, blocs, strict=True)]
        if all(totaux) and len(set(totaux)) > 1:
            return True
        # De combien chaque nom a bougé entre le fichier et le texte du modèle ; un nom écrit deux fois ne prouve rien.
        glisses = []
        for lu, miennes in zip(lus, places, strict=True):
            b = min(miennes)
            ecrits = Counter(cle(x[b]).casefold() for x in zone.propose.grille)
            connus = Counter(cle(v).casefold() for v in lu.values())
            uniques = {n: x for x, v in lu.items() if connus[n := cle(v).casefold()] == 1}
            glisses.append({x: r - x for r, rang in enumerate(zone.propose.grille) if (x := uniques.get(n := cle(rang[b]).casefold())) is not None and ecrits[n] == 1})
        return any(a[x] != b[x] for r, a in enumerate(glisses) for b in glisses[r + 1:] for x in a.keys() & b.keys())

    def _dessous(self, zone: _Zone, zones: list[_Zone]) -> list[int]:
        """Toutes les lignes écrites sous l'en-tête, jusqu'au tableau suivant."""
        fin = min((z.entete for z in zones if z.feuille is zone.feuille and z.entete > zone.entete), default=zone.feuille.max_row + 1)
        colonnes = zone.colonnes if zone.bande else range(1, min(zone.feuille.max_column, _COLONNES_MAX) + 1)
        return [ligne for ligne in range(zone.entete + 1, min(fin, zone.entete + _LIGNES_MAX))
                if any(self._remplie(zone.feuille, ligne, c) for c in colonnes)]

    @staticmethod
    def _remplie(feuille: Any, ligne: int, colonne: int) -> bool:
        return feuille.cell(ligne, colonne).value not in (None, "")

    def _part_retrouvee(self, zone: _Zone, zones: list[_Zone]) -> float:
        avant = (dict(zone.lignes_de), list(zone.lignes))
        part = self._rapprocher_les_lignes(zone, zones)
        zone.lignes_de, zone.lignes = avant
        # Un récapitulatif n'a pas toutes les colonnes de la feuille qu'il résume.
        return min(part, len(zone.colonnes_de) / len(zone.colonnes)) if zone.colonnes else 0.0

    def _rapprocher_les_lignes(self, zone: _Zone, zones: list[_Zone]) -> float:
        reperes = sorted(zone.colonnes_de)
        contigues = len(zone.lignes)
        dessous = self._dessous(zone, zones)
        calculees = {b for b in reperes for ligne in dessous
                     if str(zone.feuille.cell(ligne, zone.colonnes_de[b]).value or "").startswith("=")}

        def reconnue(textes: list[str]) -> str:
            """Dans une colonne calculée, le modèle écrit une formule ou son résultat : c'est la même ligne."""
            return "\u0001".join("=" if b in calculees and _est_un_resultat(x) else x
                                 for b, x in zip(reperes, textes, strict=True)).casefold()

        def ancienne(ligne: int) -> list[str]:
            # « 1 500 € » tapé en toutes lettres se lit comme la proposition, qui le rend tel quel.
            return [_valeur_lue(self._texte(zone.feuille, ligne, zone.colonnes_de[b])) for b in reperes]

        def nouvelle(rang: list[str]) -> list[str]:
            return [_valeur_lue(rang[b]) for b in reperes]

        def nom(textes: list[str]) -> str:
            """Le premier texte nomme la ligne : « Sous-total Lot 1 » même s'il est en colonne B."""
            return next((x for x in textes if x and not x.startswith("=") and lire_un_nombre(x) is None), textes[0]).casefold()

        def score(a: list[str], b: list[str]) -> float:
            utiles = [(x, y) for x, y in zip(a, b, strict=True) if x and y and not y.startswith("=")]
            part = sum(x.casefold() == y.casefold() for x, y in utiles) / len(utiles) if utiles else 0.0
            un, autre = nom(a), nom(b)
            if un and un == autre:
                return 0.8 + 0.2 * part  # Le même nom, la même ligne ; à égalité, celle dont le reste concorde.
            proche = ressemblance(un, autre) if un and autre and lire_un_nombre(un) is None and lire_un_nombre(autre) is None else 0.0
            return max(min(0.79, proche), 0.9 * part if len(utiles) >= 2 else 0.0)

        debut = zone.propose.tete + 1
        vieilles, neuves = [ancienne(x) for x in dessous], [nouvelle(x) for x in zone.propose.grille[debut:zone.propose.fin]]
        paires = [(a, b) for a, b in aligner(vieilles, neuves, reconnue, score) if any(neuves[b])]
        # Entre deux lignes retrouvées, autant d'anciennes que de nouvelles, et une valeur
        # commune : la même ligne, renommée (« Remise 5,5 % » devenue « Rabais 5,5 % »).
        def a_la_meme_place(ancienne: list[str], nouvelle: list[str]) -> bool:
            """« 5 quai Bessières », seul sous le nom du client, laisse sa place à l'adresse du suivant : elle restait dessous, sur le devis d'un autre."""
            pleines = [[c for c, x in enumerate(y) if x] for y in (ancienne, nouvelle)]
            return pleines[0] == pleines[1] and (self.permis.autre or (len(pleines[0]) == 1 and lire_un_nombre(ancienne[pleines[0][0]]) is None))

        bornes = [(-1, -1), *paires, (len(vieilles), len(neuves))]
        for (a0, b0), (a1, b1) in zip(bornes, bornes[1:], strict=False):
            if a1 - a0 == b1 - b0:
                paires += [(a, b) for a, b in zip(range(a0 + 1, a1), range(b0 + 1, b1), strict=True)
                           if {x.casefold() for x in vieilles[a] if x} & {x.casefold() for x in neuves[b] if x} or a_la_meme_place(vieilles[a], neuves[b])]
        # « Trie du plus gros au plus petit » : les mêmes lignes dans un autre ordre. Chaque place reçoit
        # les valeurs de la ligne qui y vient, et les formules, qui lisent leur ligne, ne bougent pas.
        prises, posees = {a for a, _ in paires}, {b for _, b in paires}
        seules = sorted(a for a in range(len(vieilles)) if a not in prises and any(vieilles[a]))
        voulues = sorted(b for b in range(len(neuves)) if b not in posees and any(neuves[b]))
        def nommee(x: list[str]) -> str:
            return nom(x) + x[0].casefold()

        # Une ligne nommée des deux côtés a changé de place ; les autres sont retirées, ou neuves.
        communs = Counter(nommee(vieilles[a]) for a in seules) & Counter(nommee(neuves[b]) for b in voulues)
        reste = [Counter(communs), Counter(communs)]
        seules = [a for a in seules if reste[0][nommee(vieilles[a])] > 0 and not reste[0].subtract([nommee(vieilles[a])])]
        voulues = [b for b in voulues if reste[1][nommee(neuves[b])] > 0 and not reste[1].subtract([nommee(neuves[b])])]
        if seules and all(communs):
            zone.triee = True
            en_jeu, a_poser = set(seules), set(voulues)
            while suivantes := [(a, b) for a, b in paires if a not in en_jeu and (
                    min(en_jeu) < a < max(en_jeu) or min(a_poser) < b < max(a_poser) or (a < min(en_jeu)) != (b < min(a_poser)))]:
                en_jeu |= {a for a, _ in suivantes}
                a_poser |= {b for _, b in suivantes}
            paires = [(a, b) for a, b in paires if a not in en_jeu]
            paires += zip(sorted(en_jeu), sorted(a_poser), strict=True)
        for a, b in paires:
            zone.lignes_de[b + debut] = dessous[a]
        if self.permis.vide:
            # Entre deux lignes retrouvées, le modèle n'a mis que des lignes vides : celles d'avant se vident.
            bornes = [(-1, -1), *sorted(paires), (len(vieilles), len(neuves))]
            for (a0, b0), (a1, b1) in zip(bornes, bornes[1:], strict=False):
                if a1 - a0 > 1 and b1 < len(neuves) and not any(x for y in neuves[b0 + 1:b1] for x in y):
                    zone.a_vider |= {dessous[a] for a in range(a0 + 1, a1)}
        # Ce qui suit la dernière ligne retrouvée (une note, un autre bloc) n'est pas de ce tableau.
        derniere = max([*(dessous[a] for a, _ in paires), *zone.lignes[:contigues]], default=zone.entete)
        zone.lignes = [x for x in dessous if x <= derniere]
        return (len(paires) + len(zone.a_vider)) / len(zone.lignes) if zone.lignes else 1.0

    # -- reporter

    def reporter(self, contenu: str) -> Bilan:
        proposes, seuls = _proposes(contenu, frozenset(f.title.casefold() for f in self.classeur.worksheets))
        if not proposes:
            raise NonRetouchable("aucun tableau proposé")
        zones, a_creer = self._placer(proposes)
        for zone in zones:
            self.avant |= {id(zone.feuille.cell(x, c)): self._texte(zone.feuille, x, c) for x in [zone.entete, *zone.lignes] for c in zone.colonnes}
        self.erreurs = self._en_erreur()
        self.noms_a_creer = {g[0].nom.casefold() for g in a_creer}
        for nom, texte in seuls:
            if nom.casefold() not in self.noms_a_creer:  # Le titre d'une feuille à créer n'en corrige aucune autre.
                self._texte_seul(nom, texte)
        for zone in zones:
            self._ajouter_les_colonnes(zone, zones)
            self._ajouter_les_lignes(zone, zones)
        for zone in zones:
            zone.decalage = _decalage(zone.propose)
        for zone in zones:
            deja = len(self.bilan.modifies)
            self._remplir(zone, zones)
            if zone.triee and len(self.bilan.modifies) > deja:
                self.bilan.modifies[deja:] = [(f"ordre des lignes de « {zone.feuille.title} »", "nouvel ordre")]
        for zone in zones:
            self._retirer(zone, zones)
        for groupe in a_creer:
            self._feuille_neuve(groupe, zones)
        self.noms_a_creer = set()
        for zone, cellule, propose in self.a_finir:  # « ='Janvier 2027'!C6 » : la feuille existe maintenant.
            self._ecrire_la_formule(zone, [*zones, *self.zones_neuves], cellule, propose)
        for grille, feuille in dict((id(z.propose.source()), (z.propose.source(), z.feuille)) for z in zones).values():
            self._calquer(feuille, grille, [z for z in zones if z.propose.source() is grille], zones)
        for feuille, grille in self.calques:
            self._calquer(feuille, grille, [], zones)
        for case in self.mots_ecrits:
            self._couleur_de_la_valeur(case)
        for zone in zones:
            for rang in zone.neuves:
                suite = [zone.feuille.cell(zone.lignes_de[rang], c) for c in list(zone.colonnes_de.values())[1:]]
                if len({_fond(c) for c in suite}) > 1:  # Des couleurs par case, reprises de la ligne du dessus : une case vide n'en a pas.
                    for case in suite:
                        if case.value in (None, "") and not isinstance(case, MergedCell) and _fond(case):
                            case.fill = PatternFill()
        self._refusionner()
        self._nommer_les_colonnes()
        self._accorder_les_calculs(zones)
        for zone in zones:
            for rang in zone.neuves:
                for colonne in zone.colonnes_de.values():
                    self._loger(zone.feuille.cell(zone.lignes_de[rang], colonne))
        self._mettre_en_valeur(contenu, zones)
        return self.bilan

    def _nommer_les_colonnes(self) -> None:
        """Le titre d'une colonne et son nom dans le tableau vont ensemble, sinon Excel dit le fichier abîmé."""
        for feuille in self.classeur.worksheets:
            for tableau in feuille.tables.values():
                if tableau.headerRowCount == 0:
                    continue
                c1, l1, _, _ = range_boundaries(tableau.ref)
                for rang, colonne in enumerate(tableau.tableColumns):
                    titre = str(feuille.cell(l1, c1 + rang).value or colonne.name)
                    if titre == colonne.name or colonne.name == titre.replace("\n", "_x000a_"):
                        continue
                    for case in [c for f in self.classeur.worksheets for c in f._cells.values() if "[" in _texte_de_formule(c.value)]:
                        if isinstance(case.value, str):
                            case.value = case.value.replace(f"[{colonne.name}]", f"[{titre}]").replace(f"[@{colonne.name}]", f"[@{titre}]")
                    colonne.name = titre

    def _placer(self, proposes: list[_Propose]) -> tuple[list[_Zone], list[list[_Propose]]]:
        """Chaque tableau proposé dans le classeur, et les feuilles qui n'y sont pas encore."""
        groupes: dict[int, list[_Propose]] = {}
        for propose in proposes:
            groupes.setdefault(id(propose.grille), []).append(propose)
        connues = {f.title.casefold() for f in self.classeur.worksheets}
        zones: list[_Zone] = []
        a_creer: list[list[_Propose]] = []
        for groupe in groupes.values():
            trouvees = self._zones_du_groupe(groupe)
            nom = groupe[0].nom.casefold()
            deja = any(z.feuille is t.feuille and z.entete == t.entete for t in trouvees for z in zones)
            # Un nom que le classeur n'a pas, et des lignes qu'il n'a pas non plus : une feuille nouvelle.
            if nom and nom not in connues and (zones or len(groupes) > 1 or self.permis.feuille) and (
                    not trouvees or deja or max(self._part_retrouvee(z, trouvees) for z in trouvees) < (0.8 if self.permis.feuille else 0.5)):
                a_creer.append(groupe)
                continue
            if not trouvees:
                if (feuille := self._feuille_calquee(groupe[0].grille, zones)) is None:
                    raise NonRetouchable("tableau introuvable dans le classeur")
                self.calques.append((feuille, groupe[0].grille))
                continue
            if deja:
                raise NonRetouchable("deux tableaux pour un seul du classeur")
            zones += trouvees
        if not zones and not self.permis.feuille and not self.calques:
            raise NonRetouchable("tableau introuvable dans le classeur")
        for zone in zones:
            retrouvees = self._rapprocher_les_lignes(zone, zones)
            if retrouvees < 0.5:
                raise NonRetouchable("lignes trop différentes de l'original", retrouvees)
        return zones, a_creer

    # -- hors des tableaux : « Client | M. Bérard », « Taux horaire | 24,50 € », une fiche sans en-tête

    def _rangees(self, feuille: Any, sauf: set[int]) -> list[tuple[int, list[tuple[int, str]]]]:
        """Les lignes écrites d'une feuille, chacune avec ses cases remplies."""
        lues = []
        for ligne in range(1, min(feuille.max_row, _LIGNES_MAX) + 1):
            if ligne in sauf:
                continue
            cases = [(c, t) for c in range(1, min(feuille.max_column, _COLONNES_MAX) + 1) if (t := self._montree(feuille.cell(ligne, c)))]
            if cases:
                lues.append((ligne, cases))
        return lues

    def _montree(self, cellule: Any) -> str:
        """Ce que la case montrait avant la retouche, même si elle a changé de place depuis."""
        if isinstance(cellule, MergedCell) or cellule.value in (None, ""):
            return ""
        if _texte_de_formule(cellule.value):
            return self.montrees.get(id(cellule), "")
        return _affiche(cellule.value, cellule.number_format or "")

    def _feuille_calquee(self, grille: list[list[str]], zones: list[_Zone]) -> Any:
        """La feuille que ce texte recopie presque ligne à ligne, quand aucun tableau n'y est reconnu."""
        proposees = {cle(" ".join(_valeur_lue(x) for x in y if x.strip())).casefold() for y in grille if any(x.strip() for x in y)}
        nommees = {_valeur_lue(next(x for x in y if x.strip())).casefold() for y in grille if any(x.strip() for x in y)}
        meilleure: tuple[float, Any] = (0.0, None)
        for feuille in self.classeur.worksheets:
            rangees = [cases for _, cases in self._rangees(feuille, set())]
            lues = {cle(" ".join(t for _, t in cases)).casefold() for cases in rangees}
            noms = {cases[0][1].casefold() for cases in rangees if len(cases) > 1}
            # « Vidange | 0,8 | =F8*G8 » : la ligne se reconnaît à son nom quand le modèle y écrit une formule.
            part = max(len(lues & proposees) / max(1, len(lues)), 0.9 * len(noms & nommees) / len(noms) if len(noms) >= 3 else 0.0)
            if lues and not any(z.feuille is feuille for z in zones) and part > meilleure[0]:
                meilleure = (part, feuille)
        return meilleure[1] if meilleure[0] >= 0.5 else None

    def _calquer(self, feuille: Any, grille: list[list[str]], tableaux: list[_Zone], zones: list[_Zone]) -> None:
        """Les cases d'une feuille recopiée qui ne sont dans aucun de ses tableaux."""
        prises = {x for z in tableaux for x in [z.entete, *(y for r, y in z.lignes_de.items() if r > z.propose.tete)]}
        connus = {r for z in tableaux for r in [z.propose.tete, *(r for r in z.lignes_de if r > z.propose.tete)]}
        anciennes = self._rangees(feuille, prises)
        nouvelles = [[(b, x.strip()) for b, x in enumerate(ligne) if x.strip()] for r, ligne in enumerate(grille) if r not in connus]
        nouvelles = [x for x in nouvelles if x]

        def ecrit(cases: list[tuple[int, str]], lues: bool) -> str:
            dit: str = cle(" ".join(t if lues else _valeur_lue(t) for _, t in cases)).casefold()
            return dit

        def score(ancienne: tuple[int, list[tuple[int, str]]], nouvelle: list[tuple[int, str]]) -> float:
            meme_nom = len(ancienne[1]) > 1 and len(nouvelle) > 1 and cle(ancienne[1][0][1]).casefold() == _valeur_lue(nouvelle[0][1]).casefold()
            note: float = ressemblance(ecrit(ancienne[1], True), ecrit(nouvelle, False))
            return max(note, 0.9 if meme_nom else 0.0)

        paires = aligner(anciennes, nouvelles, lambda x: ecrit(x[1], True) if isinstance(x, tuple) else ecrit(x, False), score)
        if self.permis.autre:
            # Un nom seul sous son étiquette peut n'avoir aucune lettre en commun avec le précédent.
            # Même colonne, même étiquette, un seul trou et tous les mots nouveaux dans la demande.
            bornes = [*paires, (len(anciennes), len(nouvelles))]
            for (a, b), (fin_a, fin_b) in zip(bornes, bornes[1:], strict=False):
                if fin_a - a != 2 or fin_b - b != 2:
                    continue
                ligne, dessus = anciennes[a]
                dessous, cases = anciennes[a + 1]
                if dessous != ligne + 1 or not all(len(x) == 1 for x in (dessus, cases, nouvelles[b], nouvelles[b + 1])):
                    continue
                if (dessus[0][0] == cases[0][0] and nouvelles[b][0][0] == nouvelles[b + 1][0][0]
                        and ecrit(dessus, True) == ecrit(nouvelles[b], False) and self.permis.renomme(cases[0][1], nouvelles[b + 1][0][1])):
                    paires.append((a + 1, b + 1))
            paires.sort()
        ecarts: Counter[int] = Counter()
        for a, b in paires:
            ligne, cases = anciennes[a]
            if len(cases) == len(nouvelles[b]) and passage_deplace([x for _, x in cases], [x for _, x in nouvelles[b]]):
                raise NonRetouchable("ordre des cases ambigu hors tableau", 1.0)
            couples = list(zip(cases, nouvelles[b], strict=True)) if len(cases) == len(nouvelles[b]) else [
                (cases[i], nouvelles[b][j]) for i, j in aligner(
                    [cle(t).casefold() for _, t in cases], [_valeur_lue(t).casefold() for _, t in nouvelles[b]], str, ressemblance)]
            ecarts.update(colonne - place for (colonne, _), (place, _) in couples)
            for rang, ((colonne, ancien), (_, propose)) in enumerate(couples):
                cellule = feuille.cell(ligne, colonne)
                if _texte_de_formule(cellule.value) or propose.startswith("=") or _valeur_lue(propose).casefold() == ancien.casefold():
                    continue
                if isinstance(cellule.value, str) and not self._voulu(ancien, propose, valeur=rang > 0):
                    continue
                # « Entrée le | 21/12 | Kilométrage | 87 450 » : l'étiquette d'une valeur est à sa gauche.
                nom = cases[rang - 1][1] if rang and lire_un_nombre(cases[rang - 1][1]) is None else cases[0][1] if rang else ""
                self._ecrire_hors_tableau(cellule, propose, nom)
        if not tableaux and ecarts:
            self._lignes_sans_tableau(feuille, anciennes, nouvelles, dict(paires), ecarts.most_common(1)[0][0], zones)

    def _lignes_sans_tableau(self, feuille: Any, anciennes: list[tuple[int, list[tuple[int, str]]]], nouvelles: list[list[tuple[int, str]]],
                             paires: dict[int, int], ecart: int, zones: list[_Zone]) -> None:
        """Les lignes ajoutées ou retirées d'une fiche sans en-tête."""
        places = {b: anciennes[a][0] for a, b in paires.items()}
        for b, neuve in enumerate(nouvelles):
            if b in places:
                continue
            if b < min(places, default=0) and not any(x.startswith("=") or lire_un_nombre(x) is not None for _, x in neuve) and not (
                    _mots(" ".join(x for _, x in neuve)) & self.permis.mots):
                continue  # « Indicateur | Valeur » : un tableau Markdown veut un en-tête, la fiche n'en a pas.
            if not (avant := [places[k] for k in range(b - 1, -1, -1) if k in places]):
                raise NonRetouchable("ligne à ajouter avant la première", 1.0)
            place = avant[0] + 1
            self._decaler(feuille, "ligne", place, zones)
            places = {k: x + (x >= place) for k, x in places.items()} | {b: place}
            anciennes = [(x + (x >= place), cases) for x, cases in anciennes]
            for colonne in range(1, feuille.max_column + 1):
                _copier_l_aspect(feuille.cell(place - 1, colonne), feuille.cell(place, colonne))
                dessus = _texte_de_formule(feuille.cell(place - 1, colonne).value)
                if dessus and all(a.ligne == a.ligne_fin == place - 1 or a.fixe for a in adresses(dessus)):
                    feuille.cell(place, colonne).value = transformer(dessus, lambda f, c, x, _, p=place: (c, x + 1 if x == p - 1 else x))
            self._memes_fusions(feuille, place - 1, place)
            for rang, propose in neuve:
                if rang + ecart > 0 and not propose.startswith("=") and not _texte_de_formule(feuille.cell(place, rang + ecart).value):
                    _poser(feuille.cell(place, rang + ecart), propose)
            self.bilan.ajoutes.append("ligne « " + " | ".join(x for _, x in neuve)[:120] + " »")
        for a, (ligne, cases) in reversed(list(enumerate(anciennes))):
            if a in paires:
                continue
            texte = " | ".join(t for _, t in cases[:4])
            if self.permis.retire(texte):
                self._decaler(feuille, "ligne", ligne, zones, -1)
                self.bilan.retires.append(f"ligne « {texte} »")
            else:
                self.bilan.gardes.append(f"ligne « {texte} »")

    def _couleur_de_la_valeur(self, cellule: Any) -> None:
        """« Atelier » en blanc, « Congés » en bleu : dans un planning, la couleur suit le mot, pas la ligne du dessus."""
        texte = cellule.value
        if not isinstance(texte, str) or len(texte) > 30 or texte.startswith("=") or cellule.parent.title not in self.titres:
            return
        semblables = [c for _, _, c in self.origine.values() if c.parent is cellule.parent and c is not cellule and c.value == texte]
        if not semblables or len({_fond(c) for c in semblables}) != 1 or _fond(semblables[0]) == _fond(cellule):
            return
        voisines = [c for _, _, c in self.origine.values() if c.parent is cellule.parent and c.row == semblables[0].row and c.value not in (None, "")]
        portees = {c.value for _, _, c in self.origine.values() if c.parent is cellule.parent and c.value not in (None, "") and _fond(c) == _fond(cellule)}
        if len({_fond(c) for c in voisines[1:]}) > 1 or len(portees - {texte}) == 1:  # Une ligne tout entière d'une couleur : la couleur est à la ligne.
            cellule.fill = copy.copy(semblables[0].fill)

    def _memes_fusions(self, feuille: Any, modele: int, place: int, entete: int | None = None) -> None:
        """La désignation occupe cinq colonnes sur chaque ligne : la nouvelle ligne aussi. « Congés »,
        sur cinq jours d'un planning, n'appartient qu'à la sienne."""
        for fusion in [m.bounds for m in feuille.merged_cells.ranges if m.min_row == m.max_row == modele]:
            porteuse = feuille.cell(modele, fusion[0])
            # Deux cases distinctes plus haut (client et nom) ne séparent pas une désignation fusionnée dès son en-tête.
            titre_commun = any(m.bounds == (fusion[0], entete, fusion[2], entete) for m in feuille.merged_cells.ranges)
            if id(porteuse) not in self.porteuses or titre_commun:
                feuille.merge_cells(start_row=place, end_row=place, start_column=fusion[0], end_column=fusion[2])

    @staticmethod
    def _prolonger_la_famille(zone: _Zone, rang: int, place: int) -> None:
        """Une désignation commune dans la première colonne se prolonge sur la ligne qui la suit."""
        cases = zone.propose.grille[rang]
        if not zone.colonnes_de or _TOTAL_RE.search(_nom_de_la_ligne(cases)):
            return
        indice, colonne = min(zone.colonnes_de.items(), key=lambda paire: paire[1])
        if cases[indice].strip() or not any(cases[b].strip() for b in zone.colonnes_de if b != indice):
            return
        feuille = zone.feuille
        famille = next((m for m in feuille.merged_cells.ranges if m.min_col == m.max_col == colonne
                        and zone.entete < m.min_row < m.max_row == place - 1), None)
        if famille is None or not feuille.cell(famille.min_row, colonne).value:
            return
        feuille.unmerge_cells(str(famille))
        feuille.merge_cells(start_row=famille.min_row, end_row=place, start_column=colonne, end_column=colonne)

    def _voulu(self, ancien: str, nouveau: str, *, valeur: bool) -> bool:
        """Un intitulé ne change que si la demande en parle ; la valeur à côté, dès qu'elle est vraiment autre."""
        neufs = _mots(nouveau) - _mots(ancien)
        return bool(neufs & self.permis.mots) or (valeur and ressemblance(cle(ancien), cle(nouveau)) < 0.8)

    def _ecrire_hors_tableau(self, cellule: Any, propose: str, nom: str) -> None:
        format_, actuelle = cellule.number_format or "", cellule.value
        nombre = lire_un_nombre(propose)
        if isinstance(actuelle, int | float) and not isinstance(actuelle, bool) and nombre is not None:
            nouvelle = nombre / 100 if "%" in format_ and ("%" in propose or abs(nombre) > 1 >= abs(actuelle)) else nombre
            if self._est_l_arrondi(actuelle, nouvelle, nombre, propose, format_):
                return
            cellule.value = int(nouvelle) if float(nouvelle).is_integer() else nouvelle
        else:
            _poser(cellule, propose)
        avant = _montre(actuelle, format_) or "vide"
        self.bilan.modifies.append((f"{nom} : {avant}" if nom else avant, _montre(cellule.value, format_) if "€" in format_ else propose))
        self._loger(cellule)

    def _mettre_en_valeur(self, contenu: str, zones: list[_Zone]) -> None:
        from app.services.skills.habillage_classeur import retoucher_l_aspect

        mots = self.permis.mises_en_valeur(contenu)
        if not mots:
            return
        poses = []
        for z in zones:
            # Sans ligne vide, la liste suivante peut avoir interverti deux colonnes.
            titres = Counter(z.feuille.cell(z.entete, c).value for c in z.colonnes)
            for ligne in sorted({z.entete, *z.lignes, *z.lignes_de.values()}):
                entete = ligne == z.entete or (len(titres) >= 2 and Counter(z.feuille.cell(ligne, c).value for c in z.colonnes) == titres)
                poses.append(_Pose(z.feuille.title, ligne, "entete" if entete else "donnee"))
        poses = list(dict.fromkeys(poses))
        for mot in mots:
            dites: list[str] = []
            vues: set[str] = set()
            avis: list[str] = []
            trouve = retoucher_l_aspect(self.classeur, poses, {"mots": [mot]}, dites=dites, vues=vues, avis=avis)
            self.bilan.avis.extend(avis)
            if trouve:
                self.bilan.aspects += dites or [mot["texte"]]
            elif "critere" in mot and not avis:
                # « Payé : impayé », quand la colonne dit « non » : rien ne se colore, et il faut le dire, au modèle d'abord.
                self.bilan.introuvables.append(f"aucune ligne où « {mot['colonne']} » est « {mot['critere'] or 'vide'} »" + (
                    f" ; cette colonne contient : {', '.join(sorted(vues)[:8])}" if vues else " ; aucune colonne ne porte ce titre"))

    def _texte_seul(self, nom: str, texte: str) -> None:
        """Un titre ou une note recopiés : rien à faire, ou le mot que la personne change."""
        feuilles = [f for f in self.classeur.worksheets if f.title.casefold() == nom.casefold()] or self.classeur.worksheets
        cases = [c for f in feuilles for rang in f.iter_rows() for c in rang
                 if isinstance(c.value, str) and not c.value.startswith("=")]
        if any(cle(c.value) == cle(texte) for c in cases):
            return
        etiquette = re.match(r"\s*([^:]{3,25}?)\s*:", sans_marques(texte))
        proches = [(max(ressemblance(cle(c.value), cle(texte)), 0.9 if etiquette and re.match(  # « Client : … », un autre client.
            rf"\s*{re.escape(etiquette[1])}\s*:", c.value, re.IGNORECASE) else 0.0), -r) for r, c in enumerate(cases)]
        note, rang = max(proches, default=(0.0, 0))
        # Tous les mots nouveaux viennent de la demande : « Facture F-2026-120 du 22 décembre », où il y avait « Devis … du 15 ».
        if note >= 0.35 and self.permis.renomme(cases[-rang].value, texte):
            self.bilan.modifies.append((cases[-rang].value, sans_marques(texte)))
            cases[-rang].value = sans_marques(texte)

    def _deja_la(self, zone: _Zone, rang: int) -> bool:
        """Le titre de la feuille, recopié sous l'en-tête, n'est pas une ligne nouvelle."""
        pleines = [cle(x) for x in zone.propose.grille[rang] if x.strip()]
        return len(pleines) == 1 and any(
            isinstance(c.value, str) and cle(c.value) == pleines[0]
            for r in zone.feuille.iter_rows(max_row=zone.entete) for c in r)

    def _ajouter_les_lignes(self, zone: _Zone, zones: list[_Zone]) -> None:
        for rang in range(zone.propose.tete + 1, zone.propose.fin):
            if rang in zone.lignes_de or not any(x.strip() for x in zone.propose.grille[rang]) or self._deja_la(zone, rang):
                continue
            apres = max((zone.lignes_de[r] for r in zone.lignes_de if r < rang), default=zone.entete)
            suivant = min((r for r in zone.lignes_de if r > rang), default=None)
            grille = zone.propose.grille
            avant_le_suivant = suivant is not None and all(any(x.strip() for x in grille[r]) for r in range(rang, suivant)) and not all(
                any(x.strip() for x in grille[r]) for r in range(max((r for r in zone.lignes_de if r < rang), default=rang), rang))
            if avant_le_suivant and suivant is not None:
                apres = zone.lignes_de[suivant] - 1  # « Remise » se range avec les totaux, sous la ligne vide.
            # Même en bas de feuille : les plages, les listes et la zone d'impression doivent prendre la ligne.
            bande = self._bande_libre(zone, apres + 1)
            # Sous l'en-tête, ou sous le titre d'une partie (« Lot 2 ») : la ligne ouvre la liste.
            ouvre = not avant_le_suivant and (apres == zone.entete or sum(zone.feuille.cell(apres, c).value not in (None, "") for c in zone.colonnes) == 1)
            self._decaler(zone.feuille, "ligne", apres + 1, zones, colonnes=bande, tete=ouvre)
            place = apres + 1
            modele = apres + 2 if avant_le_suivant else apres if apres != zone.entete else (zone.lignes_de.get(rang + 1) or apres + 2)
            modele = self._ligne_semblable(zone, modele, _TOTAL_RE.search(_nom_de_la_ligne([sans_marques(x) for x in grille[rang]])) is not None)
            for colonne in range(bande[0], bande[1] + 1) if bande else range(1, zone.feuille.max_column + 1):
                _copier_l_aspect(zone.feuille.cell(modele, colonne), zone.feuille.cell(place, colonne))
            if bande is None:
                self._memes_fusions(zone.feuille, modele, place, zone.entete)
            self._prolonger_la_famille(zone, rang, place)
            if bande is None and (hauteur := zone.feuille.row_dimensions[modele].height) and modele != zone.entete:
                zone.feuille.row_dimensions[place].height = hauteur
                self.hauteurs[id(zone.feuille.cell(place, 1))] = (zone.feuille.cell(place, 1), hauteur)
            zone.lignes_de[rang] = place
            zone.neuves.add(rang)
            self.bilan.ajoutes.append("ligne « " + " | ".join(x for x in zone.propose.grille[rang] if x and not x.startswith("="))[:120] + " »")

    def _bande_libre(self, zone: _Zone, place: int) -> tuple[int, int] | None:
        """Les colonnes de cette liste, si elles peuvent bouger sans leur voisine. Sinon la ligne entière bouge, et l'autre liste garde un blanc."""
        if zone.bande is None:
            return None
        a, b = zone.bande

        def a_cheval(c1: int, l1: int, c2: int, l2: int) -> bool:
            return l2 >= place and c1 <= b and c2 >= a and not (a <= c1 and c2 <= b)

        feuille = zone.feuille
        plages = [m.bounds for m in feuille.merged_cells.ranges] + [range_boundaries(t.ref) for t in feuille.tables.values()]
        return None if any(a_cheval(*x) for x in plages) else (a, b)

    def _ajouter_les_colonnes(self, zone: _Zone, zones: list[_Zone]) -> None:
        feuille = zone.feuille
        for b, titre in enumerate(zone.propose.grille[zone.propose.tete]):
            if b in zone.colonnes_de or not titre.strip():
                continue
            apres = max((zone.colonnes_de[c] for c in zone.colonnes_de if c < b), default=0)
            if apres == 0:
                raise NonRetouchable("colonne à ajouter avant la première")
            # Le calcul vertical se répète, ou la colonne suivante totalise
            # la série. La nouvelle catégorie reprend le format de chaque ligne.
            if apres > 1 and any(
                (self._comme_a_cote(zone, feuille.cell(r, apres)) == feuille.cell(r, apres).value
                 and _texte_de_formule(feuille.cell(r, apres).value))
                or any(x.feuille is None and x.ligne == x.ligne_fin == r and x.colonne < x.colonne_fin == apres
                       for x in adresses(_texte_de_formule(feuille.cell(r, apres + 1).value)))
                for r in zone.lignes
            ):
                zone.categories.add(b)
            # Deux listes superposées, mêmes titres : la première a déjà ouvert cette colonne pour toute la feuille.
            ouverte = b == len(zone.propose.grille[zone.propose.tete]) - 1 and any(
                autre.feuille is feuille and autre.propose.grille is zone.propose.grille
                and b in autre.colonnes_neuves and autre.colonnes_de[b] == apres + 1
                and autre.propose.grille[autre.propose.tete] == zone.propose.grille[zone.propose.tete]
                for autre in zones
            )
            if not ouverte:
                self._decaler(feuille, "colonne", apres + 1, zones, lignes_etendues=frozenset(zone.lignes) if b in zone.categories else frozenset())
            modele = _colonne_a_imiter(feuille, zone.lignes, zone.colonnes, apres)
            for ligne in range(1, feuille.max_row + 1):
                if zone.entete <= ligne <= max([zone.entete, *zone.lignes]):
                    _copier_l_aspect(feuille.cell(ligne, apres if ligne == zone.entete else modele), feuille.cell(ligne, apres + 1))
            largeur = feuille.column_dimensions[get_column_letter(apres)].width
            feuille.column_dimensions[get_column_letter(apres + 1)].width = max(largeur or 0, min(28, len(titre) + 3))
            self.a_elargir[id(feuille.cell(zone.entete, apres + 1))] = feuille.cell(zone.entete, apres + 1)
            for plage in [m for m in feuille.merged_cells.ranges if m.max_col == apres and m.max_row < zone.entete and m.min_col < apres]:
                feuille.unmerge_cells(str(plage))
                feuille.merge_cells(start_row=plage.min_row, end_row=plage.max_row, start_column=plage.min_col, end_column=apres + 1)
            zone.colonnes_de[b] = apres + 1
            zone.colonnes_neuves.add(b)
            if not ouverte:
                self.bilan.ajoutes.append(f"colonne « {sans_marques(titre)} »")

    def _remplir(self, zone: _Zone, zones: list[_Zone]) -> None:
        videes: list[Any] = []
        for rang, ligne in sorted(zone.lignes_de.items()):
            for b, colonne in zone.colonnes_de.items():
                propose = zone.propose.grille[rang][b].strip()
                cellule = zone.feuille.cell(ligne, colonne)
                if isinstance(cellule, MergedCell):
                    if rang <= zone.propose.tete or not propose or (cellule := self._couper_la_fusion(zone.feuille, ligne, colonne, propose)) is None:
                        continue
                neuve = rang in zone.neuves or b in zone.colonnes_neuves
                if rang <= zone.propose.tete:
                    if (propose and not neuve and isinstance(cellule.value, int | float) and not isinstance(cellule.value, bool)
                            and self._meme_rang(zone, rang, ligne)):
                        self._changer(zone, zones, rang, cellule, propose)  # « Taux de TVA | 20 % », à côté des en-têtes.
                    elif propose and not neuve and self._autre_date(cellule, propose):
                        avant = _montre(cellule.value)
                        jour = _DATE_RE.match(_jour(propose)) if isinstance(cellule.value, datetime | date) else None
                        cellule.value = datetime(int(jour[3]), int(jour[2]), int(jour[1])) if jour else sans_marques(propose)
                        self.bilan.modifies.append((avant, _montre(cellule.value)))
                    elif (neuve and rang == zone.propose.tete) or (
                            propose and isinstance(cellule.value, str) and not cellule.value.startswith("=")
                            and self.permis.renomme(cellule.value, propose)):
                        if not neuve:
                            self.bilan.modifies.append((_affiche(cellule.value), sans_marques(propose)))
                        cellule.value = sans_marques(propose)
                        if neuve and _ANNEE_RE.match(cellule.value) and any(
                                isinstance(zone.feuille.cell(zone.entete, c).value, int) for c in zone.colonnes):
                            cellule.value = int(cellule.value)  # « 2028 », à côté de 2026 et 2027 qui sont des nombres.
                    continue
                if b in zone.categories and rang not in zone.neuves:
                    gauche = zone.feuille.cell(ligne, colonne - 1)
                    cellule.number_format = gauche.number_format
                    # Un taux affiché avec un signe % reste un nombre calculé.
                    # La formule répétée des colonnes précédentes en donne le calcul.
                    if (not propose or "%" in gauche.number_format) and (formule := self._comme_a_cote(zone, cellule)):
                        cellule.value = formule
                        self.imitees[id(cellule)] = (cellule, "", "")
                        continue
                if not propose and rang in zone.neuves and b not in zone.colonnes_neuves and (suite := self._comme_au_dessus(zone, cellule, seule=True)):
                    self.imitees[id(cellule)] = (cellule, "", "")  # « À commander », laissée vide : elle se calcule aussi ici.
                    cellule.value = suite
                    continue
                if not propose and not neuve and self._s_efface(zone, rang, cellule):
                    self.bilan.retires.append(f"« {_dit(cellule.value, cellule.number_format or '')} »")
                    if isinstance(cellule.value, str):
                        videes.append(cellule)
                    cellule.value = None
                    continue
                if not propose or (not neuve and cellule.value in (None, "") and self._ecrit_a_cote(zone, ligne, propose)):
                    continue
                if neuve:
                    self._ecrire_neuve(zone, zones, rang, b, cellule, propose)
                else:
                    self._changer(zone, zones, rang, cellule, propose)
        if len({_fond(c) for c in videes}) > 1:
            self._sans_barres_de_couleur(videes)

    @staticmethod
    def _sans_barres_de_couleur(videes: list[Any]) -> None:
        """« Le même planning, vide » : la barre orange disait « Les Amandiers » sur trois jours. Sans le mot, ni barre ni couleur."""
        for case in videes:
            feuille, colonnes = case.parent, [case.column]
            for plage in [m for m in feuille.merged_cells.ranges if m.min_row == m.max_row == case.row and m.min_col == case.column]:
                feuille.unmerge_cells(str(plage))
                colonnes = list(range(plage.min_col, plage.max_col + 1))
            for colonne in colonnes:
                voisine = feuille.cell(case.row, colonne)
                _copier_l_aspect(case, voisine)
            for colonne in colonnes:
                feuille.cell(case.row, colonne).fill = PatternFill()

    @staticmethod
    def _autre_date(cellule: Any, propose: str) -> bool:
        """« 04/01/2027 » devenu « 18/01/2027 », « Semaine 1 » devenu « Semaine 3 » : l'en-tête d'un planning, pas un titre réécrit."""
        if isinstance(cellule.value, datetime | date):
            return _DATE_RE.match(_jour(propose)) is not None and _jour(propose) != _affiche(cellule.value)
        if not isinstance(cellule.value, str) or cellule.value.startswith("="):
            return False
        avant, apres = cle(cellule.value).casefold(), cle(propose).casefold()
        return avant != apres and re.search(r"[^\W\d_]", avant) is not None and re.sub(r"\d+", "#", avant) == re.sub(r"\d+", "#", apres)

    def _couper_la_fusion(self, feuille: Any, ligne: int, colonne: int, propose: str) -> Any:
        """« Congés » couvre la semaine, et vendredi devient « Atelier » : la case fusionnée se coupe là."""
        fusion = next((m for m in feuille.merged_cells.ranges if m.min_row <= ligne <= m.max_row and m.min_col <= colonne <= m.max_col), None)
        if fusion is None or fusion.min_row != fusion.max_row or propose.startswith("="):
            return None
        porteuse = feuille.cell(ligne, fusion.min_col)
        if _valeur_lue(propose).casefold() == _valeur_lue(self._texte_actuel(porteuse)).casefold():
            return None
        colonnes = range(fusion.min_col, fusion.max_col + 1)
        feuille.unmerge_cells(str(fusion))
        for c in colonnes:
            _copier_l_aspect(porteuse, feuille.cell(ligne, c))
            feuille.cell(ligne, c).value = porteuse.value
        self.defusionnees.append([feuille.cell(ligne, c) for c in colonnes])
        return feuille.cell(ligne, colonne)

    def _refusionner(self) -> None:
        """Les jours qui portent encore le même texte redeviennent une seule case."""
        for cases in self.defusionnees:
            debut = 0
            while debut < len(cases):
                fin = next((r for r in range(debut + 1, len(cases)) if cases[r].value != cases[debut].value), len(cases))
                if fin - debut > 1:
                    cases[debut].parent.merge_cells(start_row=cases[debut].row, end_row=cases[debut].row,
                                                    start_column=cases[debut].column, end_column=cases[fin - 1].column)
                debut = fin

    def _ecrit_a_cote(self, zone: _Zone, ligne: int, propose: str) -> bool:
        """« Lot 1 - Préparation » recopié dans la colonne voisine : la ligne le porte déjà."""
        voulu = _valeur_lue(propose).casefold()
        return any(_valeur_lue(self._texte_actuel(zone.feuille.cell(x, c))).casefold() == voulu
                   for x in (ligne, zone.entete) for c in range(1, min(zone.feuille.max_column, _COLONNES_MAX) + 1))

    def _texte_actuel(self, cellule: Any) -> str:
        if isinstance(cellule.value, str) and cellule.value.startswith("="):
            return self.avant.get(id(cellule), "")
        return _affiche(cellule.value, getattr(cellule, "number_format", "") or "")

    def _meme_rang(self, zone: _Zone, rang: int, ligne: int) -> bool:
        ecrit = next((cle(x) for x in zone.propose.grille[rang] if x.strip()), "")
        lu = next((t for c in range(1, zone.feuille.max_column + 1) if (t := self._texte(zone.feuille, ligne, c))), "")
        return bool(ecrit) and ecrit.casefold() == lu.casefold()

    def _changer(self, zone: _Zone, zones: list[_Zone], rang: int, cellule: Any, propose: str) -> None:
        actuelle = cellule.value
        if isinstance(actuelle, ArrayFormula) or (isinstance(actuelle, str) and actuelle.startswith("=")):
            return  # Une formule d'origine se recalcule seule ; `_accorder_les_calculs` y revient.
        ecrits = zone.propose.grille[rang]
        nom = ecrits[0].strip()
        if rang <= zone.propose.tete:  # « Taux de TVA | 20 % » : c'est la case d'à côté qui nomme.
            b = next(b for b, c in zone.colonnes_de.items() if c == cellule.column)
            nom = next((x for x in reversed(ecrits[:b]) if x.strip()), nom)
        propose = self._sans_adresse(zone.feuille, propose)
        format_ = cellule.number_format or ""
        if propose.startswith("="):
            self._ecrire_la_formule(zone, zones, cellule, propose)
            avant = _montre(actuelle, format_) or "vide"
            self.devenues.append((f"{nom} : {avant}" if nom else avant, _nom_de_la_ligne(ecrits) or nom or "une case", cellule))
            return
        if isinstance(actuelle, datetime) and (instant := _instant(propose)) is not None:
            if instant != actuelle.replace(microsecond=0):
                cellule.value = instant
                self.bilan.modifies.append((f"{nom} : {actuelle:%d/%m/%Y %H:%M}", f"{instant:%d/%m/%Y %H:%M}"))
            return
        if _valeur_lue(propose).casefold() == _affiche(actuelle, format_).casefold():
            return
        if isinstance(actuelle, str) and cle(sans_marques(propose)).casefold() == cle(actuelle).casefold():
            return  # « 1 500 € » tapé en toutes lettres et rendu tel quel : la case garde son texte.
        nombre = lire_un_nombre(propose)
        if isinstance(actuelle, int | float) and not isinstance(actuelle, bool) and nombre is not None:
            # « 8 » dans une case qui montre « 5 % » vaut 8 %, écrit avec ou sans son signe.
            nouvelle = nombre / 100 if "%" in format_ and ("%" in propose or abs(nombre) > 1 >= abs(actuelle)) else nombre
            # Une valeur montrée arrondie (« 38,5 % ») n'est pas une correction.
            if self._est_l_arrondi(actuelle, nouvelle, nombre, propose, format_):
                return
            cellule.value = int(nouvelle) if float(nouvelle).is_integer() else nouvelle
        elif isinstance(actuelle, datetime | date) and (jour := _DATE_RE.match(_jour(propose))):
            cellule.value = datetime(int(jour[3]), int(jour[2]), int(jour[1]))
        else:
            if isinstance(actuelle, str) and _TOTAL_RE.search(actuelle) and not _RECAPITULATIF_RE.search(propose) and not (
                    _mots(actuelle) <= self.permis.mots) and self._additionne(zone, cellule.row):
                # « Traverse » écrit sur « Sous-total » : la somme restait dessous, et comptait deux fois. Renommer se peut, en nommant l'ancien.
                raise NonRetouchable("un total perdrait son intitulé", 1.0)
            _poser(cellule, propose)
            self.mots_ecrits.append(cellule)
        avant = _montre(actuelle, format_) or "vide"
        self.bilan.modifies.append((f"{nom} : {avant}" if nom else avant, _montre(cellule.value, format_) if "€" in format_ else propose))
        self._loger(cellule)

    @staticmethod
    def _additionne(zone: _Zone, ligne: int) -> bool:
        """Cette ligne calcule sur celles du dessus."""
        return any(a.feuille is None and a.ligne < a.ligne_fin < ligne
                   for c in zone.colonnes for a in adresses(_texte_de_formule(zone.feuille.cell(ligne, c).value)))

    def _est_l_arrondi(self, actuelle: float, nouvelle: float, nombre: float, propose: str, format_: str) -> bool:
        """« 38,5 % » pour 0,3846 : la même valeur, comme elle se montre. « 1 » pour 0,8 est une correction,
        et un nombre que la personne a dicté l'est toujours."""
        if not _arrondi_de(float(actuelle), nouvelle, propose, "%" in format_):
            return False
        if float(actuelle) == nouvelle:
            return True
        return nombre not in self.dictes and (
            lire_un_nombre(_valeur_xlsx(actuelle, format_)) == nombre or abs(nouvelle - actuelle) <= 0.01 * abs(actuelle))

    def _loger(self, cellule: Any) -> None:
        """« Total HT avant remise » dans une colonne étroite : elle s'élargit s'il n'y a pas de place à côté."""
        if not isinstance(cellule.value, str) or cellule.value.startswith("=") or cellule.alignment.wrap_text:
            return
        feuille = cellule.parent
        if feuille.cell(cellule.row, cellule.column + 1).value in (None, "") and not isinstance(feuille.cell(cellule.row, cellule.column + 1), MergedCell):
            colonne_libre = all(feuille.cell(cellule.row, c).value in (None, "") for c in range(cellule.column + 1, feuille.max_column + 1))
            if colonne_libre:
                return
        dimension = feuille.column_dimensions[get_column_letter(cellule.column)]
        voulue = min(34, 1.1 * max(map(len, cellule.value.split("\n"))) + 1)
        if not dimension.hidden and dimension.width and dimension.width < voulue:
            dimension.width = voulue
            self.a_elargir[id(cellule)] = cellule

    def _ligne_semblable(self, zone: _Zone, ligne: int, total: bool) -> int:
        """Après « Sous-total escalier », la première ligne de la cuisine ressemble à « Rampe », pas au sous-total."""
        def est_un_total(x: int) -> bool:
            return _TOTAL_RE.search(_nom_de_la_ligne([self._montree(zone.feuille.cell(x, c)) for c in zone.colonnes])) is not None

        if ligne <= zone.entete or est_un_total(ligne) == total:
            return ligne
        corps = sorted((x for x in {*zone.lignes_de.values()} if zone.entete < x < ligne), reverse=True)
        return next((x for x in corps if est_un_total(x) == total), ligne)

    def _comme_au_dessus(self, zone: _Zone, cellule: Any, *, seule: bool = False) -> str:
        """La formule de la ligne du dessus, tirée vers le bas. `seule` : à condition qu'elle ne lise que sa ligne."""
        rang = cellule.row - 1
        if ecrite := next((zone.propose.grille[r] for r, x in zone.lignes_de.items() if x == cellule.row and r in zone.neuves), None):
            rang = self._ligne_semblable(zone, rang, _TOTAL_RE.search(_nom_de_la_ligne([sans_marques(x) for x in ecrite])) is not None)
        dessus = zone.feuille.cell(rang, cellule.column).value
        if not isinstance(dessus, str) or not dessus.startswith("=") or rang not in zone.lignes_de.values() or rang == zone.entete:
            return ""
        lues = [a for a in adresses(dessus) if a.feuille is None and not a.fixe]
        if not any(a.ligne <= rang <= a.ligne_fin for a in lues) and "[#This Row]" not in dessus and not any(
                a.colonne == cellule.column for a in lues):
            return ""  # « =Décembre!C7 » ne dit rien de janvier.
        if seule and (any(not a.ligne == a.ligne_fin == rang for a in lues) or not (lues or "[#This Row]" in dessus)):
            return ""

        def suivre(feuille: str | None, colonne: int, ligne: int, _: int) -> tuple[int, int]:
            # Un cumul lit la case au-dessus de la sienne : il la suit aussi.
            suit = feuille is None and (ligne == rang or (ligne == rang - 1 and colonne == cellule.column))
            return colonne, ligne + suit * (cellule.row - rang)

        suite: str = transformer(dessus, suivre)
        return suite

    def _comme_a_cote(self, zone: _Zone, cellule: Any) -> str:
        """Le total de la colonne voisine, tiré vers la droite : « =SUM(D6:D8) », puis « =SUM(E6:E8) »."""
        gauche = cellule.column - 1
        a_cote = zone.feuille.cell(cellule.row, gauche).value if gauche else None
        if not isinstance(a_cote, str) or not a_cote.startswith("="):
            return ""
        lues = [a for a in adresses(a_cote) if a.feuille is None]
        if not lues or any(not a.colonne == a.colonne_fin == gauche or a.ligne <= cellule.row <= a.ligne_fin for a in lues):
            return ""  # Elle lit sa ligne (« quantité x prix ») : la colonne d'à côté n'en est pas une copie.
        suite: str = transformer(a_cote, lambda f, c, ligne, _: (c + 1 if f is None and c == gauche else c, ligne))
        return suite

    def _sans_adresse(self, feuille: Any, propose: str) -> str:
        """« =19000*0.9 », que le modèle écrit pour baisser une vente de 10 %, s'écrit 17100."""
        if not propose.startswith("=") or adresses(propose) or re.search(r"[A-Za-z_\[]", propose):
            return propose
        valeur = self._calculee(feuille, propose)
        return f"{round(valeur, 6):.12g}" if isinstance(valeur, int | float) else propose

    def _ecrire_neuve(self, zone: _Zone, zones: list[_Zone], rang: int, b: int, cellule: Any, propose: str) -> None:
        propose = self._sans_adresse(zone.feuille, propose)
        en_colonne = b in zone.colonnes_neuves and rang not in zone.neuves
        if rang in zone.neuves and (total := self._total_deduit(zone, rang, b, propose)):
            cellule.value = total
            cellule.number_format = zone.feuille.cell(max(zone.entete + 1, min(zone.lignes_de.values())), cellule.column).number_format if (
                cellule.number_format == "General") else cellule.number_format
            return
        if suite := self._comme_a_cote(zone, cellule) if en_colonne else self._comme_au_dessus(zone, cellule) if b not in zone.colonnes_neuves else "":
            # Une ligne nouvelle suit les formules de sa colonne : « valeur du stock » se calcule aussi ici.
            sienne = ""
            if propose.startswith("="):
                try:
                    self._ecrire_la_formule(zone, zones, cellule, propose)
                    sienne = cellule.value
                except NonRetouchable:
                    if en_colonne:
                        raise  # Une colonne entière à calculer : dans le doute, rien.
                    # Celle du dessus dit la même chose, et lit les bonnes cases.
            self.imitees[id(cellule)] = (cellule, propose, sienne)
            cellule.value = suite
            if en_colonne:
                cellule.number_format = zone.feuille.cell(cellule.row, cellule.column - 1).number_format
            return
        if en_colonne and self._nombre_ecrit(zone, propose) is not None and (deduite := self._colonne_deduite(zone, b)):
            gauche, signe, droite = deduite
            cellule.value = f"={get_column_letter(gauche)}{cellule.row}{signe}{get_column_letter(droite)}{cellule.row}"
        elif propose.startswith("="):
            self._ecrire_la_formule(zone, zones, cellule, propose)
        else:
            _poser(cellule, propose)
            self.mots_ecrits.append(cellule)
        if b in zone.colonnes_neuves and b not in zone.categories:
            voisines = [zone.propose.grille[r][b] for r in range(zone.propose.tete + 1, zone.propose.fin)]
            cellule.number_format = _format_de(zone.propose.grille[zone.propose.tete][b], voisines, zone)

    def _nombre_ecrit(self, zone: _Zone, texte: str) -> float | None:
        """« 50,14 » ou « =142.00-(88.75*1.035) », un calcul sans aucune case : dans les deux cas, un nombre."""
        texte = texte.strip()
        if not texte.startswith("="):
            lu = lire_un_nombre(texte)
            return float(lu) if lu is not None else None
        if not re.fullmatch(r"=[\d\s.+\-*/()]+", texte):
            return None
        from app.services.retouche.calcul import Calcul, EnErreur

        try:
            valeur = Calcul(self.classeur).essayer(zone.feuille, texte)
        except EnErreur:
            return None
        return float(valeur) if isinstance(valeur, int | float) else None

    def _colonne_deduite(self, zone: _Zone, b: int) -> tuple[int, str, int] | None:
        """« Marge (€) » écrite en nombres, 50,14, 41,67… : partout le prix de vente moins le prix d'achat. Elle s'écrit donc en formule,
        sinon elle ne suit pas le prix de vente, que le classeur recalcule. None : aucun lien, ou plus d'un."""
        grille, rangs = zone.propose.grille, [r for r in sorted(zone.lignes_de) if r > zone.propose.tete and r not in zone.neuves]
        lues = {c: {r: n for r in rangs if (n := self._nombre_ecrit(zone, grille[r][c])) is not None} for c in zone.colonnes_de}
        voulus = lues.get(b, {})
        if len(set(voulus.values())) < 3:
            return None
        trouvees = [(x, signe, y) for x in zone.colonnes_de for y in zone.colonnes_de if b not in (x, y) and x != y
                    for signe, calcul in (("-", float.__sub__), ("*", float.__mul__), ("+", float.__add__)) if (signe == "-" or x < y)
                    and all(r in lues[x] and r in lues[y] and abs(calcul(float(lues[x][r]), float(lues[y][r])) - v) <= 0.0101 for r, v in voulus.items())]
        return (zone.colonnes_de[trouvees[0][0]], trouvees[0][1], zone.colonnes_de[trouvees[0][2]]) if len(trouvees) == 1 else None

    def _total_deduit(self, zone: _Zone, rang: int, b: int, propose: str) -> str:
        """« Marge totale | 683,93 », ou « =SUM((142-88.75)*4, …) » : la somme de la colonne, ou de la colonne par les quantités. Vide sinon."""
        voulu = self._nombre_ecrit(zone, re.sub(r"(?i)^=SUM\((.+)\)$", lambda m: "=" + re.sub(r",(?=\()", "+", m[1]), propose.strip()))
        if voulu is None or not _RECAPITULATIF_RE.search(_nom_de_la_ligne(zone.propose.grille[rang])):
            return ""
        grille, rangs = zone.propose.grille, [r for r in sorted(zone.lignes_de) if zone.propose.tete < r < rang and r not in zone.neuves]
        lues = {c: [self._nombre_ecrit(zone, grille[r][c]) for r in rangs] for c in zone.colonnes_de}
        siennes = [(r, n) for r, n in zip(rangs, lues.get(b, []), strict=False) if n is not None]
        if len(siennes) < 3 or [r for r, _ in siennes] != list(range(siennes[0][0], siennes[-1][0] + 1)):
            return ""
        debut, fin = zone.lignes_de[siennes[0][0]], zone.lignes_de[siennes[-1][0]]
        if fin - debut != len(siennes) - 1:
            return ""

        def plage(colonne: int) -> str:
            lettre = get_column_letter(zone.colonnes_de[colonne])
            return f"{lettre}{debut}:{lettre}{fin}"

        if abs(sum(n for _, n in siennes) - voulu) <= 0.006 * len(siennes):
            return f"=SUM({plage(b)})"
        place = {r: k for k, r in enumerate(rangs)}
        produits = [c for c in zone.colonnes_de if c != b and all(lues[c][place[r]] is not None for r, _ in siennes)
                    and abs(sum(n * float(lues[c][place[r]] or 0) for r, n in siennes) - voulu) <= 0.006 * sum(abs(float(lues[c][place[r]] or 0)) for r, _ in siennes)]
        return f"=SUMPRODUCT({plage(b)},{plage(produits[0])})" if len(produits) == 1 else ""

    def _traduire(self, formule: str, zone: _Zone, zones: list[_Zone]) -> str:
        """« =C2*D2 » du tableau proposé -> « =C4*D4 » du classeur."""
        def deplacer(feuille: str | None, colonne: int, ligne: int, fin: bool) -> tuple[int, int] | None:
            memes = [z for z in zones if (z.propose.source() is zone.propose.source() if feuille is None else
                                          feuille.casefold() in (z.propose.nom.casefold(), z.feuille.title.casefold()))]
            # Deux listes côte à côte ont les mêmes lignes : la colonne dit laquelle est visée.
            memes.sort(key=lambda z: colonne - 1 not in z.colonnes_de)
            visee = next((z for z in memes if z.propose.debut <= ligne - 1 + z.decalage < z.propose.fin), None)
            if visee is None:
                return None
            c, r = visee.colonnes_de.get(colonne - 1), visee.lignes_de.get(ligne - 1 + visee.decalage)
            return (c, r) if c and r else None

        try:
            traduite: str = transformer(formule, deplacer)
        except AdresseInconnue as exc:
            raise NonRetouchable(f"formule hors du tableau : {exc}", 1.0) from exc
        for autre in zones:
            if autre.propose.nom and autre.propose.nom != autre.feuille.title:
                for ecrit in (f"'{autre.propose.nom}'!", f"{autre.propose.nom}!"):
                    traduite = traduite.replace(ecrit, f"'{autre.feuille.title}'!")
        return traduite

    def _ecrire_la_formule(self, zone: _Zone, zones: list[_Zone], cellule: Any, propose: str) -> None:
        """Une formule traduite ne s'écrit que si elle lit sa propre ligne (ou celle
        du dessus, pour un cumul), et jamais sa propre case. Dans le doute, rien."""
        if any(a.feuille is not None and a.feuille.casefold() in self.noms_a_creer for a in adresses(propose)):
            self.a_finir.append((zone, cellule, propose))
            cellule.value = None
            return
        formule = self._traduire(propose, zone, zones)
        if motif := formule_refusee(formule):
            raise NonRetouchable(f"formule qu'Excel refuserait : {motif}", 1.0)
        lignes = {*zone.lignes_de.values()} - {zone.entete}
        rang = next((r for r, x in zone.lignes_de.items() if x == cellule.row), None)
        # « Total après remise » lit les lignes de total au-dessus de lui.
        recapitulatif = rang is not None and _RECAPITULATIF_RE.search(_nom_de_la_ligne(zone.propose.grille[rang])) is not None
        for a in adresses(formule):
            if a.feuille is not None and a.feuille.casefold() != zone.feuille.title.casefold():
                continue
            if a.contient(cellule.column, cellule.row):
                raise NonRetouchable("formule qui se lit elle-même", 1.0)
            if not a.plage and not a.fixe and a.ligne in lignes and a.ligne not in (cellule.row, cellule.row - 1) and not (
                    recapitulatif and a.ligne < cellule.row):
                raise NonRetouchable("formule qui lit une autre ligne", 1.0)
        cellule.value = en_fraction(formule) if "%" in (cellule.number_format or "") else formule

    def _s_efface(self, zone: _Zone, rang: int, cellule: Any) -> bool:
        """« Vide les quantités », « efface le téléphone de Mme Blanc » : la case laissée vide par le modèle se vide."""
        if cellule.value in (None, "") or _texte_de_formule(cellule.value) or isinstance(cellule.value, ArrayFormula):
            return False
        titre = zone.feuille.cell(zone.entete, cellule.column).value
        dits = {x for x in _mots(f"{titre} {cellule.value}") if len(x) > 3}
        seule = sum(bool(x.strip()) for x in zone.propose.grille[rang]) >= 1
        return seule and (self.permis.vide or self.permis.sans(str(titre or "")) or (self.permis.retrait and bool(dits & self.permis.mots)) or self.permis.remplace(
            _affiche(cellule.value, cellule.number_format or "")))

    def _vider(self, zone: _Zone) -> None:
        for ligne in sorted(zone.a_vider):
            cases = [zone.feuille.cell(ligne, c) for c in zone.colonnes]
            texte = " | ".join(_affiche(c.value, c.number_format or "") for c in cases[:4] if c.value not in (None, "") and not _texte_de_formule(c.value))
            for case in cases:
                if not isinstance(case, MergedCell) and not _texte_de_formule(case.value):
                    case.value = None
            self.bilan.retires.append(f"valeurs de « {texte} »")

    def _retirer(self, zone: _Zone, zones: list[_Zone]) -> None:
        self._vider(zone)
        restantes = {*zone.lignes_de.values(), *zone.a_vider}
        bloc = ""
        blocs_: dict[int, str] = {}
        for ligne in zone.lignes:  # « Chambre », écrit une fois, vaut pour les lignes d'en dessous.
            bloc = self.avant.get(id(zone.feuille.cell(ligne, zone.colonnes[0])), "") or bloc
            blocs_[ligne] = bloc
        # Les numéros d'origine ont suivi les ajouts : relire les lignes par ce qu'elles contiennent.
        for ligne in sorted((x for x in zone.lignes if x not in restantes), reverse=True):
            texte = " | ".join(t for c in zone.colonnes[:4] if (t := self.avant.get(id(zone.feuille.cell(ligne, c)), "")))
            if not texte:
                continue  # Une ligne prête à remplir, dont les formules ne montrent encore rien.
            # Le nom de la famille d'abord seul, puis avec elle : « Pains | Baguette », ou « Baguette ».
            if self.permis.retire(texte) or self.permis.retire(f"{texte} {blocs_.get(ligne, '')}"):
                if (bande := self._bande_libre(zone, ligne)) is None and zone.bande and any(
                        zone.feuille.cell(ligne, c).value not in (None, "") for c in range(1, zone.feuille.max_column + 1) if not zone.bande[0] <= c <= zone.bande[1]):
                    raise NonRetouchable("deux listes liées par une fusion : retirer cette ligne emporterait celle de l'autre liste", 1.0)
                self._decaler(zone.feuille, "ligne", ligne, zones, -1, colonnes=bande)
                self.bilan.retires.append(f"ligne « {texte} »")
            else:
                self.bilan.gardes.append(f"ligne « {texte} »")
        gardees = set(zone.colonnes_de.values())
        for colonne in sorted((x for x in zone.colonnes if x not in gardees), reverse=True):
            texte = _affiche(zone.feuille.cell(zone.entete, colonne).value)
            if isinstance(zone.feuille.cell(zone.entete, colonne).value, int | float):
                continue  # « 20 % », à côté des en-têtes : une valeur, pas une colonne.
            if zone.feuille.column_dimensions[get_column_letter(colonne)].hidden:
                continue  # Masquée : le modèle n'a pas à la recopier, et elle reste où elle est.
            if self.permis.retire(texte):
                self._decaler(zone.feuille, "colonne", colonne, zones, -1)
                self.bilan.retires.append(f"colonne « {texte} »")
            else:
                self.bilan.gardes.append(f"colonne « {texte} »")

    def _noter_les_orphelines(self, feuille: Any, axe: str, place: int, colonnes: tuple[int, int] | None = None) -> None:
        """« =F8+F13+F17 » quand la ligne 17 part, ou « =D4*TVA » quand part la ligne du taux : la formule ne sait plus quoi lire."""
        d = Decalage(feuille.title, axe == "ligne", place, -1, colonnes=colonnes)
        listes = [self.classeur.defined_names, *(f.defined_names for f in self.classeur.worksheets)]
        partis = [nom for noms in listes for nom, defini in noms.items() if d.perdue(defini.value or "", False)]
        nommes = re.compile(r"(?<![\w.])(?:" + "|".join(map(re.escape, partis)) + r")(?![\w.(!])", re.IGNORECASE) if partis else None
        for noms in listes:
            for nom in [x for x in noms if x in partis]:
                del noms[nom]
        for autre in self.classeur.worksheets:
            for rangee in autre.iter_rows():
                for cellule in rangee:
                    if not (isinstance(cellule.value, str) and cellule.value.startswith("=")):
                        continue
                    if autre is feuille and (cellule.row if axe == "ligne" else cellule.column) == place:
                        continue
                    if d.perdue(cellule.value, autre is feuille) or (nommes is not None and nommes.search(cellule.value)):
                        self.orphelines[id(cellule)] = cellule

    # -- accorder ce que le modèle écrit et ce que le classeur calcule

    def _accorder_les_calculs(self, zones: list[_Zone]) -> None:
        """Le classeur recalcule ses formules : ce qu'il trouvera est comparé à ce que le
        modèle a écrit. Une valeur demandée par la personne n'est jamais perdue en silence."""
        from app.services.retouche.calcul import Calcul, EnErreur

        calcul = Calcul(self.classeur)
        for cellule, propose, sienne in self.imitees.values():
            # La nouvelle ligne suit la formule du dessus si elle dit la même chose que le modèle.
            nombre, ratee = lire_un_nombre(propose), False
            try:
                valeur = calcul.valeur(cellule.parent, cellule.row, cellule.column)
            except EnErreur:
                valeur, ratee = "", True
            if not propose:
                if valeur == "" and self._calculee(cellule.parent, cellule.value) is None:
                    cellule.value = None  # Elle serait en erreur : la case reste vide, comme le modèle l'a laissée.
                continue
            if propose.startswith("="):
                autre = self._calculee(cellule.parent, sienne) if sienne else None
                # La formule proposée peut fabriquer un texte arrondi (« 67 % »).
                # Si le taux de la feuille affiche la même chose, il reste calculable.
                if (not ratee and isinstance(autre, str) and "%" in autre and "%" in cellule.number_format
                        and _meme_valeur(valeur, autre, lire_un_nombre(autre), cellule.number_format)):
                    continue
                if autre is not None and (ratee or autre != valeur) and not (
                        isinstance(autre, int | float) and isinstance(valeur, int | float) and abs(autre - valeur) < 0.006):
                    cellule.value = sienne
                continue
            if valeur is not None and not _meme_valeur(valeur, propose, nombre, cellule.number_format):
                _poser(cellule, propose)
        nombres = self.dictes
        ecrites: set[int] = set()
        for zone in zones:
            calcul = Calcul(self.classeur)
            for rang, ligne in sorted(zone.lignes_de.items()):
                nom = _nom_de_la_ligne(zone.propose.grille[rang])
                for b, colonne in zone.colonnes_de.items():
                    propose = zone.propose.grille[rang][b].strip()
                    cellule = zone.feuille.cell(ligne, colonne)
                    if not isinstance(cellule.value, str) or not cellule.value.startswith("="):
                        continue
                    if orpheline := id(cellule) in self.orphelines:
                        nouvelle = self._formule_sans_la_ligne(zone, zones, cellule, propose)
                    elif not propose or rang in zone.neuves or b in zone.colonnes_neuves:
                        continue
                    else:
                        nouvelle = self._valeur_voulue(calcul, zone, zones, cellule, propose, nombres)
                    if nouvelle is None:
                        continue
                    if not orpheline and not propose.startswith("="):
                        lu = lire_un_nombre(self.avant.get(id(cellule), ""))
                        avant = _montre(lu, cellule.number_format or "") if lu is not None else "calculé"
                        self.bilan.modifies.append((f"{nom} : {avant}" if nom else avant, propose))
                    cellule.value = nouvelle
                    ecrites.add(id(cellule))
                    calcul = Calcul(self.classeur)
                    if not orpheline and propose.startswith("="):
                        lu = lire_un_nombre(self.avant.get(id(cellule), ""))
                        ancien = _montre(lu, cellule.number_format or "") if lu is not None else "calculé"
                        self.bilan.modifies.append((f"{nom} : {ancien}",
                                                    self._resultat(calcul, cellule)))
                        self.bilan.calcules.append((nom or "une case", str(cellule.value), self.bilan.modifies[-1][1]))
        calcul = Calcul(self.classeur)
        for avant, nom, cellule in self.devenues:
            self.bilan.modifies.append((avant, self._resultat(calcul, cellule)))
            self.bilan.calcules.append((nom, str(cellule.value), self.bilan.modifies[-1][1]))
        self._dire_ce_qui_change(zones, calcul)
        if perdues := [c for i, c in self.orphelines.items() if isinstance(c.value, str) and c.value.startswith("=") and i not in ecrites]:
            raise NonRetouchable("une formule lisait la ligne retirée", 1.0, map(_en_mots, perdues))
        if self._en_erreur() > self.erreurs:
            raise NonRetouchable("formule en erreur dans la copie", 1.0, map(_en_mots, self.fautives) if self.bilan.retires else ())

    def _dire_ce_qui_change(self, zones: list[_Zone], calcul: Any) -> None:
        """« … et dis-moi ce que je gagne sur chaque pièce » : la marge est dans le fichier, que le modèle ne relit pas ; sa réponse l'oubliait."""
        from app.services.retouche.calcul import EnErreur

        for zone in zones:
            for rang, ligne in sorted(zone.lignes_de.items()):
                nom, dits = _nom_de_la_ligne(zone.propose.grille[rang]), []
                for colonne in zone.colonnes_de.values():
                    cellule = zone.feuille.cell(ligne, colonne)
                    if not _texte_de_formule(cellule.value):
                        continue
                    try:
                        valeur = calcul.valeur(zone.feuille, ligne, colonne)
                    except EnErreur:
                        continue
                    if not isinstance(valeur, int | float):
                        continue
                    format_ = cellule.number_format or ""
                    avant = lire_un_nombre(self.avant.get(id(cellule), "").replace("%", ""))
                    if avant is None or min(abs(avant - v) for v in ((valeur, valeur * 100) if "%" in format_ else (valeur,))) > max(0.006, 0.0006 * abs(valeur)):
                        dits.append(f"{zone.feuille.cell(zone.entete, colonne).value or 'total'} {_dit(valeur, format_)}")
                if dits and nom:
                    self.bilan.recalcules.append(f"{nom} : {', '.join(dits)}")

    @staticmethod
    def _resultat(calcul: Any, cellule: Any) -> str:
        from app.services.retouche.calcul import EnErreur

        try:
            return _montre(calcul.valeur(cellule.parent, cellule.row, cellule.column), cellule.number_format or "") or "recalculé"
        except EnErreur as erreur:
            return str(erreur)

    def _formule_sans_la_ligne(self, zone: _Zone, zones: list[_Zone], cellule: Any, propose: str) -> str:
        """La formule du modèle, si elle ne lit que ce que l'ancienne lisait déjà."""
        if not propose.startswith("="):
            raise NonRetouchable("une formule lisait la ligne retirée", 1.0, [_en_mots(cellule)])
        neuve = self._traduire(propose, zone, zones)
        avant = {(a.colonne, a.ligne, a.colonne_fin, a.ligne_fin) for a in adresses(cellule.value)}
        if not {(a.colonne, a.ligne, a.colonne_fin, a.ligne_fin) for a in adresses(neuve)} < avant:
            raise NonRetouchable("une formule lisait la ligne retirée", 1.0, [_en_mots(cellule)])
        return neuve

    def _valeur_voulue(self, calcul: Any, zone: _Zone, zones: list[_Zone], cellule: Any, propose: str, nombres: set[float]) -> Any:
        """Ce qui remplace une formule d'origine : seulement un nombre que la personne a
        donné, et que le recalcul du classeur ne rend pas déjà."""
        from app.services.retouche.calcul import EnErreur

        try:
            valeur = calcul.valeur(zone.feuille, cellule.row, cellule.column)
        except EnErreur:
            return None
        if valeur is None:
            return None
        if not propose.startswith("="):
            nombre = lire_un_nombre(propose)
            if _meme_valeur(valeur, propose, nombre, cellule.number_format):
                return None
            avant = self.avant.get(id(cellule), "")
            # Un prix dicté peut valoir l'ancien total. Le recopier à l'identique ne demande pas de figer la formule.
            change = nombre is not None and _affiche(nombre).casefold() != avant.casefold()
            if change and nombre is not None and {nombre, -nombre} & nombres:  # « Une remise de 100 € » s'écrit -100.
                return _valeur_a_ecrire(propose, cellule.number_format or "")
            if change and isinstance(valeur, int | float):
                nom = _nom_de_la_ligne(zone.propose.grille[_rang_de(zone, cellule.row)])
                self.bilan.ecarts.append((nom, propose, _dit(valeur, cellule.number_format or "")))
                self.bilan.formules_gardees.append((nom or "une case", propose, str(cellule.value)))
            elif nombre is not None and isinstance(valeur, int | float):
                # Le modèle recopie l'ancien prix de vente, que la formule du fichier vient de changer avec le prix d'achat.
                nom = next((cle(sans_marques(x)) for x in zone.propose.grille[_rang_de(zone, cellule.row)] if x.strip()), "")
                titre = _affiche(zone.feuille.cell(zone.entete, cellule.column).value)
                self.bilan.suivis.append((f"{titre} de {nom}" if titre and nom else nom or titre or "une case", _montre(nombre, cellule.number_format or ""),
                                          _montre(valeur, cellule.number_format or "")))
            return None
        try:
            neuve = self._traduire(propose, zone, zones)
        except NonRetouchable:
            return None
        if "%" in (cellule.number_format or ""):
            neuve = en_fraction(neuve)  # « 50,35 % et non 5040 % » : le même taux, écrit fois cent.
        if neuve == cellule.value or any(a.contient(cellule.column, cellule.row) for a in adresses(neuve) if a.feuille is None):
            return None
        try:
            autre = calcul.essayer(zone.feuille, neuve)
        except EnErreur:
            autre = None
        if not isinstance(autre, int | float) or not isinstance(valeur, int | float) or abs(autre - valeur) <= 0.005 * max(1, abs(valeur)):
            return None
        dits = {n for x in re.findall(r"(?<![A-Za-z$\d])\d+(?:[.,]\d+)?", propose) if (n := lire_un_nombre(x)) is not None}
        neuves = {zone.lignes_de[r] for r in zone.neuves}
        ajoutees = {zone.colonnes_de[b] for b in zone.colonnes_neuves}
        lues = [a for a in adresses(neuve) if a.feuille is None]
        if dits & nombres or any(not a.plage and (a.ligne in neuves or a.colonne in ajoutees) for a in lues):
            return neuve  # « Total TTC » qui part désormais du total après remise.
        if _meme_calcul_decale(neuve, str(cellule.value)):
            return None  # « =SUM(B5:D5) » pour « =SUM(B2:D2) » : le modèle a compté les lignes autrement, il n'annonce rien d'autre.
        self.bilan.ecarts.append((_nom_de_la_ligne(zone.propose.grille[_rang_de(zone, cellule.row)]),
                                  _dit(autre, cellule.number_format or ""), _dit(valeur, cellule.number_format or "")))
        return None

    def _en_erreur(self) -> int:
        """Combien de formules du classeur donnent une erreur. Garde au passage tous les nombres qu'il contient (`annonce`)."""
        from app.services.retouche.calcul import Calcul, EnErreur

        calcul, erreurs = Calcul(self.classeur), 0
        self.fautives = []
        self.bilan.valeurs_avant, self.bilan.valeurs = self.bilan.valeurs, []
        for feuille in self.classeur.worksheets:
            for rangee in feuille.iter_rows(max_row=min(feuille.max_row, _LIGNES_MAX)):
                for cellule in rangee:
                    lue = cellule.value
                    if isinstance(lue, str) and lue.startswith("="):
                        try:
                            lue = calcul.valeur(feuille, cellule.row, cellule.column)
                        except EnErreur:
                            erreurs += 1
                            self.fautives.append(cellule)
                    if isinstance(lue, int | float) and not isinstance(lue, bool):
                        self.bilan.valeurs.append(float(lue))
                    elif isinstance(lue, str):
                        # « Main d'œuvre : 65 € HT de l'heure », écrit dans une phrase : le montant annoncé est bien là.
                        self.bilan.valeurs += montants(lue).values()
        return erreurs

    # -- enregistrer

    def enregistrer(self, sortie: Path) -> None:
        """Les cases changées, dans les pièces du fichier d'origine. Chaque résultat montré est recalculé."""
        ecriture = Ecriture(self.chemin)
        for decalage in self.decalages:
            ecriture.decaler(decalage)
        for feuille in self.classeur.worksheets:
            if feuille.title not in self.titres:
                ecriture.feuille_neuve(feuille)
        resultats = self._resultats(ecriture)
        for feuille in self.classeur.worksheets:
            ecriture.feuille(feuille, self.origine, tout=bool(self.decalages), resultats=resultats)
            ecriture.fusions(feuille)
            ecriture.tableaux(feuille)
            for plage in feuille.conditional_formatting:
                for regle in plage.rules:
                    if id(regle) not in self.regles:
                        ecriture.regle(feuille, str(plage.sqref), regle)
            if feuille.title not in self.titres:
                for lettre, dimension in feuille.column_dimensions.items():
                    if dimension.width:
                        ecriture.largeur(feuille.title, column_index_from_string(lettre), dimension.width)
                for ligne, rangee in feuille.row_dimensions.items():
                    if rangee.height:
                        ecriture.hauteur(feuille.title, ligne, rangee.height)
        for case in self.a_elargir.values():
            if case.parent.column_dimensions[get_column_letter(case.column)].width:
                ecriture.largeur(case.parent.title, case.column, case.parent.column_dimensions[get_column_letter(case.column)].width)
        for case, hauteur in self.hauteurs.values():
            ecriture.hauteur(case.parent.title, case.row, hauteur)
        ecriture.enregistrer(sortie)

    def _resultats(self, ecriture: Ecriture) -> Callable[[Any], Any]:
        """Ce que montrera chaque formule : sa nouvelle valeur, None quand le moteur ne sait pas la
        calculer, Ellipsis quand rien de ce qu'elle lit n'a changé."""
        from app.services.retouche.calcul import Calcul, EnErreur

        cases = [c for f in self.classeur.worksheets for c in f._cells.values() if not isinstance(c, MergedCell)]
        touchees = {(c.parent.title, c.row, c.column) for c in cases if ecriture._differe(c, self.origine) or id(c) in self.a_recalculer}
        formules = {(c.parent.title, c.row, c.column): texte for c in cases if (texte := _texte_de_formule(c.value))}
        atteintes = set(formules) if self.decalages else (
            dependances(formules, touchees, list(self.classeur.defined_names)) | touchees if touchees else set())
        calcul = Calcul(self.classeur)

        def resultat(case: Any) -> Any:
            if (case.parent.title, case.row, case.column) not in atteintes:
                return Ellipsis
            try:
                if isinstance(case.value, ArrayFormula):
                    return calcul.essayer(case.parent, _texte_de_formule(case.value))
                return calcul.valeur(case.parent, case.row, case.column)
            except EnErreur as erreur:
                return str(erreur) if str(erreur).startswith("#") else None

        return resultat

    # -- une feuille de plus

    def _feuille_neuve(self, groupe: list[_Propose], zones: list[_Zone]) -> None:
        """« Ajoute une feuille avec les totaux » : écrite dans le classeur, à l'aspect de ses voisines."""
        nom = re.sub(r"[\[\]:*?/\\]", " ", groupe[0].nom).strip() or "Feuille"
        nom = nom if len(nom) <= 31 else nom[:32].rsplit(" ", 1)[0][:31]
        connus = {f.title.casefold() for f in self.classeur.worksheets}
        if nom.casefold() in connus:
            raise NonRetouchable("feuille déjà présente", 1.0)
        origines = [f for f in self.classeur.worksheets if f.title in self.calcule.sheetnames]
        feuille = self.classeur.create_sheet(nom)
        if len(groupe) == 1 and (soeur := self._soeur(groupe[0], zones)):
            self._comme_sa_soeur(feuille, groupe[0], soeur, zones)
            self.bilan.ajoutes.append(f"feuille « {nom} »")
            return
        modele = next((z for z in zones if z.lignes), None)
        # Sans ligne recopiée par le modèle, l'aspect vient de la première feuille.
        voisine, entete, premiere = (modele.feuille, modele.entete, modele.colonnes[0]) if modele else (origines[0], *_premier_entete(origines[0]))
        tetiere, corps = voisine.cell(entete, premiere), voisine.cell(entete + 1, premiere)
        neuves = []
        debut = min(p.debut for p in groupe)
        for propose in groupe:
            propose.tete = propose.debut
            largeur = len(propose.grille[0])
            zone = _Zone(feuille, propose, propose.tete - debut + 1, [r - debut + 1 for r in range(propose.debut + 1, propose.fin)],
                         list(range(1, largeur + 1)), {r: r - debut + 1 for r in range(propose.debut, propose.fin)}, {b: b + 1 for b in range(largeur)})
            zone.decalage = _decalage(propose)
            neuves.append(zone)
        toutes = [*zones, *neuves]
        self.zones_neuves += neuves
        for zone in neuves:
            for rang, ligne in zone.lignes_de.items():
                for b, colonne in zone.colonnes_de.items():
                    propose_, cellule = zone.propose.grille[rang][b].strip(), feuille.cell(ligne, colonne)
                    source = tetiere if ligne == zone.entete else corps
                    if source is not None:
                        _copier_l_aspect(source, cellule)
                    if ligne != zone.entete:
                        cellule.number_format = _format_de(
                            zone.propose.grille[zone.propose.tete][b], [zone.propose.grille[r][b] for r in range(zone.propose.tete + 1, zone.propose.fin)],
                            zone, zones)
                    if not propose_:
                        continue
                    if propose_.startswith("="):
                        cellule.value = self._traduire(propose_, zone, toutes)
                    else:
                        cellule.value = sans_marques(propose_) if ligne == zone.entete else _valeur_a_ecrire(propose_)
            for b, colonne in zone.colonnes_de.items():
                long = max(len(x) if not x.startswith("=") else 8 for r in range(zone.propose.debut, zone.propose.fin) if (x := zone.propose.grille[r][b]) is not None)
                lettre = get_column_letter(colonne)
                feuille.column_dimensions[lettre].width = max(feuille.column_dimensions[lettre].width or 0, min(40, long + 3))
        self._sans_division_par_zero(feuille)
        for zone in neuves:
            calculer_les_totaux(zone, origines, self._calculee, self.bilan)
        self.bilan.ajoutes.append(f"feuille « {nom} »")

    @staticmethod
    def _soeur(propose: _Propose, zones: list[_Zone]) -> _Zone | None:
        """« Janvier » après « Octobre, Novembre, Décembre » : la dernière feuille qui a les mêmes colonnes."""
        def titres(textes: list[str]) -> list[str]:
            return [cle(sans_marques(x)).casefold() for x in textes if x.strip()]

        return next((z for z in reversed(zones) if z.titree and len(z.colonnes_de) == len(z.propose.grille[0]) and titres(
            [str(z.feuille.cell(z.entete, c).value or "") for c in z.colonnes]) == titres(propose.grille[propose.debut])), None)

    def _comme_sa_soeur(self, feuille: Any, propose: _Propose, soeur: _Zone, zones: list[_Zone]) -> None:
        """La nouvelle feuille a le titre, la place, l'aspect et les calculs de sa sœur ; ses valeurs viennent du modèle."""
        modele, propose.tete = soeur.feuille, propose.debut
        ecart = soeur.entete - propose.tete
        zone = _Zone(feuille, propose, soeur.entete, [r + ecart for r in range(propose.debut + 1, propose.fin)],
                     list(soeur.colonnes_de.values()), {r: r + ecart for r in range(propose.debut, propose.fin)}, dict(soeur.colonnes_de))
        zone.decalage = _decalage(propose)
        self.zones_neuves.append(zone)
        noms = {cle(self._texte(modele, x, zone.colonnes[0])).casefold(): x for x in reversed(range(1, modele.max_row + 1))}
        derniere = soeur.entete + 1
        for rang, ligne in enumerate(propose.grille):
            place = rang + ecart
            if place < 1:
                continue
            nom = cle(sans_marques(ligne[0])).casefold()
            pareille = place if place <= soeur.entete else noms.get(nom, 0) if nom else 0
            source = pareille or (derniere if propose.debut < rang < propose.fin else place)
            if propose.debut < rang < propose.fin and not _RECAPITULATIF_RE.search(nom):
                derniere = source
            feuille.row_dimensions[place].height = modele.row_dimensions[source].height
            for colonne in range(1, modele.max_column + 1):
                _copier_l_aspect(modele.cell(source, colonne), feuille.cell(place, colonne))
            for b, colonne in zone.colonnes_de.items():
                propose_, case, sienne = ligne[b].strip(), feuille.cell(place, colonne), _texte_de_formule(modele.cell(source, colonne).value)
                if source == place and sienne and (not propose_ or propose_.startswith("=")) and all(a.feuille is None for a in adresses(sienne)):
                    case.value = sienne  # Le même calcul, à la même place.
                elif propose_.startswith("="):
                    case.value = self._traduire(propose_, zone, [*zones, *self.zones_neuves])
                elif propose_:
                    case.value = sans_marques(propose_) if rang <= propose.debut else _valeur_a_ecrire(propose_)
        for plage in modele.merged_cells.ranges:
            if plage.max_row <= soeur.entete:
                feuille.merge_cells(str(plage))
        for lettre, dimension in modele.column_dimensions.items():
            feuille.column_dimensions[lettre].width = dimension.width
        self._sans_division_par_zero(feuille)

    def _sans_division_par_zero(self, feuille: Any) -> None:
        """Une feuille de janvier encore vide : « recettes / séances » s'y lit vide, pas « #DIV/0! »."""
        from app.services.retouche.calcul import Calcul, EnErreur

        calcul = Calcul(self.classeur)
        for case in list(feuille._cells.values()):
            if not (formule := _texte_de_formule(case.value)) or not adresses(formule):
                continue  # « =1/0 » n'attend aucune valeur : elle est fausse.
            try:
                calcul.valeur(feuille, case.row, case.column)
            except EnErreur as erreur:
                if str(erreur) == "#DIV/0!":
                    case.value = f'=IFERROR({case.value[1:]},"")'

    def _calculee(self, feuille: Any, formule: str) -> Any:
        """Ce que donnerait cette formule, sans l'écrire."""
        from app.services.retouche.calcul import Calcul, EnErreur

        try:
            return Calcul(self.classeur).essayer(feuille, formule)
        except EnErreur:
            return None

    # -- décaler une feuille entière

    def _decaler(self, feuille: Any, axe: str, place: int, zones: list[_Zone], sens: int = 1,
                 *, lignes_etendues: frozenset[int] = frozenset(), colonnes: tuple[int, int] | None = None, tete: bool = False) -> None:
        """Insère (ou retire) une ligne ou une colonne, et tout ce qui s'y réfère suit. `colonnes` : dans cette liste-là seulement."""
        ligne = axe == "ligne"
        if sens < 0:
            self._noter_les_orphelines(feuille, axe, place, colonnes)
        cumuls = _lisent_jusqu_a_elles(feuille) if ligne and sens > 0 else {}
        fusions = [m.bounds for m in feuille.merged_cells.ranges]
        for plage in list(feuille.merged_cells.ranges):
            feuille.unmerge_cells(str(plage))
        tailles = feuille.row_dimensions if ligne else feuille.column_dimensions
        mesures = {}
        for cle_, dimension in list(tailles.items()):
            rang = cle_ if ligne else range_boundaries(f"{cle_}1:{cle_}1")[0]
            mesures[rang] = (dimension.height if ligne else dimension.width, dimension.hidden)
        if colonnes is not None:
            mesures = {}  # La hauteur d'une ligne vaut pour les deux listes.
            _glisser_les_cases(feuille, place, sens, colonnes)
        elif sens > 0:
            (feuille.insert_rows if ligne else feuille.insert_cols)(place)
        else:
            (feuille.delete_rows if ligne else feuille.delete_cols)(place)

        d = Decalage(feuille.title, ligne, place, sens, lignes_etendues, colonnes, tete)
        self.decalages.append(d)
        bouger, zone_de = d.bouger, d.zone

        for autre in self.classeur.worksheets:
            for rangee in autre.iter_rows():
                for cellule in rangee:
                    if isinstance(cellule.value, ArrayFormula):
                        cellule.value.text = d.formule(cellule.value.text or "", autre is feuille)
                        cellule.value.ref = zone_de(cellule.value.ref) or cellule.value.ref if autre is feuille else cellule.value.ref
                    if not (isinstance(cellule.value, str) and cellule.value.startswith("=")):
                        continue
                    sien = d if (glisse := cumuls.get(id(cellule))) is None else replace(d, stricte=True, tete=tete and not glisse)
                    suivie = sien.formule(cellule.value, autre is feuille)
                    if suivie != cellule.value:
                        self.a_recalculer[id(cellule)] = cellule
                    if self.origine.get(id(cellule), (None,))[0] == cellule.value:
                        # Elle n'a que suivi le déplacement : ce n'est pas une case changée.
                        self.origine[id(cellule)] = (suivie, *self.origine[id(cellule)][1:])
                    cellule.value = suivie
        for nom in self.classeur.defined_names.values():
            nom.value = d.formule(nom.value or "", False)

        for fusion in fusions:
            if (suivie := d.bornes(*fusion)) is None:
                continue
            a, b, e, h = suivie
            if (a, b) != (e, h):
                feuille.merge_cells(start_column=a, start_row=b, end_column=e, end_row=h)
        for rang in mesures:
            cle_ = rang if ligne else get_column_letter(rang)
            setattr(tailles[cle_], "height" if ligne else "width", None if ligne else 13)
            tailles[cle_].hidden = False
        for rang, (taille, cachee) in mesures.items():
            if sens < 0 and rang == place:
                continue
            nouveau = bouger(rang)
            cle_ = nouveau if ligne else get_column_letter(nouveau)
            if taille:
                setattr(tailles[cle_], "height" if ligne else "width", taille)
            tailles[cle_].hidden = cachee

        regles = feuille.conditional_formatting
        anciennes = [(str(x.sqref), list(x.rules)) for x in regles]
        feuille.conditional_formatting = type(regles)()
        for plage, liste in anciennes:
            for regle in liste if zone_de(plage) else []:
                regle.formula = [d.regle(str(x), True, zone_de(plage)) for x in regle.formula or []]
                feuille.conditional_formatting.add(zone_de(plage), regle)
        for validation in feuille.data_validations.dataValidation:
            validation.sqref = MultiCellRange(zone_de(str(validation.sqref)))
        feuille.data_validations.dataValidation = [x for x in feuille.data_validations.dataValidation if str(x.sqref)]
        for tableau in feuille.tables.values():
            avant = tableau.ref
            tableau.ref = zone_de(avant)
            if tableau.autoFilter is not None:
                tableau.autoFilter.ref = zone_de(tableau.autoFilter.ref or avant)
            if not ligne:
                _suivre_les_colonnes(tableau, avant, place, sens)
        if feuille.auto_filter.ref:
            feuille.auto_filter.ref = zone_de(feuille.auto_filter.ref) or None
        if feuille.print_area:
            feuille.print_area = [z for x in str(feuille.print_area).split(",") if (z := zone_de(x.split("!")[-1].replace("$", "")))]
        for zone in zones:
            if zone.feuille is not feuille or not (d.touche(zone.colonnes[0]) and d.touche(zone.colonnes[-1])):
                continue
            if ligne:
                zone.entete = bouger(zone.entete)
                zone.lignes = [bouger(x) for x in zone.lignes if sens > 0 or x != place]
                zone.lignes_de = {r: bouger(x) for r, x in zone.lignes_de.items()}
            else:
                zone.colonnes = [bouger(x) for x in zone.colonnes if sens > 0 or x != place]
                zone.colonnes_de = {r: bouger(x) for r, x in zone.colonnes_de.items()}
                if zone.bande:
                    zone.bande = bouger(zone.bande[0]), bouger(zone.bande[1], True)


def _lisent_jusqu_a_elles(feuille: Any) -> dict[int, bool]:
    """Un cumul (« =SUM($F$2:F6) », ligne 6) et une moyenne glissante (« =AVERAGE(F4:F6) ») s'arrêtent à leur ligne : la ligne ajoutée dessous
    n'y entre pas. Vrai pour la seconde, dont le début glisse aussi. « =F6/SUM($F$2:$F$6) », une part du total, n'en est pas."""
    def jusqu_a(ligne: int, colonne: int) -> list[Any]:
        case = feuille._cells.get((ligne, colonne))
        return [a for a in adresses(_texte_de_formule(case.value) if case is not None else "")
                if a.plage and a.feuille is None and a.ligne_fin == ligne and not a.fin_fixe and (a.ligne < ligne or a.fixe)]

    trouvees = {}
    for (ligne, colonne), case in list(feuille._cells.items()):
        if siennes := jusqu_a(ligne, colonne):
            if all(a.fixe for a in siennes):
                trouvees[id(case)] = False
            elif jusqu_a(ligne - 1, colonne) or jusqu_a(ligne + 1, colonne):
                trouvees[id(case)] = True
    return trouvees


def _glisser_les_cases(feuille: Any, place: int, sens: int, colonnes: tuple[int, int]) -> None:
    """« Insérer des cellules, décaler vers le bas », dans les colonnes d'une seule liste."""
    fin = feuille.max_row
    if sens < 0:
        for colonne in range(colonnes[0], colonnes[1] + 1):
            feuille._cells.pop((place, colonne), None)
        place += 1
    if place <= fin:
        feuille.move_range(f"{get_column_letter(colonnes[0])}{place}:{get_column_letter(colonnes[1])}{fin}", rows=sens)


def _fond(cellule: Any) -> str:
    fond = cellule.fill
    return f"{fond.fgColor.rgb}/{fond.fgColor.theme}" if fond is not None and fond.fill_type else ""


def _colonne_a_imiter(feuille: Any, lignes: list[int], colonnes: list[int], apres: int) -> int:
    """« Ajoute la marge » après une colonne « État » verte, jaune et rouge : une marge en rouge se lirait comme une alerte. La colonne
    neuve prend l'aspect de la première, vers la gauche, qui a le fond ordinaire de chaque ligne."""
    ordinaires = {x: Counter(_fond(feuille.cell(x, c)) for c in colonnes if c <= apres).most_common(1)[0][0] for x in lignes}
    return next((c for c in sorted((c for c in colonnes if c <= apres), reverse=True)
                 if 2 * sum(_fond(feuille.cell(x, c)) == ordinaires[x] for x in lignes) >= len(lignes)), apres)


def _contenu(feuille: Any, ligne: int, colonne: int) -> Any:
    return feuille.cell(ligne, colonne).value


def _suivre_les_colonnes(tableau: Any, avant: str, place: int, sens: int) -> None:
    """Un tableau nommé décrit chacune de ses colonnes : une de plus, ou une de moins."""
    debut, _, fin, _ = range_boundaries(avant)
    rang = place - debut
    if sens < 0 and 0 <= rang <= fin - debut:
        del tableau.tableColumns[rang]
    elif sens > 0 and 0 < rang <= fin - debut + 1:
        neuve = TableColumn(id=1 + max(c.id for c in tableau.tableColumns), name=f"Colonne {place}")
        tableau.tableColumns = [*tableau.tableColumns[:rang], neuve, *tableau.tableColumns[rang:]]


def _texte_de_formule(valeur: Any) -> str:
    if isinstance(valeur, ArrayFormula):
        texte = valeur.text or ""
        return texte if texte.startswith("=") else f"={texte}"
    return valeur if isinstance(valeur, str) and valeur.startswith("=") else ""


def _en_mots(cellule: Any) -> str:
    """« Le Pigeonnier, 12 au 15 mars », feuille Réservations : le modèle lit des lignes, pas des adresses."""
    nom = _nom_de_la_ligne([str(c.value) for c in cellule.parent[cellule.row] if isinstance(c.value, str)])
    return f"« {nom or cellule.coordinate} » (feuille {cellule.parent.title})"


def _nom_de_la_ligne(textes: list[str]) -> str:
    return " ".join(x for x in textes if x and not x.startswith("=") and lire_un_nombre(x) is None)[:60]


def _premier_entete(feuille: Any) -> tuple[int, int]:
    for rangee in feuille.iter_rows(max_row=min(feuille.max_row, 40)):
        pleines = [c for c in rangee if isinstance(c.value, str)]
        if len(pleines) >= 2:
            return pleines[0].row, pleines[0].column
    return 1, 1


def _rang_de(zone: _Zone, ligne: int) -> int:
    return next(r for r, x in zone.lignes_de.items() if x == ligne)


def _meme_valeur(valeur: Any, propose: str, nombre: float | None, format_: str | None) -> bool:
    """La valeur recalculée et celle du modèle, à l'arrondi de ce qu'il a écrit."""
    if isinstance(valeur, int | float) and not isinstance(valeur, bool):
        if (heure := lire_une_heure(propose)) is not None and est_une_heure(format_):
            proche: bool = abs(float(valeur) - en_jours(heure)) < 1 / 2000  # À la minute près.
            return proche
        if jour := _DATE_RE.match(_jour(propose.strip())):
            return (datetime(int(jour[3]), int(jour[2]), int(jour[1])) - datetime(1899, 12, 30)).days == int(valeur)
    if nombre is None or not isinstance(valeur, int | float) or isinstance(valeur, bool):
        egales: bool = cle(str(valeur)).casefold() == cle(propose).casefold()
        return egales
    pourcent = "%" in (format_ or "") and "%" in propose
    return _arrondi_de(float(valeur), nombre / 100 if pourcent else nombre, propose, pourcent)


def _decalage(propose: _Propose) -> int:
    """Le modèle compte parfois ses lignes comme s'il y avait un titre au-dessus :
    « =C3*D3 » sur la première ligne, écrite en ligne 2. L'écart est le même
    partout ; sans formule de ligne, le début des sommes le dit. Un écart qui
    varie n'est pas corrigé : la vérification à l'écriture refuse."""
    ecarts: list[int] = []
    sommes: list[int] = []
    for rang in range(propose.tete + 1, propose.fin):
        for b, texte in enumerate(propose.grille[rang], 1):
            if not texte.strip().startswith("="):
                continue
            lues = [a for a in adresses(texte) if a.feuille is None and not a.fixe]
            # « =C2*0.8 », écrite en C3, lit bien la ligne du dessus : ce n'est pas un écart de compte.
            simples = {a.ligne for a in lues if not a.plage and a.colonne != b}
            if len(simples) == 1:
                ecarts.append(rang + 1 - simples.pop())
            sommes += [propose.tete + 2 - a.ligne for a in lues if a.plage and a.ligne_fin - a.ligne + 1 == rang - propose.tete - 1]
    lus = ecarts or sommes
    return lus[0] if lus and len(set(lus)) == 1 else 0


def _copier_l_aspect(source: Any, cible: Any) -> None:
    if isinstance(cible, MergedCell) or not source.has_style:
        return
    cible._style = copy.copy(source._style)


def _jour(texte: str) -> str:
    """« 2027-01-05 00:00:00 », tel que lu dans le fichier, s'écrit 05/01/2027."""
    iso = _DATE_ISO_RE.match(texte)
    return f"{iso[3]}/{iso[2]}/{iso[1]}" if iso else texte


def _instant(texte: str) -> datetime | None:
    """« 2025-12-01 20:13:04 », une date et son heure telles que lues dans le fichier."""
    if not (lu := _INSTANT_RE.match(sans_marques(texte).strip())):
        return None
    try:
        return datetime(*(int(x or 0) for x in lu.groups()))  # type: ignore[arg-type]
    except ValueError:
        return None


def _est_un_resultat(texte: str) -> bool:
    """Ce qu'une formule peut montrer : un nombre, un montant, une heure, une durée."""
    return texte.startswith("=") or lire_un_nombre(texte) is not None or lire_une_heure(texte) is not None


def _valeur_lue(texte: str) -> str:
    texte = _jour(sans_marques(texte).strip())
    if (instant := _instant(texte)) is not None:
        return f"{instant:%d/%m/%Y}"
    if (heure := lire_une_heure(texte)) is not None:
        return heure_affichee(heure) or texte
    if (ecrite := _DATE_RE.match(texte)):
        return f"{int(ecrite[1]):02d}/{int(ecrite[2]):02d}/{ecrite[3]}"
    nombre = lire_un_nombre(texte)
    return cle(texte) if nombre is None else _affiche(nombre)


def _valeur_a_ecrire(texte: str, format_: str = "") -> Any:
    """Le texte du modèle, dans le genre de sa case : « 04 92 00 33 33 » au format d'un téléphone est un
    nombre, « 8 h 30 » au format d'une heure est une heure."""
    texte = _jour(sans_marques(texte).strip())
    if jour := _DATE_RE.match(texte):
        return datetime(int(jour[3]), int(jour[2]), int(jour[1]))
    if _TELEPHONE_COLLE_RE.match(texte):
        return texte
    if (instant := _instant(texte)) is not None:
        return instant
    if est_une_heure(format_) and (heure := lire_une_heure(texte)) is not None:
        return heure
    if masque_de_chiffres(1, format_) is not None and re.fullmatch(r"[\d\s\u00a0\u202f/.-]+", texte):
        return int(re.sub(r"\D", "", texte))
    nombre = lire_un_nombre(texte)
    if nombre is None or re.match(r"^0\d", texte):
        return texte
    if texte.endswith("%"):
        return nombre / 100
    return int(nombre) if nombre.is_integer() else nombre


def _poser(cellule: Any, propose: str) -> None:
    """Écrit la valeur ; une case sans format prend celui de ce qui s'y écrit (« 12 % », « 450 € », une date)."""
    format_ = cellule.number_format or "General"
    cellule.value = _valeur_a_ecrire(propose, format_)
    if format_ != "General":
        return
    if isinstance(cellule.value, datetime):
        cellule.number_format = "dd/mm/yyyy hh:mm" if cellule.value.hour or cellule.value.minute else "dd/mm/yyyy"
    elif isinstance(cellule.value, int | float):
        lu = sans_marques(propose).strip()
        if lu.endswith("%"):
            cellule.number_format = "0.0%" if re.search(r"[.,]\d", lu) else "0%"
        elif "€" in lu:
            cellule.number_format = FORMAT_EUROS_CENTIMES


def _arrondi_de(exacte: float, lue: float, ecrite: str, pourcent: bool) -> bool:
    decimales = len(re.split(r"[.,]", re.sub(r"[^\d.,]", "", ecrite))[-1]) if re.search(r"[.,]\d+\D*$", ecrite) else 0
    echelle = 100 if pourcent else 1
    # Au demi près, dans les deux sens : Excel montre 56,25 en « 56,3 », Python l'arrondit à 56,2.
    demi: float = 0.5 / 10 ** decimales
    return abs(exacte - lue) * echelle <= demi + 1e-9


def _format_de(entete: str, valeurs: list[str], zone: _Zone, voisines: Sequence[_Zone] = ()) -> str:
    """Le format d'une colonne nouvelle : son titre et ses valeurs le disent."""
    dit = cle(entete).casefold()
    if any(v.strip().endswith("%") for v in valeurs) or re.search(r"%|\btaux\b|pourcent", dit):
        return "0.0%"
    if any(_DATE_RE.match(v.strip()) for v in valeurs):
        return "dd/mm/yyyy"
    monnaie = next((f for z in (zone, *voisines) for ligne in z.lignes for c in z.colonnes
                    if "€" in (f := z.feuille.cell(ligne, c).number_format or "")), None)
    if re.search(r"€|\b(?:prix|montant|marge|co[uû]t|tva|ht|ttc|salaire|chiffre d'affaires|ca)\b", dit) or any("€" in v for v in valeurs):
        return monnaie or FORMAT_EUROS_CENTIMES
    if monnaie and re.search(r"\b(?:total|valeur)\b", dit) and zone.lignes and any(
            "€" in (zone.feuille.cell(zone.lignes[0], c).number_format or "") for c in zone.colonnes):
        return monnaie  # « Total » d'un tableau de montants, pas d'un relevé d'heures.
    return "General"


def retoucher_classeur(chemin: Path, contenu: str, sortie: Path, *, permis: Permis | None = None) -> Bilan:
    copie = _Copie(chemin, permis or Permis())
    bilan = copie.reporter(remettre_en_feuilles(contenu, copie.classeur))
    copie.enregistrer(sortie)
    return bilan
