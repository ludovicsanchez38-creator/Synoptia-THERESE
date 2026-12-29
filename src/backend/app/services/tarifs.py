"""Ne pas étendre le prix d’une heure à la prestation suivante dans une liste dictée."""

import re
from decimal import Decimal

from app.services.memory_cards import normaliser
from app.services.notes_du_logiciel import FiltreNotesDuLogiciel

# Pour rapprocher « trente euros » de « 30,00 € ». On ne réécrit jamais le nombre.
_UNITES = ("zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix",
           "onze", "douze", "treize", "quatorze", "quinze", "seize")


def _en_lettres(n: int) -> str:
    if n < 17:
        return _UNITES[n]
    if n < 20:
        return "dix " + _UNITES[n - 10]
    if n >= 80:
        return "quatre vingts" if n == 80 else "quatre vingt " + _en_lettres(n - 80)
    dizaine = min(n // 10, 6)
    debut = ("", "", "vingt", "trente", "quarante", "cinquante", "soixante")[dizaine]
    suite = n - 10 * dizaine
    if not suite:
        return debut
    return debut + (" et " if suite in (1, 11) else " ") + _en_lettres(suite)


_LETTRES = {_en_lettres(n): Decimal(n) for n in range(2, 100)}
_CHIFFRES = r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3}){1,2}|\d{1,9})(?:[.,]\d{1,2})?"
_HEURE = r"(?:(?:/\s*|par\s+)h(?:eure)?|(?:de |[àa] )?l['’]heure)\b"
_MONTANT = re.compile(
    rf"\b(?P<prix>{_CHIFFRES}|{'|'.join(sorted(_LETTRES, key=len, reverse=True))})\b"
    r"(?:\s*(?:€|euros?\b))?(?:\s*(?:ttc|ht)\b)?"
    # Sans virgule, « l'heure de dessin » ouvre le libellé du prix suivant.
    rf"(?P<h>\s*\(?(?!l['’]heure\s+(?:de\b|d['’])){_HEURE}\)?)?"
)
_HORAIRE = re.compile(r"\b(?:heures?|horaires?)\b|(?:/\s*|par )h\b", re.I)
_GLOBAL = re.compile(
    r"\b(?:(?:tarifs?|prix) |tou(?:s|t|tes) (?:(?:les|ces) (?:tarifs|prix|prestations) )?"
    r"(?:(?:sont|est|se facture|facture[es]*) )?)(?:a l['’]heure|par heure|horaires?)\b"
)
_REPRISE = re.compile(r"\b(?:ajoute|oublie|oublier|oublié|aussi|noms?|couleur|mets|rajoute|et le)\b", re.I)
_NOMS_VIDES = {"mes", "tes", "les", "des", "pour", "une", "par", "euros", "euro", "ttc", "avec", "tarif", "tarifs",
               "prix", "word", "page", "heure", "heures", "horaire", "aussi", "ajoute", "mets", "sur", "dans"}
_EUROS = re.compile(rf"(?<![\d.,])({_CHIFFRES})\s*(?:€|euros?\b)(?:\s*(?:TTC|HT)\b)?(?:\*\*)?", re.I)
_APRES = re.compile(rf"\s*(?:{_HEURE}|\({_HEURE}\))(?=\W*(?:$|[.,;:!?|]|\b(?:et|ou|pour|HT|TTC)\b))", re.I)
_AVANT = re.compile(rf"\s*\({_HEURE}\)(?=\s*[|:]?\s*$)", re.I)
_SEPARATEUR = re.compile(r"\s*\|")
_CELLULE = re.compile(rf"(?<=\|)\s*(?:h|heure|{_HEURE})\s*(?=\|)", re.I)


def _nombre(prix: str) -> Decimal:
    if prix in _LETTRES:
        return _LETTRES[prix]
    return Decimal("".join(prix.split()).replace(",", "."))


def _noms(texte: str) -> set[str]:
    # Accepter un s final muet, y compris « devi » corrigé en « devis ».
    mots = set(re.findall(r"\b[a-z]{3,}\b", texte)) - _NOMS_VIDES
    return {mot.removesuffix("s") if len(mot) > 3 else mot for mot in mots}


def _prix_sans_heure(messages: list[str]) -> dict[Decimal, set[str]]:
    """Le dernier tarif dicté et son éventuelle reprise immédiate, sans les pièces jointes."""
    if not messages:
        return {}
    texte = messages[0]
    if len(messages) > 1 and not _HORAIRE.search(texte) and _REPRISE.search(texte):
        texte = messages[1] + "\n" + texte
    if not _HORAIRE.search(texte):
        return {}
    texte = " ".join(normaliser(texte).replace("-", " ").split())
    if not re.search(r"€|\b(?:euros?|tarifs?|prix|word|ttc|grille|brochure)\b", texte) or _GLOBAL.search(texte):
        return {}
    simples: dict[Decimal, set[str]] = {}
    horaires: dict[Decimal, set[str]] = {}
    debut = 0
    for m in _MONTANT.finditer(texte):
        libelle = texte[debut:m.start()]
        debut = m.end()
        # Après « 60 €/h pour la pose, réparation », seul le dernier libellé porte le prix.
        noms = _noms(re.split(r"[,;]", libelle.rstrip(" ,;"))[-1])
        if re.search(r"\b(?:cents?|mille)\s*$", libelle):
            continue
        montant = _nombre(m["prix"])
        groupe = horaires if m["h"] or _HORAIRE.search(libelle) else simples
        groupe.setdefault(montant, set()).update(noms)
    if not horaires:
        return {}
    return {p: noms - horaires.get(p, set()) for p, noms in simples.items() if noms}


def _ligne(texte: str, simples: dict[Decimal, set[str]]) -> str:
    """Ne toucher qu’à une unité horaire associée au même nom et au même prix."""
    morceaux = []
    debut = 0
    for m in _EUROS.finditer(texte):
        avant = texte[debut:m.start()]
        debut = m.end()
        noms = simples.get(_nombre(m[1]))
        # « Petite réparation » peut être abrégé en « réparation ». Un seul mot
        # commun à « réparation de meuble » et « livraison de meuble » ne suffit pas.
        ecrits = _noms(normaliser(avant)) if noms else set()
        if noms and ecrits and (noms <= ecrits or ecrits <= noms):
            avant = _CELLULE.sub("  ", _AVANT.sub("", avant))
            if unite := _APRES.match(texte, debut):
                debut = unite.end()
            elif barre := _SEPARATEUR.match(texte, debut):
                if cellule := _CELLULE.match(texte, barre.end()):
                    morceaux.append(avant + m[0] + barre[0] + "  ")
                    debut = cellule.end()
                    continue
        morceaux.append(avant + m[0])
    return "".join(morceaux) + texte[debut:]


def respecter_unites(texte: str, messages: list[str]) -> str:
    simples = _prix_sans_heure(messages)
    return "\n".join(_ligne(ligne, simples) for ligne in texte.split("\n")) if simples else texte


class FiltreTarifs:
    """En présence de tarifs mêlés, attendre la fin d’une ligne, même en flux découpé."""

    def __init__(self, messages: list[str]) -> None:
        self._notes = FiltreNotesDuLogiciel()
        self._simples = _prix_sans_heure(messages)
        self._ligne = ""

    @property
    def recu_repris(self) -> bool:
        return bool(self._notes.recu_repris)

    def pousser(self, morceau: str) -> str:
        contenu: str = self._notes.pousser(morceau)
        if not self._simples:
            return contenu
        *lignes, self._ligne = (self._ligne + contenu).split("\n")
        return "".join(_ligne(ligne, self._simples) + "\n" for ligne in lignes)

    def vider(self) -> str:
        contenu: str = self._ligne + self._notes.vider()
        self._ligne = ""
        return _ligne(contenu, self._simples) if self._simples else contenu
