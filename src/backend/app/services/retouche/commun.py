"""Ce que Word, Excel et PowerPoint partagent : lire le texte du modèle, le
rapprocher de celui du fichier, compter ce qui change."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import cached_property
from typing import Any

from app.services.demande_comprise import AUTRE_DESTINATAIRE, UN_ONGLET
from app.services.skills.markdown_table import sans_balises_de_retour

#: Sous cette part du texte d'origine retrouvée, ce n'est plus une retouche.
PART_RETROUVEE = 0.5
#: Deux passages de cette ressemblance sont le même, modifié.
RESSEMBLANCE = 0.55
AVIS_PRESENTATION = "Vérifie la mise en page de la copie."


class NonRetouchable(ValueError):
    """Le texte proposé ne se reporte pas sûrement dans le fichier d'origine.
    `part` : la part de l'original retrouvée dans ce texte. `lectrices` : les calculs qui se servent de ce que la personne enlève."""

    def __init__(self, motif: str, part: float = 0.0, lectrices: Sequence[str] = ()) -> None:
        super().__init__(motif)
        self.part = part
        self.lectrices = tuple(dict.fromkeys(lectrices))


@dataclass
class Bilan:
    """Ce qui a changé dans la copie, pour la carte, le modèle et le reçu."""

    modifies: list[tuple[str, str]] = field(default_factory=list)
    ajoutes: list[str] = field(default_factory=list)
    retires: list[str] = field(default_factory=list)
    #: Présents dans le fichier, absents du texte proposé, gardés faute de demande de retrait.
    gardes: list[str] = field(default_factory=list)
    deplaces: int = 0
    #: Passages mis en couleur, en gras, en italique ou soulignés à la demande.
    aspects: list[str] = field(default_factory=list)
    #: Les lignes à colorer que le fichier n'a pas : « aucune ligne où « Payé » est « impayé » ».
    introuvables: list[str] = field(default_factory=list)
    #: Nom de la ligne, valeur écrite par le modèle, valeur que le classeur calcule et garde.
    ecarts: list[tuple[str, str, str]] = field(default_factory=list)
    #: Ce que le modèle recopie sans le changer, et que les formules du fichier viennent de recalculer : nom, avant, après.
    suivis: list[tuple[str, str, str]] = field(default_factory=list)
    avis: list[str] = field(default_factory=list)
    #: Classeur : nom de la ligne, formule écrite par le modèle, ce qu'elle donne ; puis tous les nombres de la copie, et ceux d'avant.
    calcules: list[tuple[str, str, str]] = field(default_factory=list)
    #: Incohérences vérifiées dans les cellules de la copie, même sans montant dans la réponse.
    erreurs_de_calcul: list[str] = field(default_factory=list)
    #: Ce que les formules donnent maintenant, ligne par ligne, pour la réponse : « Bol : Marge 4,28 €, Marge % 50,4 % ».
    recalcules: list[str] = field(default_factory=list)
    #: Et les formules d'origine gardées malgré le nombre écrit à leur place : nom de la ligne, nombre écrit, formule.
    formules_gardees: list[tuple[str, str, str]] = field(default_factory=list)
    valeurs: list[float] = field(default_factory=list)
    valeurs_avant: list[float] = field(default_factory=list)
    #: « Que ça tienne sur une page » : ce que la copie a de resserré.
    page: str = ""
    nombres_seuls: bool = False
    #: « Plus joli » : la nouvelle mise en forme, valeurs et formules intactes.
    habit: str = ""
    #: Mots et nombres du texte proposé qui ne sont pas dans la copie (voir `controle`).
    perdus: list[str] = field(default_factory=list)

    def perdus_en_clair(self) -> str:
        return f"À vérifier : je n'ai pas trouvé où écrire « {' », « '.join(self.perdus)} »."

    def change(self) -> bool:
        return bool(self.modifies or self.ajoutes or self.retires or self.deplaces or self.aspects or self.page or self.habit)

    def suivis_en_clair(self) -> str:
        """« Prix d'achat à +3,5 % » dans un classeur à coefficient : les prix de vente montent aussi, et il faut le savoir."""
        dits = " ; ".join(f"{nom}, {avant} devient {apres}" for nom, avant, apres in self.suivis[:2])
        reste = len(self.suivis) - 2
        return f"À savoir, les formules du fichier ont suivi : {dits}{f' ; et {reste} autre' + ('s' if reste > 1 else '') if reste > 0 else ''}."

    def ecarts_en_clair(self) -> str:
        """Le classeur garde ses formules : quand elles disent autre chose que la réponse, il faut le savoir."""
        dits = " ; ".join(f"{nom or 'une case'}, {calcule} et non {ecrit}" for nom, ecrit, calcule in self.ecarts[:3])
        return f"Les formules du fichier donnent un autre résultat que la réponse : {dits}. C'est le fichier qui fait foi."

    def en_clair(self) -> str:
        def compte(nombre: int, un: str, plusieurs: str) -> str:
            return f"{nombre} {un if nombre == 1 else plusieurs}"

        faits = [compte(len(liste), un, plusieurs) for liste, un, plusieurs in (
            (self.modifies, "passage modifié", "passages modifiés"),
            (self.ajoutes, "ajout", "ajouts"),
            (self.retires, "passage retiré", "passages retirés"),
            (self.aspects, "passage mis en valeur", "passages mis en valeur"),
        ) if liste]
        if self.deplaces:
            faits.append(compte(self.deplaces, "diapositive déplacée", "diapositives déplacées"))
        faits += [dit for dit in (self.habit, self.page) if dit]
        return ", ".join(faits) or "aucun changement"


# --- Comparer deux textes -----------------------------------------------------

_ESPACES_RE = re.compile(r"[\s\u00a0\u202f\u2009]+")
_POINTILLES_RE = re.compile(r"([_.…·])(?:\s*\1){2,}|([-–—=*~])(?:\s*\2){3,}")
PUCE_RE = re.compile(r"^\s*(?:[•◦▪‣●○–*+-])\s+")
_EQUIVALENTS = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "\u2011": "-", "\u00ad": None})


def sans_marques(texte: str) -> str:
    """Le texte tel qu'il se lit : sans gras, italique ni échappement Markdown."""
    texte = re.sub(r"(\*\*|__)(?=[^\s_*])(.+?)(?<=[^\s_*])\1", r"\2", texte)
    texte = re.sub(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])", r"\1", texte)
    texte = re.sub(r"(?<![\w`])`([^`\n]+)`", r"\1", texte)
    texte = re.sub(r"</?(?:u|b|i|strong|em)>", "", texte)
    return re.sub(r"\\([\\`*_{}\[\]()#+\-.!|>~])", r"\1", texte)


def cle(texte: str) -> str:
    """Deux passages de même clé sont le même : espaces, apostrophes, guillemets
    et longueur des pointillés ne comptent pas ; la casse compte."""
    texte = sans_marques(texte).translate(_EQUIVALENTS)
    texte = PUCE_RE.sub("", _POINTILLES_RE.sub(lambda m: 3 * str(m[1] or m[2]), texte))  # « - - - - », à découper.
    texte = re.sub(r"\s+(?=[,.;:!?%€»)])|(?<=«)\s+", "", _ESPACES_RE.sub(" ", texte))
    return texte.strip()


def passage_deplace(avant: Sequence[str], apres: Sequence[str]) -> bool:
    """Un passage inchangé a quitté son rang. Ne pas compter deux fois les répétitions restées en place."""
    ecarts = [(a, b) for a, b in zip(map(cle, avant), map(cle, apres), strict=True) if a != b]
    return bool({a for a, _ in ecarts if a} & {b for _, b in ecarts})


def ranger_colonnes(titres: list[str], grille: list[list[str]]) -> list[list[str]]:
    """Conserver les colonnes du fichier quand les mêmes titres ont changé de place."""
    if len(titres) != len(grille[0]):
        return grille
    avant = [cle(x).casefold() for x in titres]
    apres = [cle(x).casefold() for x in grille[0]]
    if not passage_deplace(avant, apres):
        return grille
    places = {x: i for i, x in enumerate(apres)}
    if (len(places) != len(avant) or "" in places or set(avant) != set(places)
            or any(len(ligne) != len(avant) for ligne in grille)):
        raise NonRetouchable("ordre des colonnes ambigu", 1.0)
    return [[ligne[places[x]] for x in avant] for ligne in grille]


def ressemblance(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    court, long = sorted((len(a), len(b)))
    if 2 * court / (court + long) < 0.4 and not (court >= 12 and (a in b or b in a)):
        return 0.0
    mots = SequenceMatcher(None, a.casefold().split(), b.casefold().split(), autojunk=False).ratio()
    return max(mots, SequenceMatcher(None, a.casefold(), b.casefold(), autojunk=False).ratio() - 0.1)


def apparier(
    anciens: Sequence[Any], nouveaux: Sequence[Any], score: Callable[[Any, Any], float], minimum: float = RESSEMBLANCE,
) -> list[tuple[int, int]]:
    """Les couples de même rang croissant dont la ressemblance totale est la plus grande."""
    n, m = len(anciens), len(nouveaux)
    if not n or not m:
        return []
    if n * m > 40_000:
        raise NonRetouchable("trop de passages différents")
    notes = [[score(a, b) for b in nouveaux] for a in anciens]
    total = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            meilleur = max(total[i + 1][j], total[i][j + 1])
            if notes[i][j] >= minimum:
                meilleur = max(meilleur, total[i + 1][j + 1] + notes[i][j])
            total[i][j] = meilleur
    couples, i, j = [], 0, 0
    while i < n and j < m:
        if notes[i][j] >= minimum and total[i][j] == total[i + 1][j + 1] + notes[i][j]:
            couples.append((i, j))
            i, j = i + 1, j + 1
        elif total[i][j] == total[i + 1][j]:
            i += 1
        else:
            j += 1
    return couples


def aligner(
    anciens: Sequence[Any], nouveaux: Sequence[Any], cle_de: Callable[[Any], Any], score: Callable[[Any, Any], float],
) -> list[tuple[int, int]]:
    """Les passages identiques d'abord, puis, entre eux, ceux qui se ressemblent."""
    couples: list[tuple[int, int]] = []
    comparateur = SequenceMatcher(None, [cle_de(a) for a in anciens], [cle_de(b) for b in nouveaux], autojunk=False)
    for sorte, i1, i2, j1, j2 in comparateur.get_opcodes():
        if sorte == "equal":
            couples += zip(range(i1, i2), range(j1, j2), strict=True)
        elif sorte == "replace":
            couples += [(i1 + i, j1 + j) for i, j in apparier(anciens[i1:i2], nouveaux[j1:j2], score)]
    return couples


_JETONS_RE = re.compile(r"[_.…·]{3,}|[^\W_]+|\s+|[^\w\s]|_")


def mots_changes(ancien: str, nouveau: str) -> list[tuple[int, int, str]]:
    """Les remplacements (début, fin, texte) à faire dans l'ancien, mot par mot.
    Une différence d'espace ou d'apostrophe n'en est pas un."""
    a, b = _JETONS_RE.findall(ancien), _JETONS_RE.findall(nouveau)
    # Autant de retours des deux côtés : chacun garde sa place entre les lignes.
    par_ligne = ancien.count("\n") == nouveau.count("\n") > 0

    def forme(jeton: str) -> str:
        if jeton.isspace():
            return "\n" if par_ligne and "\n" in jeton else " "
        return jeton[0] * 3 if len(jeton) > 2 and not jeton[0].isalnum() else jeton.translate(_EQUIVALENTS)

    debuts = [0]
    for jeton in a:
        debuts.append(debuts[-1] + len(jeton))
    comparateur = SequenceMatcher(None, [forme(x) for x in a], [forme(x) for x in b], autojunk=False)
    changes = []
    for sorte, i1, i2, j1, j2 in comparateur.get_opcodes():
        neuf = "".join(b[j1:j2])
        vieux = "".join(a[i1:i2])
        if sorte == "equal" or (not neuf.strip() and not vieux.strip()):
            continue
        changes.append((debuts[i1], debuts[i2], neuf))
    return changes


# --- Lire le texte du modèle ----------------------------------------------------


@dataclass
class Bloc:
    """Un passage du texte proposé : titre, texte, puce ou tableau."""

    genre: str
    texte: str = ""
    niveau: int = 0
    lignes: list[list[str]] = field(default_factory=list)
    #: La liste de Word dont ce passage portait le numéro (voir `numerotation`).
    liste: str = ""

    def lecture(self) -> str:
        return "\n".join(" | ".join(ligne) for ligne in self.lignes) if self.genre == "tableau" else self.texte


_SEPARATEUR_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$")
_REGLE_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,7}|\[saut de page\])\s*$", re.IGNORECASE)


_RETOUR_RE = re.compile(r"\s*<br\s*/?>\s*", re.IGNORECASE)


def une_case(texte: str) -> str:
    """Une case comme elle se lit : « <br> » y est un retour à la ligne, et le moteur
    met entre guillemets une case d'Excel qui en contient un."""
    texte = texte.strip()
    if len(texte) > 1 and texte[0] == texte[-1] == '"' and "\\" in texte:
        try:
            texte = str(json.loads(texte))
        except ValueError:
            pass
    return _RETOUR_RE.sub("\n", texte.replace("\\|", "|"))


def cellules(ligne: str, *, bordee: bool = True) -> list[str]:
    ligne = ligne.strip("\r\n")
    if not bordee or not ligne.lstrip().startswith("|"):
        # Recopiée de la lecture du fichier : la dernière barre ouvre une case vide.
        return [une_case(x) for x in re.split(r"(?<!\\)\|", ligne)]
    ligne = ligne.strip()
    ligne = ligne.removeprefix("|")
    if ligne.endswith("|") and not ligne.endswith("\\|"):
        ligne = ligne[:-1]
    return [une_case(x) for x in re.split(r"(?<!\\)\|", ligne)]


def _premiere_case_vide(ligne: str, autres: list[str]) -> bool:
    """« | Janvier | Février » au-dessus de « Atelier | 6000 | 5500 » : la case en haut à gauche est vide, la barre
    n'est pas un bord. Lue comme un bord, elle décalait toutes les colonnes d'un cran."""
    return any("|" in x and not x.lstrip().startswith("|") and x.count("|") == ligne.count("|") for x in autres)


def _tableau_recopie(lignes: list[str], rang: int) -> tuple[list[list[str]], int]:
    """Un tableau écrit comme le moteur l'a lu : des tabulations, ou des barres
    sans ligne de tirets, et parfois une ligne vide entre deux rangs."""
    signe = "\t" if "\t" in lignes[rang].strip() else "|"
    nombre = lignes[rang].count(signe)
    tabule = signe == "\t"  # Une fin de ligne vide n'est pas écrite : les rangs n'ont pas tous le même compte.
    rangs: list[str] = []
    suivante = fin = rang
    while suivante < len(lignes):
        ligne = lignes[suivante]
        suivante += 1
        if not ligne.strip():
            continue
        if (not ligne.count(signe) or _SEPARATEUR_RE.match(ligne)) if tabule else ligne.count(signe) != nombre:
            break
        rangs.append(ligne)
        fin = suivante
    bordee = lignes[rang].lstrip().startswith("|") and not _premiere_case_vide(lignes[rang], rangs)
    grille = [[une_case(x) for x in ligne.split("\t")] if tabule else cellules(ligne, bordee=bordee) for ligne in rangs]
    largeur = max(len(x) for x in grille)
    return [[*x, *[""] * (largeur - len(x))] for x in grille], fin


def _cases_coupees(lignes: list[str]) -> list[str]:
    """« | Pour l'entreprise ⏎ Ada Fictive | Pour le client ⏎ Bob Inventé | » : un retour à la ligne
    tapé dans une case coupe la ligne du tableau en trois. Elle se recolle."""
    rendues: list[str] = []
    rang = 0
    while rang < len(lignes):
        ligne = lignes[rang]  # Telle quelle : les tabulations de la fin sont des cases vides.
        rang += 1
        # « [espace]| | Échéance | 17/01 » est une ligne entière du fichier, dont la première case est vide.
        if ligne.startswith("|") and not ligne.rstrip().endswith("|"):
            fin = next((r for r in range(rang, min(rang + 8, len(lignes))) if not lignes[r].strip() or lignes[r].lstrip().startswith("|")
                        or lignes[r].rstrip().endswith("|")), None)
            if fin is not None and lignes[fin].rstrip().endswith("|") and not lignes[fin].lstrip().startswith("|"):
                ligne = "<br>".join([ligne.rstrip(), *(x.strip() for x in lignes[rang:fin + 1])])
                rang = fin + 1
        rendues.append(ligne)
    return rendues


def blocs(contenu: str) -> list[Bloc]:
    """Une ligne du texte, un bloc ; un tableau Markdown, un seul bloc."""
    lus: list[Bloc] = []
    # Une ligne à tabulations garde ses « <br> » : ce sont peut-être les cases d'un tableau.
    lignes = [y for x in contenu.replace("\r\n", "\n").replace("\v", "\n").split("\n")
              for y in ([x] if "\t" in x.strip() else sans_balises_de_retour(x).split("\n"))]
    lignes = _cases_coupees(lignes)
    rang = 0
    while rang < len(lignes):
        ligne = lignes[rang].rstrip().removesuffix("\\")
        rang += 1
        if not ligne.strip():
            continue
        if "|" in ligne and rang < len(lignes) and _SEPARATEUR_RE.match(lignes[rang]) and "-" in lignes[rang]:
            debut = rang = rang + 1
            while rang < len(lignes) and "|" in lignes[rang] and lignes[rang].strip():
                rang += 1
            suite = lignes[debut:rang]
            lus.append(Bloc("tableau", lignes=[cellules(x, bordee=not _premiere_case_vide(x, suite)) for x in [ligne, *suite]]))
        # « # ⇥ Livrable ⇥ Format » : la colonne des numéros, pas un titre. L'en-tête du tableau s'imprimait une seconde fois (passe 11).
        elif ("\t" in ligne.strip() or "|" in ligne) and not re.match(r"\s*#(?!\t)", ligne) and len(
                (recopie := _tableau_recopie(lignes, rang - 1))[0]) > 1:
            lus.append(Bloc("tableau", lignes=recopie[0]))
            rang = recopie[1]
        elif "\t" in ligne and "<br" in ligne.casefold() and (suite_lue := sans_balises_de_retour(ligne)) != ligne:
            # Avec une barre verticale, le lecteur garde la ligne entière.
            # La réinsérer telle quelle bloquait les signatures sur plusieurs lignes.
            lignes[rang:rang] = suite_lue.split("\n")
        elif _REGLE_RE.match(ligne):
            lus.append(Bloc("regle", ligne.strip()))
        elif titre := re.match(r"^\s*(#{1,6})(?!\t)\s+(.*?)\s*#*$", ligne):
            lus.append(Bloc("titre", titre[2], len(titre[1])))
        elif puce := PUCE_RE.match(ligne):
            lus.append(Bloc("puce", ligne[puce.end():].strip()))
        else:
            lus.append(Bloc("texte", re.sub(r"^\s*>\s?", "", ligne).strip()))
    return lus


def rendre_la_case_vide(nouveaux: Sequence[Bloc], tetes: Sequence[Sequence[str]]) -> None:
    """« Janvier | Février » recopié sans la case vide qui les précédait dans le fichier : l'en-tête la retrouve."""
    connues = {tuple(cle(x) for x in tete) for tete in tetes}
    for bloc in nouveaux:
        if bloc.genre != "tableau" or len(bloc.lignes) < 2 or not bloc.lignes[0] or bloc.lignes[0][-1].strip():
            continue
        remise = ["", *bloc.lignes[0][:-1]]
        if tuple(cle(x) for x in remise) in connues and tuple(cle(x) for x in bloc.lignes[0]) not in connues:
            bloc.lignes[0] = remise


def morceaux_en_gras(texte: str) -> list[tuple[str, bool]]:
    """« **Caution** : 300 € » -> [("Caution", vrai), (" : 300 €", faux)]."""
    rendus = [(sans_marques(m[1] if m[1] is not None else m[0]), m[1] is not None)
              for m in re.finditer(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|(?:(?!\*\*(?=\S).+?(?<=\S)\*\*).)+", texte)]
    return [(passage, gras) for passage, gras in rendus if passage]


# --- Ce que la personne permet ---------------------------------------------------

#: « Remplace 200 par 300 » ou « le prix sans la TVA » ne retirent rien : un passage que le
#: modèle oublie alors reste dans le fichier.
_RETRAIT_RE = re.compile(
    r"\b(?:version|copie|exemplaire)\b[^.;\n]{0,60}\b(?:uniquement|seulement)\b|\b(?:enl[eè]v|supprim|retir(?:e|es|ez|er|ons)\b|efface|ôte|garde\w*\s+(?:que|seulement|uniquement)|raccourci|"
    r"(?:vide[rz]?|vire[rz]?|sors|sortez|sortir|raye[rz]?|barre[rz]?|élimine[rz]?)\s+(?:le|la|les|ce|cette|ces|tou\w+)\b|n['’]y a plus|plus besoin d|"
    r"all[eè]g|condens|résum|resum|coupe[rz]?\s+(?:le|la|les|ce|cette|ces|dans|au|un peu)\b|plus\s+court|fusionn|regroup)",
    re.IGNORECASE,
)


#: « Remplace X par Y », « Y au lieu de X », « Y à la place de X » : X part, s'il est une ligne à lui seul.
_REMPLACE_RE = re.compile(
    r"\b(?:remplac\w+|chang\w+)\s+([^.;\n]{3,60}?)\s+(?:par|contre)\b|\b(?:au lieu d|à la place d)(?:e\s+|es\s+|u\s+|['’])([^.;,\n]{3,60})", re.IGNORECASE)
#: « Le même devis, sans la chambre » : la chambre s'en va, et elle seule.
_SANS_RE = re.compile(r"\b(?:sans|ni)\s+(?:l[ea]s?\s+|l['’]|cet(?:te)?\s+|ces?\s+|aucune?\s+)((?:(?!ni\b)[\w’'-]+\s*){1,3})", re.IGNORECASE)
#: « La même pour janvier, vide » : les lignes restent, prêtes à remplir.
_VIDE_RE = re.compile(r"\b(?:vide[rsz]?|vierges?|à\s+(?:re)?remplir|remets?\w*\s+à\s+zéro)\b", re.IGNORECASE)
_MOTS_VIDES = {"dans", "avec", "pour", "tout", "toute", "tous", "cette", "leur", "leurs", "notre", "votre"}
_FEUILLE_DE_PLUS_RE = re.compile(r"\b(?:r?ajout|nouvel|autre|second|deuxi[èe]me|cr[ée]e|dans une?)\w*\b[^.;\n]{0,30}\b(?:feuille|onglet)\b", re.IGNORECASE)
_REECRITURE_RE = re.compile(r"\b(?:r[ée][ée]cri|reformul|simplifi|remplac|corrig|am[ée]lior|adoucis|raccourci|condens)", re.IGNORECASE)
_TRADUCTION_RE = re.compile(r"\b(?:tradui|traduct|translate)|\b(?:en|version)\s+(?:anglais|anglaise|allemand|allemande|italien|"
                            r"italienne|espagnol|espagnole|néerlandais|portugais)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Permis:
    """Ce que la demande permet au-delà d'un mot changé ou d'un ajout."""

    retrait: bool = False
    reecriture: bool = False
    traduction: bool = False
    #: « Ajoute une feuille » : un tableau que le classeur n'a pas est voulu.
    feuille: bool = False
    #: « Vide », « vierge », « à remplir » : une valeur que le modèle laisse vide s'efface.
    vide: bool = False
    #: La demande elle-même : un nombre qu'elle donne remplace une formule.
    message: str = ""
    #: Les mots de la demande : un intitulé ne change que si elle en parle.
    mots: frozenset[str] = frozenset()
    #: Les passages à colorer ou à graisser, lus par `style_document`.
    passages: tuple[dict[str, Any], ...] = ()
    #: Le même document pour quelqu'un d'autre : ce qui ne parle que du premier s'en va.
    autre: bool = False
    #: Les passages que le modèle dit vouloir retirer, recopiés du fichier (champ `a_retirer`).
    a_retirer: tuple[str, ...] = ()
    #: Seuls les anciens appels sans consigne de reprise déduisent un retrait de la phrase.
    retrait_dans_la_phrase: bool = False
    #: Les lignes du fichier, telles que le modèle les a lues : une citation se compare à elles toutes.
    lignes: tuple[str, ...] = ()

    def retire(self, passage: str) -> bool:
        """« Enlève… », ou « remplace les volets par trois fenêtres » : la ligne des volets s'en va."""
        if self.retrait or self._cite(passage):
            return True
        if not self.retrait_dans_la_phrase:
            return False
        dits = " ".join([*(x or y for x, y in _REMPLACE_RE.findall(self.message)), *_SANS_RE.findall(self.message)])
        racines = {x[:5] for x in re.findall(r"[^\W\d_]{4,}", cle(dits).casefold())} - _MOTS_VIDES
        return bool(racines) and bool(racines & {x[:5] for x in re.findall(r"[^\W\d_]{4,}", cle(passage).casefold())})

    def _cite(self, passage: str) -> bool:
        """Ce passage est l'un de ceux que l'outil nomme : à une barre de tableau ou une puce près, par son intitulé, ou morceau par morceau.

        Le modèle l'a laissé hors de son texte et l'a cité. « Dépose du ballon | 145,00 € » pour une case qui contient 145, une diapositive citée
        d'un trait, un calendrier cité ligne à ligne : rien ne se retirait, et la copie sortait sans aucun changement."""
        lu = _pour_citer(passage)
        cites = [_pour_citer(cite) for cite in self.a_retirer if _pour_citer(cite) and self._peut_designer(cite, passage)]
        if not lu or not cites:
            return False
        nom = _pour_citer(re.split(r"\s\|(?:\s|$)|\n", passage.strip(" |\n"))[0])
        if any(lu == cite or (len(cite) >= 6 and cite in lu and len(cite) >= 0.5 * len(lu)) or (len(lu) >= 6 and lu in cite) or (
                len(nom) >= 3 and cite == nom) for cite in cites):
            return True
        # Les nombres ne comptent pas : le même s'écrit 145, 145,00 € ou 10 %.
        siens, couverts = _mots_ecrits(lu), Counter[str]()
        if len(nom) >= 3 and any(cite.startswith(f"{nom} ") and _mots_ecrits(cite) <= siens for cite in cites):
            return True  # « Dimanche Ida », pour la ligne « Dimanche | Ida | 3 | Acompte versé ».
        for cite in cites:
            communs = (dits := _mots_ecrits(cite)) & siens
            if communs.total() >= 0.8 * min(dits.total(), siens.total()):
                couverts = (couverts + communs) & siens
        return siens.total() >= 2 and couverts.total() >= 0.8 * siens.total()

    @cached_property
    def _lues(self) -> list[_Ligne]:
        return [_ligne(x) for x in self.lignes if _en_morceaux(x)]

    @cached_property
    def _designees(self) -> dict[str, list[_Ligne]]:
        """Pour chaque citation, les lignes du fichier dont elle est mot pour mot le nom, une suite de cases ou le tout."""
        return {cite: [x for x in self._lues if _est_un_bout(_mots_et_valeurs(cite), x)] or [x for x in self._lues if _finit_par(x.texte, cite)] for cite in self.a_retirer}

    def _peut_designer(self, cite: str, passage: str) -> bool:
        """« Pose du parquet, chambre 1 » désigne une ligne du fichier, exactement : cette citation-là n'en retire qu'une. La « chambre 2 »,
        que le modèle a oubliée en recopiant, reste."""
        siens = _ligne(passage)
        if exactes := self._designees[cite]:
            sans_ligne = not any(siens.tout == x.tout for x in self._lues)
            return any(_est_un_bout(siens.tout, x) or not x.tout - siens.tout or (sans_ligne and _finit_par(x.texte, passage)) or (
                siens.nom == x.nom and sum(y.nom == x.nom for y in self._lues) == 1) for x in exactes)
        # Pas mot pour mot : entre deux lignes jumelles, le chiffre du nom tranche, celui de la citation ou celui de la demande.
        sien, jumelles = _nombres(siens.nom), [x.nom for x in self._lues if x.nom != siens.nom and x.nom - _nombres(x.nom) == siens.nom - _nombres(siens.nom)]
        demande = _nombres(_mots_et_valeurs(self.message))
        reperes = _nombres(_mots_et_valeurs(cite)) or (demande if any(_nombres(n) & demande for n in (*jumelles, sien)) else Counter[str]())
        return not (jumelles and sien and reperes and sien - reperes)

    def sans(self, titre: str) -> bool:
        """« Sans les récoltes ni les remplissages » : ces colonnes-là, laissées vides par le modèle, se vident."""
        if not self.retrait_dans_la_phrase:
            return False
        dits = {x[:5] for y in _SANS_RE.findall(self.message) for x in re.findall(r"[^\W\d_]{4,}", cle(y).casefold())} - _MOTS_VIDES
        return bool(dits & {x[:5] for x in re.findall(r"[^\W\d_]{4,}", cle(titre).casefold())})

    def remplace(self, valeur: str) -> bool:
        """« 100 € au lieu des 5 % » : ce « 5 % »-là s'en va."""
        if not self.retrait_dans_la_phrase:
            return False
        dits = [cle(x or y).casefold() for x, y in _REMPLACE_RE.findall(self.message)]
        return bool(valeur.strip()) and any(re.search(rf"(?<!\w){re.escape(cle(valeur).casefold())}(?!\w)", x) for x in dits)

    def mises_en_valeur(self, contenu: str) -> list[dict[str, Any]]:
        """« Mets la caution en gras » : le modèle l'écrit parfois dans le texte, entre astérisques."""
        connus = {m["texte"] for m in self.passages}
        gras = [sans_marques(x) for x in re.findall(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", contenu)] if "gras" in self.mots else []
        return [*self.passages, *({"texte": x, "gras": True} for x in dict.fromkeys(gras) if x not in connus)]

    def renomme(self, ancien: str, nouveau: str) -> bool:
        """« Valeur du stock » devenu « Valeur du stock HT (€) » sans qu'on l'ait demandé n'est pas un changement."""
        neufs = mots(nouveau) - mots(ancien)
        return bool(neufs) and neufs <= self.mots


def demande_un_retrait(message: str) -> bool:
    """La phrase parle d'enlever quelque chose : de quoi reposer la question au modèle, jamais de quoi retirer."""
    return _RETRAIT_RE.search(message or "") is not None


def mots(texte: str) -> frozenset[str]:
    return frozenset(re.findall(r"\w+", cle(texte).casefold()))


def _pour_citer(texte: str) -> str:
    return " ".join(re.findall(r"[\w%€]+", cle(texte).casefold()))


def _mots_et_valeurs(texte: str) -> Counter[str]:
    """Les mots et les nombres d'un passage, chaque nombre par sa valeur : « 1 200,00 € » et « 1200 » sont le même."""
    lu = re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}(?!\d))", "", cle(texte).casefold())
    return Counter(f"{float(x.replace(',', '.')):.10g}" if x[0].isdigit() else x for x in re.findall(r"\d+(?:[.,]\d+)?|[^\W\d_]+", lu))


def _nombres(mots_: Counter[str]) -> Counter[str]:
    return Counter({x: n for x, n in mots_.items() if x[0].isdigit()})


def _en_morceaux(ligne: str) -> list[str]:
    """Les cases d'une ligne de tableau, ou « Forfait 40 h » et « 2 090 € » de part et d'autre des deux-points."""
    return [x for x in re.split(r"\t|\s*\|\s*|\s*:\s|\s{2,}|\n", ligne.strip(" |\t")) if x.strip()]


@dataclass(frozen=True)
class _Ligne:
    """Une ligne du fichier, case par case, en mots et en valeurs."""

    texte: str
    cases: tuple[Counter[str], ...]
    tout: Counter[str]

    @property
    def nom(self) -> Counter[str]:
        return self.cases[0] if self.cases else Counter()


def _ligne(texte: str) -> _Ligne:
    cases = tuple(_mots_et_valeurs(x) for x in _en_morceaux(texte)[:12])
    return _Ligne(texte, cases, sum(cases, Counter[str]()))


def _finit_par(ligne: str, passage: str) -> bool:
    """« Article 3 - La caution », « 2. Le compteur reste dehors » : Word calcule le numéro, le modèle le lit, le paragraphe ne le contient pas."""
    lue, sien = _pour_citer(ligne), _pour_citer(passage)
    devant = lue[:-len(sien)].split() if sien and lue.endswith(f" {sien}") else []
    return 0 < len(devant) <= 4 and any(x.isdigit() or len(x) == 1 or re.fullmatch(r"[ivxl]+", x) for x in devant)


def _est_un_bout(dite: Counter[str], ligne: _Ligne) -> bool:
    """Le nom de la ligne, une suite de ses cases, ou toute la ligne : pas un mot de plus ni de moins. Un nombre seul ne nomme rien."""
    if all(x[0].isdigit() for x in dite):
        return False
    for debut in range(len(ligne.cases)):
        suite = Counter[str]()
        for case in ligne.cases[debut:]:
            suite = suite + case
            if suite == dite:
                return True
            if suite - dite:
                break
    return False


def _mots_ecrits(texte: str) -> Counter[str]:
    return Counter(re.findall(r"[^\W\d_]{3,}", texte))


#: « Fais la même lettre pour… », « remplis cette fiche pour… » : un document repris pour quelqu'un d'autre.
_POUR_UN_AUTRE_RE = re.compile(r"\b(?:m[êe]mes?|pareil\w*|remplis|refais|reprends)\b[^;\n]{0,80}\bpour\b", re.IGNORECASE)


def permis(message: str, passages: Sequence[dict[str, Any]] = (), comprise: dict[str, Any] | None = None) -> Permis:
    """« Enlève l'article 4 », « raccourcis-le », « réécris l'article 3 », « en anglais ».
    `comprise` : ce que le modèle a compris de la même demande (`demande_comprise`), quels que soient ses mots."""
    lu, dit = message or "", comprise or {}
    reprise = dit.get("reprise")
    # Une couleur ou une correction ne donne aucun droit de vider une case oubliée.
    # Le modèle désigne les retraits dans a_retirer ou demande un document vierge.
    ancien = not (reprise or dit.get("a_retirer") or dit.get("a_colorer") or passages)
    return Permis(
        retrait=reprise == "raccourcir" or (ancien and bool(_RETRAIT_RE.search(lu))),
        reecriture=reprise in ("reecrire", "raccourcir") if reprise else bool(_REECRITURE_RE.search(lu)),
        traduction=reprise == "traduire" if reprise else bool(_TRADUCTION_RE.search(lu)),
        feuille=bool(_FEUILLE_DE_PLUS_RE.search(lu)) or reprise == UN_ONGLET,
        vide=reprise == "vider" or (ancien and bool(_VIDE_RE.search(lu))),
        message=lu, mots=mots(lu), passages=tuple(passages),
        autre=reprise == AUTRE_DESTINATAIRE or (ancien and bool(_POUR_UN_AUTRE_RE.search(lu))),
        a_retirer=tuple(dit.get("a_retirer") or ()), retrait_dans_la_phrase=ancien,
    )
