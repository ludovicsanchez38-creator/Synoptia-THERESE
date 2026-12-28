"""Quelle mise en page pour quelle diapositive (0.93).

Le gabarit ne savait poser que des listes : un tableau Markdown sortait avec
ses barres, « Graphique : barres ; X = Trimestre » s'écrivait en toutes
lettres et 397 080 € avait la taille d'une puce. Ce module lit les points
d'une diapositive et dit ce qu'ils sont : des chiffres clés, un tableau, un
graphique, des étapes, des cartes, une phrase, une citation, ou une liste.

Il ne dessine rien (`pptx_mise_en_page`) et ne perd rien : ce qui n'entre pas
dans la composition retenue reste dans `notes`, écrit sous elle.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .markdown_table import cellules_markdown, rang_complet

_MOIS = (
    r"janv(?:ier|\.)?|févr?(?:ier|\.)?|fevrier|mars|avr(?:il|\.)?|mai|juin|juil(?:let|\.)?|août|aout|"
    r"sept(?:embre|\.)?|oct(?:obre|\.)?|nov(?:embre|\.)?|déc(?:embre|\.)?|decembre"
)
_NOMBRE = r"(?:[+\-−–~≈]\s?)?\d(?:[\d\s\u00a0\u202f]*\d)?(?:[.,]\d+)?"
_UNITE = (
    r"(?:k€|M€|€|euros?|%|millions?|milliards?|ans?|mois|jours?|semaines?|heures?|minutes?|min|pts?|points?|m²|m2|m³|m3|"
    r"kg|tonnes?|km|clients?|personnes?|salariés?|h)"
)
_SUFFIXE = r"(?:\s?(?:HT|TTC|d'euros|d’euros|/\s?(?:mois|jour|an|semaine|h|nuit|personne|pers\.?)|par (?:mois|jour|an|semaine|nuit)))"
_VALEUR = rf"{_NOMBRE}(?:\s?{_UNITE}\b|\s?[€%])?{_SUFFIXE}?"
_VALEUR_SEULE_RE = re.compile(rf"^(?:environ\s|près de\s)?{_VALEUR}$", re.IGNORECASE)
_LIBELLE_PUIS_VALEUR_RE = re.compile(
    rf"^(?P<l>[^:]{{2,60}}?)\s*:\s*(?P<v>{_VALEUR})"
    r"(?P<r>\s*(?:[(,;·.\u2013\u2014-]|(?:soit|sur|contre|par|en|dont|au|pour|le|du)\b).*)?$",
    re.IGNORECASE,
)
#: « 200 points = un soin offert », « 7 ans : la durée du prêt ».
_VALEUR_EGALE_RE = re.compile(rf"^(?P<v>{_VALEUR})\s*[:=\u2013\u2014]\s*(?P<l>\D.{{2,}})$", re.IGNORECASE)
#: « 140 clients par jour » : le chiffre est 140, le reste le dit.
_UNITE_COURTE = r"(?:k€|M€|€|euros?|%|millions?|milliards?|ans?|mois|jours?|semaines?|heures?|minutes?|min|pts?|m²|m2|m³|m3|kg|km|h)"
_VALEUR_PUIS_LIBELLE_RE = re.compile(
    rf"^(?P<v>{_NOMBRE}(?:\s?{_UNITE_COURTE}\b|\s?[€%])?{_SUFFIXE}?)\s*(?:[:,\u2013\u2014-]\s*|\s)(?P<l>[^\d\s€%,;:].{{2,}})$",
    re.IGNORECASE,
)
_ANNEE_RE = re.compile(r"^(?:19|20)\d\d$")
_DATE_RE = re.compile(
    rf"^(?:(?:(?:le|dès|en|fin|début|mi-?|courant|avant|après|jusqu'au|d'ici|d'ici le|du)\s+)*"
    rf"(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|(?:\d{{1,2}}(?:er)?\s+)?(?:{_MOIS})\b|\d{{1,2}}/\d{{1,2}}|"
    rf"\d(?:er|e|ème)?\s+(?:trimestre|semestre)|T[1-4]\b|S\d|(?:19|20)\d\d\b|\d{{1,2}}\s?h\s?(?:\d\d)?\b|"
    rf"(?:semaine|jour|mois|j)\s?[+\-]?\d+|aujourd'hui|demain|maintenant|cette semaine|ce mois|ensuite|puis|enfin|"
    rf"printemps|été|automne|hiver|lancement|ouverture))",
    re.IGNORECASE,
)
_ETAPE_RE = re.compile(r"^(?:étape|phase|jour|semaine|temps|acte|action|priorité|objectif)\s*(?:n°\s*)?\d+$", re.IGNORECASE)
_TITRE_D_ETAPES_RE = re.compile(
    r"étape|calendrier|planning|déroul|agenda|phases?\b|prochain|programme|parcours|chronolog|lancement|comment (?:ça|cela) se passe|feuille de route",
    re.IGNORECASE,
)
_GRAPHIQUE_RE = re.compile(
    r"^(?:\*\*|__)?\[?\s*graph(?:ique|e)?\s*(?:n°\s*\d+\s*)?:\s*(?P<genre>[^;,|\]]+?)\s*(?:[;,|](?P<reste>.*?))?\]?(?:\*\*|__)?$",
    re.IGNORECASE,
)
_SEPARATEUR_DE_TABLE_RE = re.compile(r"^\|?[\s\-:|]+\|?\s*$")
_LIEN_RE = re.compile(r"\]\(https?://|https?://")
_CHEF_GRAS_RE = re.compile(
    r"^(?:\*\*|__)(?P<chef>[^*_\n]+?)\s*(?P<s1>:)?\s*(?:\*\*|__)\s*(?P<s2>[:\u2013\u2014-])?\s*(?P<reste>[^\s,;.!?)].*)$")
_CHEF_RE = re.compile(r"^(?P<chef>[^:\n]{2,40}?)\s*(?::\s+|\s[\u2013\u2014]\s)(?P<reste>\S.*)$")
_CITATION_RE = re.compile(r"^(?:>\s*)?[*_]{0,2}(?P<q>[«\"“].{8,}[»\"”][.!?]?)[*_]{0,2}(?P<suite>\s*[\u2013\u2014-]\s*.{2,60})?$", re.DOTALL)

_HORS_DONNEES_RE = re.compile(r"^\s*(?:(?:sous-)?total|progression|évolution|variation|écart|moyenne|hausse|baisse|cumul)\b", re.IGNORECASE)

MAX_LIGNES_DE_TABLEAU = 11


class PointNumerote(str):
    """Un point d'une liste « 1. … » : égal à son texte, il garde son rang."""

    rang: int

    def __new__(cls, texte: str, rang: int) -> PointNumerote:
        point = super().__new__(cls, texte)
        point.rang = rang
        return point


class ChiffreEnTitre(str):
    """« # 397 080 € » dans une diapositive : ce qui le suit est son libellé."""


@dataclass
class Composition:
    """Ce qu'une diapositive contient, prêt à dessiner.

    `elements` : (chiffre, libellé), (repère, texte), (titre, texte) ou
    (titre, [points]) selon le genre. `tableau` : lignes de cellules, la
    première étant l'en-tête. `series` : (nom, valeurs) d'un graphique.
    """

    genre: str = "liste"
    elements: list[tuple[str, str]] = field(default_factory=list)
    colonnes: list[tuple[str, list[str]]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    tableau: list[list[str]] = field(default_factory=list)
    graphique: str = ""
    categories: list[str] = field(default_factory=list)
    series: list[tuple[str, list[float]]] = field(default_factory=list)
    format_nombre: str = "General"


def sans_marques(texte: str) -> str:
    """Le texte sans gras, italique ni code Markdown (les liens restent)."""
    texte = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), texte)
    texte = re.sub(r"(?<![\w*])\*([^\s*](?:[^*\n]*?[^\s*])?)\*(?![\w*])", r"\1", texte)
    texte = re.sub(r"~~(\S(?:[^~\n]*?\S)?)~~", r"(\1)", texte)  # sans trait possible, l'ancien prix passe entre parenthèses
    return re.sub(r"`([^`]+)`", r"\1", texte).strip()


def est_un_chiffre(texte: str) -> bool:
    """« 397 080 € », « +11,7 % », « 7 ans » : une valeur, seule."""
    texte = sans_marques(texte)
    return len(texte) <= 18 and bool(_VALEUR_SEULE_RE.match(texte)) and not _ANNEE_RE.match(texte) and not _DATE_RE.match(texte)


def nombre_lu(texte: str) -> float | None:
    """« 82 000 € » -> 82000, « 38 % » -> 38, « +11,7 % » -> 11.7."""
    trouve = re.search(r"[-−–]?\d(?:[\d\s\u00a0\u202f.]*\d)?(?:,\d+)?", sans_marques(texte))
    if not trouve:
        return None
    brut = re.sub(r"[\s\u00a0\u202f]", "", trouve.group(0)).replace("−", "-").replace("–", "-")
    if "," in brut:
        brut = brut.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", brut):
        brut = brut.replace(".", "")
    try:
        return float(brut)
    except ValueError:
        return None


# --- Chiffres clés ----------------------------------------------------------------


def chiffre_et_libelle(point: str) -> tuple[str, str] | None:
    """Le chiffre d'un point et ce qu'il mesure, quel que soit l'ordre."""
    if _LIEN_RE.search(point) or len(re.findall(r"\d[^·|]*(?:[·|]|$)", point)) > 1:
        return None  # « 7 ans · 4,2 % · 826 € » : trois valeurs sans libellé
    trouve = _CHEF_GRAS_RE.match(point.strip())
    if trouve:
        chef, reste = trouve.group("chef").strip(), sans_marques(trouve.group("reste"))
        if (len(chef) <= 16 and re.match(r"^[+\-−~≈]?\s?\d", chef) and not _DATE_RE.match(chef)
                and not _ANNEE_RE.match(chef) and len(reste) <= 90):
            return chef, reste
        if (trouve.group("s1") or trouve.group("s2")) and re.match(r"^\d", chef):
            return None  # « **200 points atteints** : … » est un repère
    texte = sans_marques(point)
    if re.search(r"\d[^=]*\s[+\-−–×x*/]\s*\d[^=]*=\s*\S*\d", texte):
        return None  # « 48 200 € - 45 750 € = 2 450 € » : un calcul se lit en entier
    if est_un_chiffre(texte) or _DATE_RE.match(texte):
        return None  # « 200 points » seul, « 2 février 2027 : lancement »
    trouve = _VALEUR_EGALE_RE.match(texte)
    if trouve and est_un_chiffre(trouve.group("v")) and len(trouve.group("l")) <= 90:
        return trouve.group("v").strip(), trouve.group("l").strip()
    trouve = _LIBELLE_PUIS_VALEUR_RE.match(texte)
    if trouve and est_un_chiffre(trouve.group("v")):
        reste = (trouve.group("r") or "").strip(" .;,")
        libelle = trouve.group("l").strip()
        if reste:
            libelle = f"{libelle} {reste}" if reste.startswith("(") else f"{libelle}, {reste.lstrip('–—-· ')}"
        return (trouve.group("v").strip(), libelle) if len(libelle) <= 90 else None
    trouve = _VALEUR_PUIS_LIBELLE_RE.match(texte)
    if trouve and len(trouve.group("l")) <= 90 and est_un_chiffre(trouve.group("v")):
        return trouve.group("v").strip(), trouve.group("l").strip()
    return None


def _apparier_les_valeurs_seules(points: list[str]) -> list[str | tuple[str, str]]:
    """« 397 080 € » puis « de chiffre d'affaires » (ou l'inverse) sur deux
    lignes : un seul chiffre clé. Le sens est celui qui apparie le plus."""
    def essai(valeur_dabord: bool) -> list[str | tuple[str, str]]:
        sortie: list[str | tuple[str, str]] = []
        i = 0
        while i < len(points):
            suivant = points[i + 1] if i + 1 < len(points) else None
            a, b = points[i], suivant or ""
            valeur, texte = (a, b) if valeur_dabord else (b, a)
            if (suivant is not None and est_un_chiffre(valeur) and not est_un_chiffre(texte)
                    and not _LIEN_RE.search(texte) and len(sans_marques(texte)) <= 60
                    and chiffre_et_libelle(texte) is None and not texte.lstrip().startswith("|")):
                sortie.append((sans_marques(valeur), sans_marques(texte).rstrip(" :")))
                i += 2
            else:
                sortie.append(a)
                i += 1
        return sortie

    if not any(est_un_chiffre(p) for p in points):
        return list(points)
    libelle_apres, libelle_avant = essai(True), essai(False)
    apres, avant = (sum(isinstance(e, tuple) for e in liste) for liste in (libelle_apres, libelle_avant))
    if any(isinstance(p, ChiffreEnTitre) for p in points) or est_un_chiffre(points[0]):
        return libelle_apres
    if est_un_chiffre(points[-1]) or avant > apres:
        return libelle_avant
    if apres > avant:
        return libelle_apres
    # Autant de paires dans les deux sens : un chiffre sous le mauvais libellé
    # serait faux. Rien ne s'apparie, la liste garde l'ordre écrit.
    return list(points)


def _sans_redite(points: list[str]) -> list[str]:
    """« Panier moyen : 9 € » puis « 9 € » seul : le modèle voulait dire « en
    grand ». La redite part, le chiffre reste dans l'autre point."""
    gardes = []
    for i, point in enumerate(points):
        court = sans_marques(point)
        # « ## 1 900 € HT », puis « Montant : 1 900 € HT » : le prix s'imprimait deux fois côte à côte, la première sous « Prestation » (passe 11).
        if isinstance(point, ChiffreEnTitre) and any(
                (lu := chiffre_et_libelle(autre)) and lu[0].split() == court.split() for autre in points if autre is not point):
            continue
        if (not isinstance(point, ChiffreEnTitre) and len(court) <= 20 and (est_un_chiffre(court) or _DATE_RE.match(court))
                and any(court in sans_marques(autre) for j, autre in enumerate(points) if j != i and len(autre) > len(point))):
            continue
        gardes.append(point)
    return gardes


# --- Tableaux et graphiques -----------------------------------------------------------


def etendue_du_tableau(points: list[str]) -> tuple[int, int] | None:
    """Rangs du premier tableau Markdown des points : (début, fin exclue)."""
    debut = next((i for i, p in enumerate(points) if p.lstrip().startswith("|") or (
        p.count("|") >= 1 and i + 1 < len(points) and _SEPARATEUR_DE_TABLE_RE.match(points[i + 1])
        and "|" in points[i + 1])), None)
    if debut is None:
        return None
    fin = debut
    # Une seconde ligne « |---|---| » ouvre un autre tableau, collé au premier.
    separations = 0
    while fin < len(points) and "|" in points[fin]:
        separations += bool(_SEPARATEUR_DE_TABLE_RE.match(points[fin]))
        if separations == 2:
            fin -= 1
            break
        fin += 1
    return debut, fin


def _sans_barres(points: list[str]) -> list[str]:
    """Ce qu'on ne sait pas dessiner en tableau se lit en phrases, jamais en barres verticales."""
    return [
        p if not p.lstrip().startswith("|") else " · ".join(c for c in cellules_markdown(p) if c)
        for p in points if not ("|" in p and _SEPARATEUR_DE_TABLE_RE.match(p))
    ] if any(p.lstrip().startswith("|") for p in points) else points


def _tableau_dans(points: list[str]) -> tuple[list[list[str]], list[str]]:
    """Le premier tableau Markdown des points, et les points restants."""
    if (etendue := etendue_du_tableau(points)) is None:
        return [], points
    debut, fin = etendue
    lignes = [[sans_marques(c) for c in cellules_markdown(p)] for p in points[debut:fin]
              if not _SEPARATEUR_DE_TABLE_RE.match(p)]
    if len(lignes) < 2 or max(len(ligne) for ligne in lignes) < 2:
        return [], points
    largeur = max(len(ligne) for ligne in lignes)
    return [rang_complet(ligne, largeur) for ligne in lignes], points[:debut] + points[fin:]


def insecables(tableau: list[list[str]]) -> list[int]:
    """Par colonne, le plus long de ce qui ne se coupe pas : un mot, ou un montant entier."""
    return [max(2, *(len(v) if nombre_lu(v) is not None else max((len(m) for m in v.split()), default=0) for v in colonne))
            for colonne in zip(*tableau, strict=True)]


def largeur_du_tableau(tableau: list[list[str]], taille: float, marge: float) -> float:
    """En pouces, ce qu'il faut pour que ni « Septembre » ni « 17 700 € » ne se coupent."""
    return sum(insecables(tableau)) * taille * 0.62 / 72 + 2 * marge * len(tableau[0])


def _genre_de_graphique(texte: str) -> str:
    plat = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    if re.search(r"secteur|camembert|circulaire|anneau|donut|pie|repartition", plat):
        return "secteurs"
    if re.search(r"courbe|ligne|line|evolution", plat):
        return "courbe"
    if re.search(r"horizontal", plat):
        return "barres horizontales"
    return "barres"


def _format_des_valeurs(textes: list[str]) -> str:
    joint = " ".join(textes)
    if "%" in joint:
        return '0.#" %"' if re.search(r"\d,\d", joint) else '0" %"'
    if "€" in joint:
        return '#,##0.00" €"' if re.search(r"\d,\d\d", joint) else '#,##0" €"'
    return "#,##0.##" if re.search(r"\d,\d", joint) else "#,##0"


def _colonne(nom: str | None, entete: list[str]) -> int | None:
    if not nom:
        return None
    def cle(t: str) -> str:
        return re.sub(r"\W+", "", unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower())
    voulu = cle(re.sub(r"\(.*?\)", "", nom))
    cles = [cle(re.sub(r"\(.*?\)", "", e)) for e in entete]
    return next((i for i, c in enumerate(cles) if c == voulu), None) or next(
        (i for i, c in enumerate(cles) if voulu and c and (voulu in c or c in voulu)), None)


def _periode_et_valeur(point: str) -> tuple[str, str] | None:
    """« 2024 : 48 200 € », « **Mai 2026** : 12 » : sous une ligne « Graphique : … », une année a sa barre."""
    trouve = re.fullmatch(r"(?P<periode>[^:\n]{1,30}?)\s*:\s*(?P<valeur>[+\-−]?\d[\d\s\u00a0\u202f.,]*(?:€|%|[^\W\d_]{1,10})?)\.?", sans_marques(point))
    return (trouve["valeur"].strip(), trouve["periode"].strip()) if trouve else None


def _graphique_dans(points: list[str]) -> Composition | None:
    """« Graphique : barres ; X = Trimestre ; Y = CA » et ses données (tableau
    ou lignes « T1 : 82 000 € ») -> un graphique, ou None si rien à tracer."""
    rang = next((i for i, p in enumerate(points) if _GRAPHIQUE_RE.match(p.strip())), None)
    if rang is None:
        return None
    trouve = _GRAPHIQUE_RE.match(points[rang].strip())
    assert trouve is not None
    genre = _genre_de_graphique(trouve.group("genre"))
    reste = trouve.group("reste") or ""
    axes = dict(re.findall(r"\b([XY])\s*=\s*([^;|]+)", reste, re.IGNORECASE))
    axes = {cle.upper(): valeur.strip() for cle, valeur in axes.items()}
    autres = points[:rang] + points[rang + 1:]
    tableau, restants = _tableau_dans(autres)
    if tableau:
        entete, corps = tableau[0], [
            ligne for ligne in tableau[1:] if not re.match(r"^\s*(?:sous-)?total\b", ligne[0], re.IGNORECASE)]
        x = _colonne(axes.get("X"), entete) or 0
        noms_y = [n for n in re.split(r"\s*(?:,|\bet\b|\+)\s*", axes.get("Y", "")) if n]
        voulues = [c for c in (_colonne(n, entete) for n in noms_y) if c is not None and c != x]
        colonnes = list(dict.fromkeys(voulues)) or [
            c for c in range(len(entete)) if c != x and all(nombre_lu(ligne[c]) is not None for ligne in corps)]
        en_pour_cent = [corps and "%" in corps[0][c] for c in colonnes]
        if genre == "secteurs" or (not voulues and any(en_pour_cent) and not all(en_pour_cent)):
            colonnes = colonnes[:1]  # une seule unité par graphique
        series = [(entete[c] or "Valeur", [nombre_lu(ligne[c]) or 0.0 for ligne in corps]) for c in colonnes]
        if len(corps) >= 2 and series and any(any(valeurs) for _, valeurs in series):
            unite = _format_des_valeurs([ligne[c] for ligne in corps for c in colonnes] + [entete[c] for c in colonnes])
            return Composition(genre="graphique", graphique=genre, categories=[ligne[x] for ligne in corps],
                               series=series, notes=restants, format_nombre=unite)
        return None
    paires = [(p, chiffre_et_libelle(p) or _periode_et_valeur(p)) for p in autres]
    lues = [(p, c) for p, c in paires if c]
    # « X = Année (2025, 2026) » nomme les catégories ; sinon, un total ou une
    # progression n'est pas une barre de plus.
    nommees = [n.strip().lower() for n in "".join(re.findall(r"\(([^)]*,[^)]*)\)", axes.get("X", ""))[:1]).split(",") if n.strip()]
    choisies = [(p, c) for p, c in lues if any(re.search(rf"\b{re.escape(n)}\b", c[1].lower()) for n in nommees)]
    if len(choisies) >= 2:
        lues = choisies
    else:
        donnees = [(p, c) for p, c in lues if not _HORS_DONNEES_RE.match(c[1])]
        lues = donnees if len(donnees) >= 2 else lues
    if len(lues) >= 2:
        # Une seule unité par graphique : celle du plus grand nombre de lignes.
        def unite_de(valeur: str) -> str:
            return "%" if "%" in valeur else "€" if "€" in valeur else ""
        unites = [unite_de(c[0]) for _, c in lues]
        dominante = max(dict.fromkeys(unites), key=unites.count)
        lues = [(p, c) for (p, c), u in zip(lues, unites, strict=True) if u == dominante]
        if len(lues) >= 2:
            pris = {p for p, _ in lues}
            return Composition(
                genre="graphique", graphique=genre, categories=[c[1] for _, c in lues],
                series=[(axes.get("Y") or "Valeur", [nombre_lu(c[0]) or 0.0 for _, c in lues])],
                notes=[p for p in autres if p not in pris], format_nombre=_format_des_valeurs([c[0] for _, c in lues]))
    return None


# --- Repères, cartes, colonnes ---------------------------------------------------------


def chef_et_texte(point: str, maximum: int = 80) -> tuple[str, str] | None:
    """« **Pains** : farines bio » -> (« Pains », « farines bio »)."""
    trouve = _CHEF_GRAS_RE.match(point.strip())
    if trouve and len(trouve.group("chef").strip()) <= 40 and (trouve.group("s1") or trouve.group("s2")):
        return trouve.group("chef").strip(" :."), trouve.group("reste").strip()
    if _LIEN_RE.search(point) or point.lstrip().startswith(("«", "\"", "“")):
        return None
    trouve = _CHEF_RE.match(point.strip())
    # Sans gras, « Compétitivité : une longue phrase… » est une phrase.
    if trouve and len(trouve.group("reste")) <= maximum and not re.search(r"[.!?]\s", trouve.group("chef")):
        return sans_marques(trouve.group("chef")), trouve.group("reste").strip()
    return None


def _colonnes_dans(points: list[str]) -> list[tuple[str, list[str]]]:
    """Des sous-titres en gras suivis chacun de leurs points : des colonnes."""
    groupes: list[tuple[str, list[str]]] = []
    for point in points:
        entier = re.fullmatch(r"\*\*([^*\n]+)\*\*:?", point.strip())
        if entier:
            groupes.append((entier.group(1).strip(" :"), []))
        elif groupes:
            groupes[-1][1].append(point)
        else:
            return []
    return groupes if 2 <= len(groupes) <= 4 and all(corps for _, corps in groupes) else []


def graphiques_annonces(contenu: str) -> int:
    """Nombre de lignes « Graphique : … » du contenu."""
    return sum(bool(_GRAPHIQUE_RE.match(re.sub(r"^\s*[-*]\s+", "", ligne).strip())) for ligne in contenu.split("\n"))


def composer(titre: str, points: list[str]) -> Composition:
    """La composition d'une diapositive de contenu."""
    # La consigne de graphique n'est jamais du texte à montrer.
    liste = Composition(notes=_sans_barres([p for p in points if not _GRAPHIQUE_RE.match(p.strip())] or list(points)))
    if not points or (any(_LIEN_RE.search(p) for p in points) and etendue_du_tableau(points) is None):
        return liste
    points = _sans_redite(points)
    if len(points) >= 2 and all(re.fullmatch(r"\*\*[^*\n]+\*\*[.:]?", p.strip()) for p in points) and not any(
            isinstance(p, ChiffreEnTitre) for p in points):
        # Tout en gras : une liste, pas des sous-titres sans rien dessous.
        points = [p.strip().rstrip(".:").strip("*").strip() for p in points]
        liste = Composition(notes=list(points))
    if graphique := _graphique_dans(points):
        return graphique
    points = [p for p in points if not _GRAPHIQUE_RE.match(p.strip())] or points
    tableau, restants = _tableau_dans(points)
    # 0.94 : « Janvier … Décembre, Total » s'écrivait en phrases, « Ventes · 1 200 € · 1 250 € · … ».
    if tableau and (len(tableau[0]) <= 12 or largeur_du_tableau(tableau, 10, 0.05) <= 11.8):
        # Plus de quatre remarques, ou un second tableau : `_tenir_dans_les_diapositives` leur donne une diapositive.
        return Composition(genre="tableau", tableau=tableau, notes=_sans_barres(restants))
    if tableau:
        return liste

    if len(points) == 1:
        citation = _CITATION_RE.match(points[0].strip())
        if citation and len(points[0]) <= 320:
            return Composition(genre="citation", elements=[(citation.group("q"), (citation.group("suite") or "").strip(" -–—"))])
        if chiffre_et_libelle(points[0]) is None and 20 <= len(points[0]) <= 190 and not points[0].strip().endswith(":"):
            return Composition(genre="phrase", elements=[(points[0], "")])

    if len(points) == 2 and 60 <= len(points[0]) <= 190 and len(points[1]) <= 50 and not any(
            chiffre_et_libelle(p) or p.strip().endswith(":") or isinstance(p, PointNumerote) for p in points):
        return Composition(genre="phrase", elements=[(points[0], "")], notes=[points[1]])

    groupes = _colonnes_dans(points)
    if groupes and all(len(corps) <= 5 and sum(len(p) for p in corps) <= 330 for _, corps in groupes):
        if all(len(corps) == 1 and len(corps[0]) <= 60 and est_un_chiffre(chef) for chef, corps in groupes):
            return Composition(genre="chiffres", elements=[(chef, sans_marques(corps[0])) for chef, corps in groupes])
        return Composition(genre="colonnes", colonnes=groupes)

    numerotes = len(points) >= 2 and all(isinstance(p, PointNumerote) for p in points)
    chefs = [chef_et_texte(p) for p in points]
    dates = sum(bool(c and (_DATE_RE.match(c[0]) or _ETAPE_RE.match(c[0]))) for c in chefs)

    # Des chiffres clés, sauf une suite de dates ou d'heures.
    lus = _apparier_les_valeurs_seules(points)
    chiffres: list[tuple[str, str]] = []
    autres: list[str] = []
    for element in lus:
        lu = element if isinstance(element, tuple) else chiffre_et_libelle(element)
        if lu:
            chiffres.append(lu)
        else:
            autres.append(str(element))
    if len(chiffres) == 1 and autres and re.fullmatch(r"\d{1,2}", chiffres[0][0]):
        chiffres = []  # « 1 salariée à mi-temps » n'est pas un chiffre clé
    if (chiffres and dates < 2 and not numerotes and len(chiffres) <= 6 and len(autres) <= max(2, len(chiffres) + 1)
            and sum(len(p) for p in autres) <= 260):
        return Composition(genre="chiffres", elements=chiffres, notes=autres)

    if 2 <= len(points) <= 7 and (numerotes or dates >= 2 or (dates and _TITRE_D_ETAPES_RE.search(titre))):
        etapes = []
        chefs = [chef_et_texte(p, 170) for p in points]
        tous_les_chefs = all(c and len(c[0]) <= 26 for c in chefs)
        for rang, (point, chef) in enumerate(zip(points, chefs, strict=True), start=1):
            if chef and len(chef[0]) <= 26 and (tous_les_chefs or not numerotes):
                etapes.append(chef)
            elif re.fullmatch(r"\*\*[^*\n]+\*\*:?", point.strip()):
                return liste  # un sous-titre au milieu des étapes
            else:
                etapes.append((str(getattr(point, "rang", rang)) if numerotes else "", str(point)))
        if all(len(texte) <= 170 for _, texte in etapes) and (numerotes or sum(bool(r) for r, _ in etapes) >= 2):
            return Composition(genre="etapes", elements=etapes)

    avec_chef = [c for c in chefs if c]
    if len(avec_chef) == len(points) and 2 <= len(points) <= 7 and all(len(t) <= 200 for _, t in avec_chef):
        genre = "cartes" if len(points) <= 4 else "reperes"
        if genre == "reperes" and any(len(c) > 30 for c, _ in avec_chef):
            return liste
        return Composition(genre=genre, elements=avec_chef)

    citation_rang = next((i for i, p in enumerate(points) if _CITATION_RE.match(p.strip()) and len(p) <= 260), None)
    if citation_rang is not None and len(points) <= 4 and sum(
            bool(_CITATION_RE.match(p.strip())) for p in points) == 1:
        citation = _CITATION_RE.match(points[citation_rang].strip())
        assert citation is not None
        return Composition(
            genre="citation", elements=[(citation.group("q"), (citation.group("suite") or "").strip(" -–—"))],
            notes=[p for i, p in enumerate(points) if i != citation_rang])
    return liste
