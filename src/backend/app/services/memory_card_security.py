"""Garde locale v1, partagée avec le journal. Corpus explicite, refus sans payload.

Ce garde ne prétend pas détecter toute inférence dans toute langue. Il ferme les
catégories connues, les valeurs de secrets et les obfuscations du corpus v1.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Any

MESSAGE_REFUS = 'Cette donnée sensible ne peut pas devenir une fiche mémoire.'


def _normaliser(texte: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFD', unicodedata.normalize('NFKC', texte).casefold())
                   if unicodedata.category(c) not in ('Mn', 'Cf'))


# Noms, catégories et inférences formulées dans le corpus professionnel v1.
MOTIFS = tuple(re.compile(m) for m in (
    r'pass(?:word|phrase)|mot\W*de\W*passe|cle\W*(?:api|secrete|privee)|api[\W_]*key',
    r'access\W*token|refresh\W*token|bearer\W|jeton\W|secret\W|\biban\b',
    r'\bakia[a-z0-9]{16}\b|\baiza[a-z0-9_-]{20,}|\beyj[a-z0-9_-]{6,}\.[a-z0-9_-]{8,}\.[a-z0-9_-]{8,}',
    r'\b(?:sk|pk)[-_][\w-]{8,}|\bgh[pousr]_[\w]{12,}|\bxox[baprs]-[\w-]+',
    r'\b(?:sante|medical\w*|medic\w*|diagnostic\w*|traitement\w*|diabet\w*|cancer\w*|oncolog\w*|anxiolyti\w*|maladie\w*|patholog\w*|hospital\w*|handicap\w*|vih|enceinte|grossesse|psychiatri\w*|antidepresseur\w*|chimiotherapi\w*|neurolog\w*)\b',
    r'ethni\w*|\brac(?:e|ial\w*)\b|\borigine\W+(?:raciale|ethnique)',
    r'politi\w*|electora\w*|\bvote\b|\bparti\b',
    r'religi\w*|\bprie\b|\bmesse\b|philosoph\w*|\bconviction\w*\b',
    r'syndi[cq]\w*',
    r'geneti\w*|\badn\b|biometri\w*|reconnaissance\W+faciale|empreinte\W+digitale',
    r'sexu\w*|homosex\w*|heterosex\w*|bisex\w*|\bintim\w*\b',
))


# ISO 13616, registre SWIFT, version 103 (septembre 2026), longueurs compactes.
# https://www.swift.com/swift-resource/9606/download
_LONGUEURS_IBAN = {
    'AD': 24, 'AE': 23, 'AL': 28, 'AT': 20, 'AZ': 28, 'BA': 20, 'BE': 16,
    'BG': 22, 'BH': 22, 'BI': 27, 'BR': 29, 'BY': 28, 'CH': 21, 'CR': 22,
    'CY': 28, 'CZ': 24, 'DE': 22, 'DJ': 27, 'DK': 18, 'DO': 28, 'EE': 20,
    'EG': 29, 'ES': 24, 'FI': 18, 'FK': 18, 'FO': 18, 'FR': 27, 'GB': 22,
    'GE': 22, 'GI': 23, 'GL': 18, 'GR': 27, 'GT': 28, 'HN': 28, 'HR': 21,
    'HU': 28, 'IE': 22, 'IL': 23, 'IQ': 23, 'IS': 26, 'IT': 27, 'JO': 30,
    'KW': 30, 'KZ': 20, 'LB': 28, 'LC': 32, 'LI': 21, 'LT': 20, 'LU': 20,
    'LV': 21, 'LY': 25, 'MC': 27, 'MD': 24, 'ME': 22, 'MK': 19, 'MN': 20,
    'MR': 27, 'MT': 31, 'MU': 30, 'NI': 28, 'NL': 18, 'NO': 15, 'OM': 23,
    'PK': 24, 'PL': 28, 'PS': 29, 'PT': 25, 'QA': 29, 'RO': 24, 'RS': 22,
    'RU': 33, 'SA': 24, 'SC': 31, 'SD': 18, 'SE': 24, 'SI': 19, 'SK': 24,
    'SM': 27, 'SO': 23, 'ST': 25, 'SV': 28, 'TL': 23, 'TN': 24, 'TR': 26,
    'UA': 29, 'VA': 22, 'VG': 24, 'XK': 20, 'YE': 30,
}
# Le lookahead ne consomme rien : un début invalide ne masque pas le suivant.
_DEBUT_IBAN = re.compile(r'(?<![A-Za-z0-9])(?=([A-Za-z][\W_]*[A-Za-z][\W_]*[0-9][\W_]*[0-9]))')
_SUITES_IBAN = {longueur: re.compile(
    r'(?:[\W_]*[A-Za-z0-9]){' + str(longueur - 4) + r'}(?![A-Za-z0-9])'
) for longueur in set(_LONGUEURS_IBAN.values())}


def _contient_iban(texte: str) -> bool:
    # Un IBAN tapé en minuscules reste un IBAN : longueur nationale et clé
    # suffisent à écarter les phrases (« de14havecpaulmartin »).
    texte = ''.join(c for c in unicodedata.normalize('NFKC', texte)
                    if unicodedata.category(c) != 'Cf')
    for debut in _DEBUT_IBAN.finditer(texte):
        entete = re.sub(r'[^A-Z0-9]', '', debut.group(1).upper())
        longueur = _LONGUEURS_IBAN.get(entete[:2])
        if longueur is None:
            continue
        suite = _SUITES_IBAN[longueur].match(texte, debut.start() + len(debut.group(1)))
        if suite is None:
            continue
        compact = entete + re.sub(r'[^A-Za-z0-9]', '', suite.group()).upper()
        rearrange = compact[4:] + compact[:4]
        chiffres = ''.join(c if c.isdigit() else str(ord(c) - ord('A') + 10) for c in rearrange)
        if int(chiffres) % 97 == 1:
            return True
    return False


_SYNDICAT = re.compile(r'\b(?:cgt|cfdt|fo|cfe[\W_]*cgc|cftc|unsa|sud|solidaires|fsu|force\s+ouvriere)\b')
_APPARTENANCE = re.compile(r'\b(?:adher\w*|adhesion\w*|syndiqu\w*|membres?|cartes?|encart\w*|militant\w*|delegu\w*|cotis\w*)\b')


def _appartenance_syndicale(texte: str) -> bool:
    # Même proposition, au plus six mots intercalés, dans les deux sens.
    for proposition in re.split(r'[.;!?\n]', texte):
        for syndicat in _SYNDICAT.finditer(proposition):
            for appartenance in _APPARTENANCE.finditer(proposition):
                gauche, droite = sorted([syndicat, appartenance], key=lambda m: m.start())
                if len(re.findall(r'\w+', proposition[gauche.end():droite.start()])) <= 6:
                    return True
    return False


_IDENTIFIANT_SECRET = re.compile(
    r'\b[a-z][a-z0-9_]*(?:api_key|apikey|secret|token|password|passwd|mot_de_passe)[a-z0-9_]*\b'
    r'|\b(?:api_key|apikey|secret|token|password|passwd|mot_de_passe)[a-z0-9_]*\b'
)


def _contient_identifiant_secret(valeur: str) -> bool:
    # Préserver les frontières camelCase avant de normaliser la casse.
    identifiants = ''.join(
        c for c in unicodedata.normalize('NFD', unicodedata.normalize('NFKC', valeur))
        if unicodedata.category(c) not in ('Mn', 'Cf')
    )
    identifiants = re.sub(r'([a-z])([A-Z])', r'\1_\2', identifiants)
    identifiants = re.sub(r'([A-Z])([A-Z][a-z])', r'\1_\2', identifiants).casefold()
    return any(m.group() not in {'token_limits', 'secretaire', 'secretaires', 'secretariat', 'secretariats'}
               for m in _IDENTIFIANT_SECRET.finditer(identifiants))


_ETABLISSEMENT = re.compile(
    r"\b(?:syndicats?\s+(?:mixtes?|intercommunal|intercommunaux|departementa(?:l|ux)|d['’](?:initiative|eau|assainissement|energie|irrigation)"
    r"|de\s+(?:copropriete|rivieres?|bassins?|l['’]eau)|des\s+(?:coproprietaires|eaux|rivieres))"
    r"|syndics?\s+de\s+copropriete)\b"
)

# Le nom ambigu doit désigner lui-même un ouvrage ou avoir un objet technique.
# Un thème général (le bassin, la commune, le projet) ne suffit jamais.
_EAU = r"(?:de[ \t]+l['’]|d['’])eau\b|des[ \t]+eaux[ \t]+(?:usees|pluviales|potables|brutes)\b"
_TRAITEMENT_EAU = re.compile(rf"\b(?:traitements?|politiques?)[ \t]+(?:{_EAU})")
_DETERMINANT = r"(?:ces?|chaque|[mts]on|[mts]es|[nv]otre|[nv]os|leurs?|un)"
# Ne pas avaler une précision inconnue (« réseau veineux », « traitement
# hormonal »). Une ponctuation, la reprise par un verbe ou un complément
# de temps permettent de situer la fin de l'objet, sans lire le reste du récit.
_FIN_OBJET = (
    r"$|[.,:;!?()\n]|(?:et|ou|puis|avant|apres|demain|"
    r"a[ \t]+[a-z]+(?:er|ir|re)|est|sont|sera|seront|aura|auront|"
    rf"[a-z]+e(?:nt)?[ \t]+(?:les?|la|une?|{_DETERMINANT})|"
    r"de[ \t]+la[ \t]+commune|communa(?:le?|ux|les))\b"
)
_STATION = re.compile(
    r"\bstations?[ \t]+de[ \t]+traitement\b"
    rf"(?=[ \t]*(?:{_FIN_OBJET}|(?:des[ \t]+eaux|[a-z]+ent|ferme|depend)\b))"
)
_DIAGNOSTIC_RESEAU = re.compile(
    rf"\bdiagnostics?[ \t]+(?:du|des|de[ \t]+{_DETERMINANT})[ \t]+reseaux?\b"
    rf"(?=[ \t]*(?:{_FIN_OBJET}|(?:d['’](?:eau|assainissement)|electriques?|"
    r"hydrauliques?|de[ \t]+(?:distribution|collecte))\b))"
)


# 0.94 (relecture du 28/12) : « M. Martin est parti à la retraite » était « une opinion politique », le syndic de l'immeuble « une
# appartenance syndicale ». Ici, c'est la grammaire qui exclut une personne : « une enceinte » est un mur ou un haut-parleur, « elle
# est enceinte » reste refusé. La santé ne s'ouvre pas : traitement, diagnostic, handicap, cabinet médical restent refusés
# (B-1088, cinq passes de règles l'avaient rouverte à chaque fois) ; le refus dit maintenant quel mot retirer.
_NEUTRES = tuple(re.compile(m) for m in (
    # Le verbe partir, et « tirer parti de ». « Au parti », « le parti » gardent leur motif.
    r"\b(?:est|sont|etait|etaient|sera|seront|serait|soit|suis|sommes|etes|es|etre|deja|pas|bien|vite|tot|tard|enfin)[ \t]+parti\b"
    r"(?![ \t]+(?:politique|socialiste|communiste|republicain|ecologiste))",
    r"\btir\w+[ \t]+parti\b|\bparti[ \t]+pris\b|\bpr(?:end|enons|enez|ennent|is|endre)\w*[ \t]+le[ \t]+parti[ \t]+d(?:e[ \t]+|['’])(?:\w+[ \t]+)?\w+(?:er|ir|re)\b",
    # Le syndic gère l'immeuble ; le conseil syndical est celui des copropriétaires.
    r"\bsyndics?\b|\bconseils?[ \t]+syndica(?:l|ux)\b",
    # Un nom, avec son article.
    r"(?:\b(?:une|cette|son|notre|leur)[ \t]+|\b[ld]['’][ \t]*)enceinte\b",
    r"\bpolitiques?[ \t]+(?:de[ \t]+|d['’][ \t]*)?(?:prix|tarif\w*|remises?|annulations?|retours?|remboursements?|paiements?|livraisons?|garanties?|commerciales?)\b",
    # Une assemblée, ou des travaux : pas le bulletin de quelqu'un.
    r"\b(?:assemblee|ag|syndic|copropri\w+|conseil)\b[^.;!?\n]{0,30}\bvote\b"
    r"|\bvote[ \t]+(?:(?:de|des|du|les|le|la)[ \t]+|l['’][ \t]*)*(?:travaux|budgets?|ravalements?|devis|comptes?|charges|resolutions?|toitures?|facades?)\b",
))
#: Un animal dans la même phrase : sa race n'est l'origine de personne.
_ANIMAL = re.compile(
    r"\b(?:chien(?:ne)?s?|chiots?|chat(?:te|on)?s?|chevaux|cheval|juments?|poneys?|animal|animaux|vaches?|brebis|moutons?|chevres?|lapins?|caniches?|bergers?|"
    r"bichons?|labradors?|terriers?|epagneuls?|toilettages?|elevages?|veterinaires?)\b")
_RACE_D_UN_ANIMAL = re.compile(r"\braces?\b(?![ \t]+(?:noire?|blanche?|arabe|juive?|asiatique|africaine?|metisse?|humaine)s?\b)")


def _contexte_professionnel(texte: str) -> str:
    """Seule l'expression reconnue est neutre. Le reste de la phrase garde ses motifs."""
    contexte = _TRAITEMENT_EAU.sub(' ', texte)
    contexte = _STATION.sub(' ', contexte)
    contexte = _DIAGNOSTIC_RESEAU.sub(' ', contexte)
    contexte, nombre = _ETABLISSEMENT.subn(' ', contexte)
    for neutre in _NEUTRES:
        contexte = neutre.sub(' ', contexte)
    contexte = ''.join(_RACE_D_UN_ANIMAL.sub(' ', phrase) if _ANIMAL.search(phrase) else phrase for phrase in re.split(r'([.;!?\n])', contexte))
    if nombre and not _APPARTENANCE.search(texte) and not _SYNDICAT.search(texte):
        contexte = re.sub(r'\ble\s+syndicat\b', ' ', contexte)
    return contexte


UUID_ISOLE = re.compile(r'(?<![\w/-])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![\w/-])')
_JETON_LONG = re.compile(r'\b(?=[a-z0-9_/-]{24,}\b)(?=(?:[a-z_/-]*\d){4})(?=[a-z0-9_/-]*[a-z])[a-z0-9_/-]+\b')
_DATE_FICHIER = re.compile(r'(?:^|(?<=[_-]))(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{8}|[0-9]{6})(?=[_-]|$)')


def _nom_date(nom: str) -> bool:
    """Reconnaître un nom composé avec une date isolée, sans absoudre une suite opaque."""
    def sans_date(m: re.Match[str]) -> str:
        valeur = m.group()
        try:
            date.fromisoformat(valeur + '01' if len(valeur) == 6 else valeur)
        except ValueError:
            return valeur
        return ''

    reste = _DATE_FICHIER.sub(sans_date, nom)
    if reste == nom or len(re.findall(r'\d', reste)) >= 4:
        return False
    mots = re.split(r'[-_]+', reste.strip('-_'))
    return len(mots) >= 2 and all(re.fullmatch(r'[a-z][a-z0-9]{0,18}', mot) for mot in mots)


#: Ce que la personne peut faire. Un secret ne se cite jamais ; le mot qui l'annonce, si.
_AUTREMENT = "Si ce mot parle d'autre chose, redis ta phrase sans lui."
_AILLEURS = 'Garde un secret dans un gestionnaire de mots de passe, jamais ici.'
_SANS_LA_SUITE = "Redis ta phrase sans elle, avec le nom du projet, du client ou de l'appareil."


def _tel_qu_ecrit(valeur: str, trouve: str) -> str:
    """Le mot en cause, avec ses accents et sa casse."""
    mots = trouve.split()
    for debut in range(len(ecrits := re.findall(r"[^\W_]+(?:[-'’][^\W_]+)*", valeur))):
        if [_normaliser(m) for m in ecrits[debut:debut + len(mots)]] == mots:
            return ' '.join(ecrits[debut:debut + len(mots)])
    return trouve


def motif_sensible(valeur: Any, *, identifiants: frozenset[str] = frozenset()) -> str | None:
    cause = _cause(valeur, identifiants)
    return cause[0] if cause else None


def _cause(valeur: Any, identifiants: frozenset[str]) -> tuple[str, str] | None:
    """Le motif, puis la fin de la phrase : ce qui l'a déclenché et quoi faire. « Sinon on devine » (un testeur, 28/12/2026)."""
    if isinstance(valeur, dict):
        return _cause(list(valeur.items()), identifiants)
    if isinstance(valeur, (list, tuple)):
        return next((cause for v in valeur if (cause := _cause(v, identifiants))), None)
    if not isinstance(valeur, str):
        return None
    texte = _normaliser(valeur)

    def mot(trouve: re.Match[str]) -> str:
        return f", à cause du mot « {_tel_qu_ecrit(valeur, trouve.group())} ». {_AUTREMENT}"

    def annonce(trouve: re.Match[str]) -> str:
        return f", annoncé par « {' '.join(re.findall(r'[a-z]+', trouve.group()))} ». {_AILLEURS}"

    suite = f", à cause d'une longue suite de lettres et de chiffres. {_SANS_LA_SUITE}"
    banque = ', à cause d’un numéro de compte ou de carte. Garde-le hors de la mémoire.'
    # Garder les racines de secrets dans les identifiants concaténés. Seuls
    # les noms professionnels explicites (« secrétaire ») sont exceptés.
    if _contient_identifiant_secret(valeur):
        return 'une clé ou un jeton secret', f", annoncé par un mot comme « secret », « token » ou « password ». {_AILLEURS}"
    if trouve := MOTIFS[0].search(texte):
        return 'un mot de passe ou une clé secrète', annonce(trouve)
    if trouve := MOTIFS[1].search(texte):
        return 'une coordonnée bancaire ou un jeton secret', annonce(trouve)
    if any(m.search(texte) for m in MOTIFS[2:4]):
        return 'une coordonnée bancaire ou un jeton secret', suite
    contexte = _contexte_professionnel(texte)
    if trouve := MOTIFS[4].search(contexte):
        return 'une information de santé', mot(trouve)
    # « prie » reste une conviction religieuse comme dans la base (politesse
    # différée au portail humain, B-1088) ; « parti en » n'est pas un parti.
    contexte = re.sub(r'\bparti(?:e|s|es)?\s+(?=en\b)', '', contexte)
    categories = ('une origine ethnique ou raciale', 'une opinion politique',
                  'une conviction religieuse ou philosophique', 'une appartenance syndicale',
                  'une donnée génétique ou biométrique', 'une information de vie sexuelle')
    for motif_categorie, categorie in zip(MOTIFS[5:], categories, strict=True):
        if trouve := motif_categorie.search(contexte):
            return categorie, mot(trouve)
    if _appartenance_syndicale(texte):
        syndicat = _SYNDICAT.search(texte)
        return 'une appartenance syndicale', mot(syndicat) if syndicat else f'. {_AUTREMENT}'
    if _contient_iban(valeur):
        return 'une coordonnée bancaire (IBAN)', banque
    # Cartes : Luhn, pas les identifiants métier (SIRET) admis par le corpus.
    for suite in re.findall(r'(?<!\d)(?:\d[ .-]?){13,19}(?!\d)', texte):
        chiffres = re.sub(r'\D', '', suite)
        if not 13 <= len(chiffres) <= 19:
            continue
        if len(chiffres) == 14 and re.search(r'\bsiret\b', texte):
            continue
        valeurs = [int(c) for c in chiffres[::-1]]
        somme = sum((n * 2 - 9 if n * 2 > 9 else n * 2) if i % 2 else n
                    for i, n in enumerate(valeurs))
        if somme % 10 == 0:
            return 'une coordonnée bancaire (carte)', banque
    # Un UUID inconnu reste suspect même avec moins de quatre chiffres.
    if any(m.group() not in identifiants for m in UUID_ISOLE.finditer(texte)):
        return 'un jeton secret', suite
    for m in _JETON_LONG.finditer(texte):
        if m.group() not in identifiants and not _nom_date(m.group()):
            return 'un jeton secret', suite
    return None


def contient_sensible(valeur: Any) -> bool:
    return motif_sensible(valeur) is not None


def message_refus(valeur: Any, *, identifiants: frozenset[str] = frozenset()) -> str | None:
    if isinstance(valeur, dict):
        return message_refus(list(valeur.items()), identifiants=identifiants)
    if isinstance(valeur, (list, tuple)):
        return next((message for v in valeur if (message := message_refus(v, identifiants=identifiants))), None)
    cause = _cause(valeur, identifiants)
    if cause is None:
        return None
    motif, suite = cause
    if motif == 'une opinion politique' and re.search(r'\bpolitiques?\s+de\s+confidentialite\b', _normaliser(valeur)):
        return f"{MESSAGE_REFUS} Le mot « politique » l'a arrêtée. {_AUTREMENT}"
    return f'{MESSAGE_REFUS} Motif : {motif}{suite}'
