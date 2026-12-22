"""Reporter les différences d'un tableau dans un classeur existant.

Le modèle écrit un tableau par feuille, en-tête en ligne 1. Le moteur retrouve
ce tableau dans le classeur (où qu'il commence), puis reporte les valeurs
changées, les lignes et les colonnes ajoutées. Les formules d'origine restent ;
celles du modèle sont traduites vers les adresses du classeur.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from app.services.retouche.calcul import valeurs_manquantes
from app.services.retouche.commun import (
    Bilan,
    NonRetouchable,
    Permis,
    aligner,
    blocs,
    cle,
    ressemblance,
    sans_marques,
)
from app.services.retouche.formules import AdresseInconnue, adresses, transformer
from app.services.retouche.recapitulatif import calculer_les_totaux
from app.services.skills.formules_tableur import FORMAT_EUROS_CENTIMES
from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.utils import get_column_letter, range_boundaries
from openpyxl.worksheet.cell_range import MultiCellRange
from openpyxl.worksheet.formula import ArrayFormula

_FEUILLE_RE = re.compile(r"^(?:feuille|onglet)\s*(?:\d+\s*)?[:–-]\s*", re.IGNORECASE)
_NOMBRE_RE = re.compile(r"^(?P<signe>[-–+]?)\s*(?P<n>\d[\d\s\u00a0\u202f.,]*)\s*(?P<unite>€|euros?|%|[A-Za-zÀ-ÿ²³/]{0,8})$")
_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_DATE_ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T]00:00(?::00)?)?$")
_LIGNES_MAX, _COLONNES_MAX = 5000, 80
_RECAPITULATIF_RE = re.compile(r"\b(?:sous-total|total|remise|rabais|escompte|tva|ttc|net|acompte|solde|reste|cumul)\b", re.IGNORECASE)
#: Ce que la copie ne sait pas reprendre, et comment le dire.
_PERTES = (("xl/ctrlProps/", "les boutons et cases à cocher"), ("xl/slicers/", "les segments"),
           ("xl/diagrams/", "les schémas SmartArt"), ("xl/threadedComments/", "les fils de commentaires"))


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
    colonnes_neuves: set[int] = field(default_factory=set)


def _proposes(contenu: str) -> tuple[list[_Propose], list[tuple[str, str]]]:
    """Les tableaux proposés, et les textes seuls (titre, note) avec leur feuille."""
    lus: list[_Propose] = []
    seuls: list[tuple[str, str]] = []
    nom = annonce = ""
    for bloc in blocs(contenu):
        if bloc.genre == "titre":
            nom, annonce = _FEUILLE_RE.sub("", sans_marques(bloc.texte)).strip(), ""
        elif bloc.genre == "texte":
            annonce = _FEUILLE_RE.sub("", sans_marques(bloc.texte)).strip()
        if bloc.genre != "tableau":
            continue
        if annonce and len(annonce) <= 31 and not annonce.endswith((".", ":")) and not annonce.startswith("["):
            nom = annonce  # « Tarifs », seul sur sa ligne au-dessus du second tableau.
        annonce = ""
        largeur = max(len(x) for x in bloc.lignes)
        grille = [[*x, *[""] * (largeur - len(x))] for x in bloc.lignes]
        remplies = [[x for x in ligne if x.strip()] for ligne in grille]
        debut = 0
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
        return _affiche(valeur, format_).replace(".", ",")
    return valeur.strip() if isinstance(valeur, str) else _affiche(valeur, format_)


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
        self.classeur = load_workbook(chemin)
        self.calcule = load_workbook(chemin, data_only=True)
        for (feuille, ligne, colonne), valeur in valeurs_manquantes(chemin).items():
            self.calcule[feuille].cell(ligne, colonne).value = valeur
        self.permis = permis
        self.bilan = Bilan()
        #: Cases d'une ligne ajoutée qui suivent la formule du dessus, et ce que le modèle y écrivait.
        self.imitees: dict[int, tuple[Any, str]] = {}
        #: Ce que chaque case montrait avant la retouche ; elle peut changer de place.
        self.avant: dict[int, str] = {}
        #: Combien de ses formules étaient déjà en erreur.
        self.erreurs = 0
        #: Formules qui lisaient une ligne ou une colonne retirée.
        self.orphelines: dict[int, Any] = {}
        with ZipFile(chemin) as archive:
            noms = archive.namelist()
            perdus = [dit for debut, dit in _PERTES if any(n.startswith(debut) for n in noms)]
            if any(n.startswith("xl/worksheets/sheet") and b"sparklineGroups" in archive.read(n) for n in noms):
                perdus.append("les courbes dans les cellules")
        if perdus:
            self.bilan.avis.append(f"Non repris dans la copie : {', '.join(perdus)}.")

    # -- lire

    def _texte(self, feuille: Any, ligne: int, colonne: int) -> str:
        cellule = self.calcule[feuille.title].cell(ligne, colonne)
        return _affiche(cellule.value, cellule.number_format or "")

    def _zone(self, propose: _Propose) -> _Zone:
        meilleure: tuple[float, Any, int, dict[int, int], int] | None = None
        tetes = [r for r in range(propose.debut, min(propose.fin, propose.debut + 8))
                 if sum(bool(t.strip()) for t in propose.grille[r]) >= min(2, len(propose.grille[r]))]
        for feuille in self.classeur.worksheets:
            for ligne in range(1, min(feuille.max_row, 200) + 1):
                textes = {c: self._texte(feuille, ligne, c) for c in range(1, min(feuille.max_column, _COLONNES_MAX) + 1)}
                pleines = [c for c, t in textes.items() if t]
                if len(pleines) < 2 and len(propose.grille[0]) > 1:
                    continue
                for tete in tetes:
                    couples = aligner([textes[c] for c in pleines], propose.grille[tete], _sans_unite, _note_d_entete)
                    couples = [(a, b) for a, b in couples if propose.grille[tete][b].strip()]
                    note = 2 * len(couples) / (len(pleines) + sum(bool(t.strip()) for t in propose.grille[tete]))
                    note += 0.05 if cle(propose.nom).casefold() == feuille.title.casefold() else 0
                    if len(couples) >= max(1, len(pleines) / 2) and (meilleure is None or note > meilleure[0] + 1e-9):
                        meilleure = (note, feuille, ligne, {b: pleines[a] for a, b in couples}, tete)
        if meilleure is None or meilleure[0] < 0.5:
            raise NonRetouchable("tableau introuvable dans le classeur")
        note, feuille, entete, colonnes_de, propose.tete = meilleure
        if len(ecarts := {c - b for b, c in colonnes_de.items()}) == 1:
            # « Taux de TVA | 20 % » dans la ligne d'en-tête : un nombre qui change garde sa colonne.
            place = ecarts.pop()
            for b, titre in enumerate(propose.grille[propose.tete]):
                if titre.strip() and b not in colonnes_de and b + place > 0 and isinstance(feuille.cell(entete, b + place).value, int | float):
                    colonnes_de[b] = b + place
        colonnes = [c for c in range(1, feuille.max_column + 1) if self._texte(feuille, entete, c)]
        lignes = []
        for ligne in range(entete + 1, feuille.max_row + 1):
            if not any(self._remplie(feuille, ligne, c) for c in colonnes):
                break
            lignes.append(ligne)
            if len(lignes) > _LIGNES_MAX:
                raise NonRetouchable("tableau trop long")
        titres = [feuille.cell(entete, c).value for c in colonnes_de.values()]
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
        return zones

    def _dessous(self, zone: _Zone, zones: list[_Zone]) -> list[int]:
        """Toutes les lignes écrites sous l'en-tête, jusqu'au tableau suivant."""
        fin = min((z.entete for z in zones if z.feuille is zone.feuille and z.entete > zone.entete), default=zone.feuille.max_row + 1)
        return [ligne for ligne in range(zone.entete + 1, min(fin, zone.entete + _LIGNES_MAX))
                if any(self._remplie(zone.feuille, ligne, c) for c in range(1, min(zone.feuille.max_column, _COLONNES_MAX) + 1))]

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
            return "\u0001".join("=" if b in calculees and (x.startswith("=") or lire_un_nombre(x) is not None) else x
                                 for b, x in zip(reperes, textes, strict=True)).casefold()

        def ancienne(ligne: int) -> list[str]:
            return [self._texte(zone.feuille, ligne, zone.colonnes_de[b]) for b in reperes]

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
        bornes = [(-1, -1), *paires, (len(vieilles), len(neuves))]
        for (a0, b0), (a1, b1) in zip(bornes, bornes[1:], strict=False):
            if a1 - a0 == b1 - b0:
                paires += [(a, b) for a, b in zip(range(a0 + 1, a1), range(b0 + 1, b1), strict=True)
                           if {x.casefold() for x in vieilles[a] if x} & {x.casefold() for x in neuves[b] if x}]
        for a, b in paires:
            zone.lignes_de[b + debut] = dessous[a]
        # Ce qui suit la dernière ligne retrouvée (une note, un autre bloc) n'est pas de ce tableau.
        derniere = max([*(dessous[a] for a, _ in paires), *zone.lignes[:contigues]], default=zone.entete)
        zone.lignes = [x for x in dessous if x <= derniere]
        return len(paires) / len(zone.lignes) if zone.lignes else 1.0

    # -- reporter

    def reporter(self, contenu: str) -> Bilan:
        proposes, seuls = _proposes(contenu)
        if not proposes:
            raise NonRetouchable("aucun tableau proposé")
        zones, a_creer = self._placer(proposes)
        for zone in zones:
            self.avant |= {id(zone.feuille.cell(x, c)): self._texte(zone.feuille, x, c) for x in [zone.entete, *zone.lignes] for c in zone.colonnes}
        self.erreurs = self._en_erreur()
        for nom, texte in seuls:
            self._texte_seul(nom, texte)
        for zone in zones:
            self._ajouter_les_colonnes(zone, zones)
            self._ajouter_les_lignes(zone, zones)
        for zone in zones:
            zone.decalage = _decalage(zone.propose)
        for zone in zones:
            self._remplir(zone, zones)
        for zone in zones:
            self._retirer(zone, zones)
        for groupe in a_creer:
            self._feuille_neuve(groupe, zones)
        self._accorder_les_calculs(zones)
        for zone in zones:
            for rang in zone.neuves:
                for colonne in zone.colonnes_de.values():
                    self._loger(zone.feuille.cell(zone.lignes_de[rang], colonne))
        self._mettre_en_valeur(contenu, zones)
        return self.bilan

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
                raise NonRetouchable("tableau introuvable dans le classeur")
            if deja:
                raise NonRetouchable("deux tableaux pour un seul du classeur")
            zones += trouvees
        if not zones and not self.permis.feuille:
            raise NonRetouchable("tableau introuvable dans le classeur")
        for zone in zones:
            retrouvees = self._rapprocher_les_lignes(zone, zones)
            if retrouvees < 0.5:
                raise NonRetouchable("lignes trop différentes de l'original", retrouvees)
        return zones, a_creer

    def _mettre_en_valeur(self, contenu: str, zones: list[_Zone]) -> None:
        from app.services.skills.habillage_classeur import retoucher_l_aspect

        poses = [_Pose(z.feuille.title, ligne, genre) for z in zones for genre, lignes in (
            ("entete", [z.entete]), ("donnee", sorted({*z.lignes, *z.lignes_de.values()} - {z.entete}))) for ligne in lignes]
        for mot in self.permis.mises_en_valeur(contenu):
            if retoucher_l_aspect(self.classeur, poses, {"mots": [mot]}):
                self.bilan.aspects.append(mot["texte"])

    def _texte_seul(self, nom: str, texte: str) -> None:
        """Un titre ou une note recopiés : rien à faire, ou le mot que la personne change."""
        feuilles = [f for f in self.classeur.worksheets if f.title.casefold() == nom.casefold()] or self.classeur.worksheets
        cases = [c for f in feuilles for rang in f.iter_rows() for c in rang
                 if isinstance(c.value, str) and not c.value.startswith("=")]
        if any(cle(c.value) == cle(texte) for c in cases):
            return
        proches = [(ressemblance(cle(c.value), cle(texte)), -r) for r, c in enumerate(cases)]
        note, rang = max(proches, default=(0.0, 0))
        if note >= 0.5 and self.permis.renomme(cases[-rang].value, texte):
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
            if any(z.feuille is zone.feuille and z is not zone and z.entete > zone.entete for z in zones) or any(
                    zone.feuille.cell(ligne, c).value not in (None, "")
                    for ligne in range(apres + 1, zone.feuille.max_row + 1) for c in range(1, zone.feuille.max_column + 1)):
                self._decaler(zone.feuille, "ligne", apres + 1, zones)
            place = apres + 1
            modele = apres + 2 if avant_le_suivant else apres if apres != zone.entete else (zone.lignes_de.get(rang + 1) or apres + 2)
            for colonne in range(1, zone.feuille.max_column + 1):
                _copier_l_aspect(zone.feuille.cell(modele, colonne), zone.feuille.cell(place, colonne))
            if (hauteur := zone.feuille.row_dimensions[modele].height) and modele != zone.entete:
                zone.feuille.row_dimensions[place].height = hauteur
            zone.lignes_de[rang] = place
            zone.neuves.add(rang)
            self.bilan.ajoutes.append("ligne « " + " | ".join(x for x in zone.propose.grille[rang] if x and not x.startswith("="))[:120] + " »")

    def _ajouter_les_colonnes(self, zone: _Zone, zones: list[_Zone]) -> None:
        feuille = zone.feuille
        for b, titre in enumerate(zone.propose.grille[zone.propose.tete]):
            if b in zone.colonnes_de or not titre.strip():
                continue
            apres = max((zone.colonnes_de[c] for c in zone.colonnes_de if c < b), default=0)
            if apres == 0:
                raise NonRetouchable("colonne à ajouter avant la première")
            occupee = any(self._remplie(feuille, ligne, c) or not isinstance(feuille.cell(ligne, c), MergedCell) and
                          feuille.cell(ligne, c).value not in (None, "")
                          for ligne in range(1, feuille.max_row + 1) for c in range(apres + 1, feuille.max_column + 1))
            if occupee:
                self._decaler(feuille, "colonne", apres + 1, zones)
            for ligne in range(1, feuille.max_row + 1):
                if zone.entete <= ligne <= max([zone.entete, *zone.lignes]):
                    _copier_l_aspect(feuille.cell(ligne, apres), feuille.cell(ligne, apres + 1))
            largeur = feuille.column_dimensions[get_column_letter(apres)].width
            feuille.column_dimensions[get_column_letter(apres + 1)].width = max(largeur or 0, min(28, len(titre) + 3))
            for plage in [m for m in feuille.merged_cells.ranges if m.max_col == apres and m.max_row < zone.entete and m.min_col < apres]:
                feuille.unmerge_cells(str(plage))
                feuille.merge_cells(start_row=plage.min_row, end_row=plage.max_row, start_column=plage.min_col, end_column=apres + 1)
            zone.colonnes_de[b] = apres + 1
            zone.colonnes_neuves.add(b)
            self.bilan.ajoutes.append(f"colonne « {sans_marques(titre)} »")

    def _remplir(self, zone: _Zone, zones: list[_Zone]) -> None:
        for rang, ligne in sorted(zone.lignes_de.items()):
            for b, colonne in zone.colonnes_de.items():
                propose = zone.propose.grille[rang][b].strip()
                cellule = zone.feuille.cell(ligne, colonne)
                if isinstance(cellule, MergedCell):
                    continue
                neuve = rang in zone.neuves or b in zone.colonnes_neuves
                if rang <= zone.propose.tete:
                    if (propose and not neuve and isinstance(cellule.value, int | float) and not isinstance(cellule.value, bool)
                            and self._meme_rang(zone, rang, ligne)):
                        self._changer(zone, zones, rang, cellule, propose)  # « Taux de TVA | 20 % », à côté des en-têtes.
                    elif (neuve and rang == zone.propose.tete) or (
                            propose and isinstance(cellule.value, str) and not cellule.value.startswith("=")
                            and self.permis.renomme(cellule.value, propose)):
                        if not neuve:
                            self.bilan.modifies.append((_affiche(cellule.value), sans_marques(propose)))
                        cellule.value = sans_marques(propose)
                    continue
                if not propose or (not neuve and cellule.value in (None, "") and self._ecrit_a_cote(zone, ligne, propose)):
                    continue
                if neuve:
                    self._ecrire_neuve(zone, zones, rang, b, cellule, propose)
                else:
                    self._changer(zone, zones, rang, cellule, propose)

    def _ecrit_a_cote(self, zone: _Zone, ligne: int, propose: str) -> bool:
        """« Lot 1 - Préparation » recopié dans la colonne voisine : la ligne le porte déjà."""
        voulu = _valeur_lue(propose).casefold()
        return any(self._texte_actuel(zone.feuille.cell(x, c)).casefold() == voulu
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
        if propose.startswith("="):
            self._ecrire_la_formule(zone, zones, cellule, propose)
            return
        format_ = cellule.number_format or ""
        if _valeur_lue(propose).casefold() == _affiche(actuelle, format_).casefold():
            return
        nombre = lire_un_nombre(propose)
        if isinstance(actuelle, int | float) and not isinstance(actuelle, bool) and nombre is not None:
            nouvelle = nombre / 100 if "%" in format_ and "%" in propose else nombre
            # Une valeur montrée arrondie (« 38,5 % ») n'est pas une correction.
            if _arrondi_de(float(actuelle), nouvelle, propose, "%" in format_):
                return
            cellule.value = int(nouvelle) if float(nouvelle).is_integer() else nouvelle
        elif isinstance(actuelle, datetime | date) and (jour := _DATE_RE.match(_jour(propose))):
            cellule.value = datetime(int(jour[3]), int(jour[2]), int(jour[1]))
        else:
            cellule.value = _valeur_a_ecrire(propose)
        avant = _montre(actuelle, format_) or "vide"
        self.bilan.modifies.append((f"{nom} : {avant}" if nom else avant, _montre(cellule.value, format_) if "€" in format_ else propose))
        self._loger(cellule)

    @staticmethod
    def _loger(cellule: Any) -> None:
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

    def _ecrire_neuve(self, zone: _Zone, zones: list[_Zone], rang: int, b: int, cellule: Any, propose: str) -> None:
        if propose.startswith("="):
            self._ecrire_la_formule(zone, zones, cellule, propose)
        else:
            cellule.value = _valeur_a_ecrire(propose)
        if b in zone.colonnes_neuves:
            voisines = [zone.propose.grille[r][b] for r in range(zone.propose.tete + 1, zone.propose.fin)]
            cellule.number_format = _format_de(zone.propose.grille[zone.propose.tete][b], voisines, zone)
        elif not propose.startswith("=") and rang in zone.neuves:
            # Une ligne nouvelle suit les formules de sa colonne : « valeur du stock » se calcule aussi ici.
            dessus = zone.feuille.cell(cellule.row - 1, cellule.column).value
            if isinstance(dessus, str) and dessus.startswith("=") and cellule.row - 1 in zone.lignes_de.values() and cellule.row - 1 != zone.entete:
                self.imitees[id(cellule)] = (cellule, propose)
                cellule.value = transformer(dessus, lambda f, c, ligne, _: (c, ligne + 1 if f is None and ligne == cellule.row - 1 else ligne))

    def _traduire(self, formule: str, zone: _Zone, zones: list[_Zone]) -> str:
        """« =C2*D2 » du tableau proposé -> « =C4*D4 » du classeur."""
        def deplacer(feuille: str | None, colonne: int, ligne: int, fin: bool) -> tuple[int, int] | None:
            memes = [z for z in zones if (z.propose.grille is zone.propose.grille if feuille is None else
                                          feuille.casefold() in (z.propose.nom.casefold(), z.feuille.title.casefold()))]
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
        formule = self._traduire(propose, zone, zones)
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
        cellule.value = formule

    def _retirer(self, zone: _Zone, zones: list[_Zone]) -> None:
        restantes = set(zone.lignes_de.values())
        # Les numéros d'origine ont suivi les ajouts : relire les lignes par ce qu'elles contiennent.
        for ligne in sorted((x for x in zone.lignes if x not in restantes), reverse=True):
            texte = " | ".join(t for c in zone.colonnes[:4] if (t := self.avant.get(id(zone.feuille.cell(ligne, c)), "")))
            if self.permis.retrait:
                self._decaler(zone.feuille, "ligne", ligne, zones, -1)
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
            if self.permis.retrait:
                self._decaler(zone.feuille, "colonne", colonne, zones, -1)
                self.bilan.retires.append(f"colonne « {texte} »")
            else:
                self.bilan.gardes.append(f"colonne « {texte} »")

    def _noter_les_orphelines(self, feuille: Any, axe: str, place: int) -> None:
        """« =F8+F13+F17 » quand la ligne 17 part : la formule ne sait plus quoi lire."""
        for autre in self.classeur.worksheets:
            for rangee in autre.iter_rows():
                for cellule in rangee:
                    if not (isinstance(cellule.value, str) and cellule.value.startswith("=")):
                        continue
                    if autre is feuille and (cellule.row if axe == "ligne" else cellule.column) == place:
                        continue
                    for a in adresses(cellule.value):
                        if (a.feuille or autre.title).casefold() != feuille.title.casefold():
                            continue
                        debut, fin = (a.ligne, a.ligne_fin) if axe == "ligne" else (a.colonne, a.colonne_fin)
                        if debut == fin == place:
                            self.orphelines[id(cellule)] = cellule

    # -- accorder ce que le modèle écrit et ce que le classeur calcule

    def _accorder_les_calculs(self, zones: list[_Zone]) -> None:
        """Le classeur recalcule ses formules : ce qu'il trouvera est comparé à ce que le
        modèle a écrit. Une valeur demandée par la personne n'est jamais perdue en silence."""
        from app.services.retouche.calcul import Calcul, EnErreur

        calcul = Calcul(self.classeur)
        for cellule, propose in self.imitees.values():
            # La nouvelle ligne suit la formule du dessus si elle dit la même chose que le modèle.
            nombre = lire_un_nombre(propose)
            try:
                valeur = calcul.valeur(cellule.parent, cellule.row, cellule.column)
            except EnErreur:
                valeur = ""
            if valeur is not None and not _meme_valeur(valeur, propose, nombre, cellule.number_format):
                cellule.value = _valeur_a_ecrire(propose)
        nombres = {n for x in re.findall(r"\d[\d\s\u00a0\u202f]*(?:[.,]\d+)?", self.permis.message) if (n := lire_un_nombre(x.strip())) is not None}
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
                        avant = self.avant.get(id(cellule)) or "calculé"
                        self.bilan.modifies.append((f"{nom} : {avant}" if nom else avant, propose))
                    cellule.value = nouvelle
                    ecrites.add(id(cellule))
                    calcul = Calcul(self.classeur)
                    if not orpheline and propose.startswith("="):
                        lu = lire_un_nombre(self.avant.get(id(cellule), ""))
                        ancien = _montre(lu, cellule.number_format or "") if lu is not None else "calculé"
                        self.bilan.modifies.append((f"{nom} : {ancien}",
                                                    self._resultat(calcul, cellule)))
        if any(isinstance(c.value, str) and c.value.startswith("=") and i not in ecrites for i, c in self.orphelines.items()):
            raise NonRetouchable("une formule lisait la ligne retirée", 1.0)
        if self._en_erreur() > self.erreurs:
            raise NonRetouchable("formule en erreur dans la copie", 1.0)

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
            raise NonRetouchable("une formule lisait la ligne retirée", 1.0)
        neuve = self._traduire(propose, zone, zones)
        avant = {(a.colonne, a.ligne, a.colonne_fin, a.ligne_fin) for a in adresses(cellule.value)}
        if not {(a.colonne, a.ligne, a.colonne_fin, a.ligne_fin) for a in adresses(neuve)} < avant:
            raise NonRetouchable("une formule lisait la ligne retirée", 1.0)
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
            if nombre is not None and nombre in nombres:
                return _valeur_a_ecrire(propose)
            avant = self.avant.get(id(cellule), "")
            if nombre is not None and isinstance(valeur, int | float) and _affiche(nombre).casefold() != avant.casefold():
                self.bilan.ecarts.append((_nom_de_la_ligne(zone.propose.grille[_rang_de(zone, cellule.row)]),
                                          propose, _montre(valeur, cellule.number_format or "")))
            return None
        try:
            neuve = self._traduire(propose, zone, zones)
        except NonRetouchable:
            return None
        ancienne, cellule.value = cellule.value, neuve
        try:
            autre = type(calcul)(self.classeur).valeur(zone.feuille, cellule.row, cellule.column)
        except EnErreur:
            autre = None
        cellule.value = ancienne
        if not isinstance(autre, int | float) or not isinstance(valeur, int | float) or abs(autre - valeur) <= 0.005 * max(1, abs(valeur)):
            return None
        dits = {n for x in re.findall(r"(?<![A-Za-z$\d])\d+(?:[.,]\d+)?", propose) if (n := lire_un_nombre(x)) is not None}
        neuves = {zone.lignes_de[r] for r in zone.neuves}
        ajoutees = {zone.colonnes_de[b] for b in zone.colonnes_neuves}
        lues = [a for a in adresses(neuve) if a.feuille is None]
        if dits & nombres or any(not a.plage and (a.ligne in neuves or a.colonne in ajoutees) for a in lues):
            return neuve  # « Total TTC » qui part désormais du total après remise.
        self.bilan.ecarts.append((_nom_de_la_ligne(zone.propose.grille[_rang_de(zone, cellule.row)]),
                                  _montre(autre, cellule.number_format or ""), _montre(valeur, cellule.number_format or "")))
        return None

    def _en_erreur(self) -> int:
        """Combien de formules du classeur donnent une erreur."""
        from app.services.retouche.calcul import Calcul, EnErreur

        calcul, erreurs = Calcul(self.classeur), 0
        for feuille in self.classeur.worksheets:
            for rangee in feuille.iter_rows(max_row=min(feuille.max_row, _LIGNES_MAX)):
                for cellule in rangee:
                    if isinstance(cellule.value, str) and cellule.value.startswith("="):
                        try:
                            calcul.valeur(feuille, cellule.row, cellule.column)
                        except EnErreur:
                            erreurs += 1
        return erreurs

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
        for zone in neuves:
            calculer_les_totaux(zone, origines, self._calculee, self.bilan)
        self.bilan.ajoutes.append(f"feuille « {nom} »")

    def _calculee(self, feuille: Any, formule: str) -> Any:
        """Ce que donnerait cette formule, sans l'écrire."""
        from app.services.retouche.calcul import Calcul, EnErreur

        libre = feuille.cell(feuille.max_row + 3, 1)
        libre.value = formule
        try:
            return Calcul(self.classeur).valeur(feuille, libre.row, 1)
        except EnErreur:
            return None
        finally:
            del feuille._cells[(libre.row, 1)]

    # -- décaler une feuille entière

    def _decaler(self, feuille: Any, axe: str, place: int, zones: list[_Zone], sens: int = 1) -> None:
        """Insère (ou retire) une ligne ou une colonne, et tout ce qui s'y réfère suit."""
        ligne = axe == "ligne"
        if sens < 0:
            self._noter_les_orphelines(feuille, axe, place)
        fusions = [m.bounds for m in feuille.merged_cells.ranges]
        for plage in list(feuille.merged_cells.ranges):
            feuille.unmerge_cells(str(plage))
        tailles = feuille.row_dimensions if ligne else feuille.column_dimensions
        mesures = {}
        for cle_, dimension in list(tailles.items()):
            rang = cle_ if ligne else range_boundaries(f"{cle_}1:{cle_}1")[0]
            mesures[rang] = (dimension.height if ligne else dimension.width, dimension.hidden)
        if sens > 0:
            (feuille.insert_rows if ligne else feuille.insert_cols)(place)
        else:
            (feuille.delete_rows if ligne else feuille.delete_cols)(place)

        def bouger(n: int, fin: bool = False) -> int:
            if sens > 0:
                # « =SUM(C4:C8) » prend aussi la ligne ajoutée juste sous C8.
                return n + 1 if n >= place or (fin and n == place - 1) else n
            return n - 1 if n > place or (fin and n == place) else n

        def deplacer(nom: str | None, propre: bool) -> Callable[[str | None, int, int, bool], tuple[int, int] | None]:
            def f(cible: str | None, colonne: int, rang: int, fin: bool) -> tuple[int, int] | None:
                if not (propre if cible is None else cible.casefold() == feuille.title.casefold()):
                    return colonne, rang
                return (colonne, bouger(rang, fin)) if ligne else (bouger(colonne, fin and sens < 0), rang)
            return f

        for autre in self.classeur.worksheets:
            f = deplacer(autre.title, autre is feuille)
            for rangee in autre.iter_rows():
                for cellule in rangee:
                    if isinstance(cellule.value, str) and cellule.value.startswith("="):
                        cellule.value = transformer(cellule.value, f)
            for graphique in getattr(autre, "_charts", []):
                for noeud in _references_du_graphique(graphique):
                    noeud.f = transformer(noeud.f, deplacer(None, False))
        for nom in self.classeur.defined_names.values():
            nom.value = transformer(nom.value or "", deplacer(None, False))

        def bornes(c1: int, l1: int, c2: int, l2: int, etendre: bool = False) -> tuple[int, int, int, int]:
            if ligne:
                return c1, bouger(l1), c2, bouger(l2, etendre)
            return bouger(c1), l1, bouger(c2, etendre), l2

        for c1, l1, c2, l2 in fusions:
            if sens < 0 and ((l1 if ligne else c1) == (l2 if ligne else c2) == place):
                continue
            a, b, c, d = bornes(c1, l1, c2, l2, sens < 0)
            if (a, b) != (c, d):
                feuille.merge_cells(start_column=a, start_row=b, end_column=c, end_row=d)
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

        def zone_de(texte: str, etendre: bool = True) -> str:
            morceaux = []
            for plage in str(texte).split():
                c1, l1, c2, l2 = range_boundaries(plage)
                a, b, c, d = bornes(c1, l1, c2, l2, etendre)
                morceaux.append(f"{get_column_letter(a)}{b}" + ("" if (a, b) == (c, d) else f":{get_column_letter(c)}{d}"))
            return " ".join(morceaux)

        regles = feuille.conditional_formatting
        anciennes = [(str(x.sqref), list(x.rules)) for x in regles]
        feuille.conditional_formatting = type(regles)()
        for plage, liste in anciennes:
            for regle in liste:
                regle.formula = [transformer(str(x), deplacer(None, True)) for x in regle.formula or []]
                feuille.conditional_formatting.add(zone_de(plage), regle)
        for validation in feuille.data_validations.dataValidation:
            validation.sqref = MultiCellRange(zone_de(str(validation.sqref)))
        for tableau in feuille.tables.values():
            avant = tableau.ref
            tableau.ref = zone_de(avant)
            if tableau.autoFilter is not None:
                tableau.autoFilter.ref = zone_de(tableau.autoFilter.ref or avant)
            if not ligne:
                raise NonRetouchable("colonne à ajouter dans un tableau structuré")
        if feuille.auto_filter.ref:
            feuille.auto_filter.ref = zone_de(feuille.auto_filter.ref)
        if feuille.print_area:
            feuille.print_area = [zone_de(x.split("!")[-1].replace("$", "")) for x in str(feuille.print_area).split(",")]
        for zone in zones:
            if zone.feuille is not feuille:
                continue
            if ligne:
                zone.entete = bouger(zone.entete)
                zone.lignes = [bouger(x) for x in zone.lignes if sens > 0 or x != place]
                zone.lignes_de = {r: bouger(x) for r, x in zone.lignes_de.items()}
            else:
                zone.colonnes = [bouger(x) for x in zone.colonnes if sens > 0 or x != place]
                zone.colonnes_de = {r: bouger(x) for r, x in zone.colonnes_de.items()}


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
        for texte in propose.grille[rang]:
            if not texte.strip().startswith("="):
                continue
            lues = [a for a in adresses(texte) if a.feuille is None and not a.fixe]
            simples = {a.ligne for a in lues if not a.plage}
            if len(simples) == 1:
                ecarts.append(rang + 1 - simples.pop())
            sommes += [propose.tete + 2 - a.ligne for a in lues if a.plage and a.ligne_fin - a.ligne + 1 == rang - propose.tete - 1]
    lus = ecarts or sommes
    return lus[0] if lus and len(set(lus)) == 1 else 0


def _references_du_graphique(graphique: Any) -> list[Any]:
    trouvees = []
    for serie in getattr(graphique, "series", None) or getattr(graphique, "ser", None) or []:
        for source in (getattr(serie, "val", None), getattr(serie, "cat", None), getattr(serie, "tx", None),
                       getattr(serie, "xVal", None), getattr(serie, "yVal", None)):
            for sorte in ("numRef", "strRef"):
                if (reference := getattr(source, sorte, None)) is not None and reference.f:
                    trouvees.append(reference)
    return trouvees


def _copier_l_aspect(source: Any, cible: Any) -> None:
    if isinstance(cible, MergedCell) or not source.has_style:
        return
    cible._style = copy.copy(source._style)


def _jour(texte: str) -> str:
    """« 2027-01-05 00:00:00 », tel que lu dans le fichier, s'écrit 05/01/2027."""
    iso = _DATE_ISO_RE.match(texte)
    return f"{iso[3]}/{iso[2]}/{iso[1]}" if iso else texte


def _valeur_lue(texte: str) -> str:
    texte = _jour(sans_marques(texte).strip())
    if (ecrite := _DATE_RE.match(texte)):
        return f"{int(ecrite[1]):02d}/{int(ecrite[2]):02d}/{ecrite[3]}"
    nombre = lire_un_nombre(texte)
    return cle(texte) if nombre is None else _affiche(nombre)


def _valeur_a_ecrire(texte: str) -> Any:
    texte = _jour(sans_marques(texte).strip())
    if jour := _DATE_RE.match(texte):
        return datetime(int(jour[3]), int(jour[2]), int(jour[1]))
    nombre = lire_un_nombre(texte)
    if nombre is None or re.match(r"^0\d", texte):
        return texte
    if texte.endswith("%"):
        return nombre / 100
    return int(nombre) if nombre.is_integer() else nombre


def _arrondi_de(exacte: float, lue: float, ecrite: str, pourcent: bool) -> bool:
    decimales = len(re.split(r"[.,]", re.sub(r"[^\d.,]", "", ecrite))[-1]) if re.search(r"[.,]\d+\D*$", ecrite) else 0
    echelle = 100 if pourcent else 1
    return round(exacte * echelle, decimales) == round(lue * echelle, decimales)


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
    bilan = copie.reporter(contenu)
    # Sans valeur en cache, demander au tableur de tout recalculer.
    copie.classeur.calculation.fullCalcOnLoad = True
    copie.classeur.save(str(sortie))
    return bilan
