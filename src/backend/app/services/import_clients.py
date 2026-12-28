"""Lire un vrai fichier de clients (0.93).

Export d'un logiciel de devis, d'Outlook ou tableur tenu à la main : « Raison sociale », « Code postal », « Ville »,
« Portable », « Adresse mail », un titre au-dessus du tableau, un code postal devenu 4200. Seuls le nom et le prénom
passaient, un classeur titré était refusé en entier, et réimporter le même fichier doublait les fiches. Une fiche sans
adresse complète ne donne pas de PDF : le devis se bloquait deux semaines plus tard.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from typing import Any, NamedTuple

from app.services.civilite_contact import retirer_civilite

#: L'en-tête replié (sans accent, ponctuation ni casse) et le champ qu'il remplit. La première règle qui convient gagne.
_REGLES: tuple[tuple[str, str], ...] = (
    ("email", r"\b(?:e ?mails?|mails?|courriels?|messagerie)\b"),
    ("", r"\b(?:livraison|site|web|internet|fax|telecopie|chantier)\b"),
    ("phone", r"\b(?:tel|tels|telephone|telephones|portable|mobile|gsm)\b"),
    ("code_postal", r"^(?:code postal|cp|c p|zip)\b"),
    ("ville", r"^(?:ville|commune|localite)\b"),
    ("complement", r"^(?:complement|suite)\b|^adresse (?:ligne )?2\b|\bcomplementaire\b"),
    ("address", r"^(?:adresse|rue|voie|numero et rue|n et rue)\b"),
    ("pays", r"^pays\b"),
    ("company", r"^(?:raison sociale|denomination(?: sociale)?|enseigne|organisation|organisme|etablissement|nom commercial|"
                r"nom (?:de l |de la |d )?(?:entreprise|societe|structure))$"),
    ("first_name", r"^prenoms?(?: (?:du |de la )?(?:contact|client|personne))?$"),
    ("last_name", r"^(?:nom de famille|nom d usage|nom (?:du )?contact)$"),
    ("client", r"^(?:clients?|nom (?:du |des )?clients?|destinataire)$"),
    ("personne", r"^(?:contacts?|interlocuteur|nom complet|nom (?:et )?prenom|prenom (?:et )?nom|responsable|a l attention de)$"),
    ("notes", r"^(?:observations?|commentaires?|divers|memo|informations?|infos?)$"),
)
#: Ce que l'aperçu montre à la place de ces champs de passage.
_VERS_LA_FICHE = {"code_postal": "address", "ville": "address", "complement": "address", "pays": "address", "client": "company", "personne": "last_name"}


def _replier(entete: Any) -> str:
    plat = unicodedata.normalize("NFKD", str(entete or "").casefold())
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in plat if not unicodedata.combining(c))).split())


def champ_de_passage(entete: Any) -> str | None:
    replie = _replier(entete)
    return next((champ for champ, motif in _REGLES if re.search(motif, replie)), None) or None


def champ_de_la_fiche(entete: Any) -> str | None:
    champ = champ_de_passage(entete)
    return _VERS_LA_FICHE.get(champ, champ) if champ else None


def rang_de_l_entete(lignes: Sequence[Sequence[Any]], connue: Callable[[Any], bool]) -> int:
    """La ligne des titres de colonnes : la première des dix qui en reconnaît au moins deux, sinon la première."""
    for rang, ligne in enumerate(lignes[:10]):
        if sum(1 for case in ligne if isinstance(case, str) and case.strip() and (connue(case) or champ_de_passage(case))) >= 2:
            return rang
    return 0


def _texte(valeur: Any) -> str:
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    return " ".join(str(valeur).split()) if valeur is not None else ""


def code_postal(valeur: Any) -> str:
    """Un tableur lit 04200 comme le nombre 4200."""
    texte = _texte(valeur)
    return texte.zfill(5) if texte.isdigit() and len(texte) == 4 else texte


def telephone(valeur: Any) -> str:
    texte = _texte(valeur)
    if re.fullmatch(r"[1-9]\d{8}", texte):
        texte = "0" + texte
        return " ".join(texte[i:i + 2] for i in range(0, 10, 2))
    return texte


def completer(fiche: dict[str, Any], passages: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    """Pose les cases dont l'en-tête n'est pas celui de THÉRÈSE, sans jamais remplacer une valeur déjà lue."""
    lus: dict[str, list[str]] = {}
    for champ, valeur in passages:
        texte = {"code_postal": code_postal, "phone": telephone}.get(champ, _texte)(valeur)
        if texte:
            lus.setdefault(champ, []).append(texte)
    for client in lus.get("client", []):
        nu = retirer_civilite(client)
        lus.setdefault("last_name" if nu != client else "company", []).append(nu or client)
    for personne in lus.get("personne", []):
        lus.setdefault("last_name", []).append(retirer_civilite(personne) or personne)
    if fiche.get("phone"):
        fiche["phone"] = telephone(fiche["phone"])
    restes = []
    for champ in ("company", "first_name", "last_name", "email", "phone"):
        valeurs = [v for v in dict.fromkeys(lus.get(champ, [])) if v != fiche.get(champ)]
        if valeurs and not fiche.get(champ):
            fiche[champ] = valeurs.pop(0)
        restes += [f"{'Autre téléphone' if champ == 'phone' else 'Autre e-mail'} : {v}" for v in valeurs if champ in ("phone", "email")]
    rue = [t for t in (_texte(fiche.get("address")), *lus.get("address", []), *lus.get("complement", [])) if t]
    ville = " ".join([*lus.get("code_postal", [])[:1], *lus.get("ville", [])[:1]])
    pays = [p for p in lus.get("pays", [])[:1] if _replier(p) not in ("france", "fr")]
    morceaux = list(dict.fromkeys(rue))
    if ville and not any(_replier(ville) in _replier(m) for m in morceaux):
        morceaux.append(ville)
    if adresse := ", ".join([*morceaux, *pays]):
        fiche["address"] = adresse
    if notes := [n for n in (_texte(fiche.get("notes")) and fiche["notes"], *lus.get("notes", []), *restes) if n]:
        fiche["notes"] = "\n".join(notes)
    return fiche


#: Une adresse s'abrège d'un logiciel à l'autre, et ces petits mots ne disent rien.
_LIENS = frozenset(["au", "aux", "de", "des", "du", "en", "et", "la", "le", "les"])
_ABREGES = {"all": "allee", "av": "avenue", "ave": "avenue", "bat": "batiment", "bd": "boulevard", "bld": "boulevard", "ch": "chemin", "che": "chemin",
            "imp": "impasse", "lot": "lotissement", "pl": "place", "r": "rue", "res": "residence", "rte": "route", "st": "saint", "ste": "sainte"}
_FORMES = frozenset(["ei", "eirl", "eurl", "sa", "sarl", "sas", "sasu", "sci", "scop", "scp", "selarl", "snc"])
#: Avec un seul autre mot, ce n'est encore qu'un nom de famille : « De Luca », « M. et Mme Martin », « Famille Roy ».
_PARTICULES = _LIENS | frozenset(["al", "ben", "consorts", "da", "di", "el", "epoux", "famille", "m", "madame", "mlle", "mme", "monsieur", "mr", "saint", "van", "von"])
_RAISONS = {"email": "même adresse e-mail", "phone": "même téléphone", "address": "même adresse"}
_CONTRAIRES = {"phone": "un autre téléphone", "email": "une autre adresse e-mail", "address": "une autre adresse"}


class _Vue(NamedTuple):
    """Une ligne ou une fiche telle qu'on la compare, repliée une seule fois."""

    mots: tuple[str, ...]
    prenom: str
    societe: frozenset[str]
    courriel: str
    telephone: str
    adresse: frozenset[str]
    notes: str


def _vue(porteur: Any) -> _Vue:
    def lire(champ: str) -> str:
        return str((porteur.get(champ) if isinstance(porteur, dict) else getattr(porteur, champ, None)) or "")

    prenom = _replier(lire("first_name"))
    return _Vue(
        mots=tuple(f"{prenom} {_replier(lire('last_name'))}".split()), prenom=prenom,
        societe=frozenset(_replier(lire("company")).split()) - _LIENS,
        courriel=lire("email").strip().casefold(), telephone=re.sub(r"\D", "", lire("phone"))[-9:],
        adresse=frozenset(_ABREGES.get(mot, mot) for mot in _replier(lire("address")).split()) - _LIENS,
        notes=re.sub(r"\D", "", lire("notes")),
    )


def _coordonnees(ici: _Vue, la: _Vue) -> tuple[list[str], list[str]]:
    """Ce qui concorde et ce qui contredit. Un champ vide ne dit rien."""
    lus = {
        "email": (ici.courriel, la.courriel, ici.courriel == la.courriel),
        # Le second numéro d'une fiche est rangé dans ses notes.
        "phone": (ici.telephone, la.telephone, ici.telephone == la.telephone or (len(ici.telephone) == 9 and ici.telephone in la.notes)
                  or (len(la.telephone) == 9 and la.telephone in ici.notes)),
        "address": (ici.adresse, la.adresse, ici.adresse <= la.adresse or la.adresse <= ici.adresse),
    }
    concorde = [champ for champ, (un, autre, pareil) in lus.items() if un and autre and pareil]
    contredit = [champ for champ, (un, autre, pareil) in lus.items() if un and autre and not pareil]
    maison = [mot for mot in min(ici.adresse, la.adresse, key=len) if not re.fullmatch(r"\d{5}", mot)]
    if "address" in concorde and len(maison) < 3 and not any(mot[0].isdigit() for mot in maison):
        concorde.remove("address")  # La même ville n'est pas la même maison.
    return concorde, contredit


def _joignable(vue: _Vue) -> bool:
    return bool(vue.courriel or vue.telephone or vue.adresse)


def _apporte(ligne: _Vue, fiche: _Vue) -> bool:
    """La ligne pose-t-elle une coordonnée que la fiche n'a pas ? Sinon, la rapprocher n'écrit rien : personne n'y perd."""
    return bool((ligne.courriel and not fiche.courriel) or (ligne.telephone and not fiche.telephone) or (ligne.adresse and not fiche.adresse))


def _meme_societe(ici: _Vue, la: _Vue) -> bool:
    """« SARL Garage Mistral » est le Garage Mistral ; « SCI Les Pins » n'est pas « SARL Les Pins »."""
    return ici.societe == la.societe or (ici.societe - _FORMES == la.societe - _FORMES and not (ici.societe & _FORMES and la.societe & _FORMES))


#: Une liste, pas un début de mot : « Jean » n'est pas « Jeanne », « Luc » n'est pas « Lucie ».
_DIMINUTIFS = {
    "alex": "alexandre alexandra alexis", "bea": "beatrice", "ben": "benjamin benoit", "caro": "caroline", "cathy": "catherine", "chris": "christophe christian christine christelle",
    "clem": "clement clementine", "dan": "daniel daniele danielle", "dom": "dominique", "domi": "dominique", "flo": "florence florian", "fred": "frederic frederique",
    "gab": "gabriel gabrielle", "greg": "gregory", "isa": "isabelle", "jo": "joseph joel joelle jonathan jocelyn jocelyne", "manu": "emmanuel emmanuelle manuel", "max": "maxime maximilien",
    "mick": "mickael", "mika": "mickael", "nath": "nathalie", "nico": "nicolas", "pat": "patrick patricia", "phil": "philippe", "raph": "raphael", "sam": "samuel", "seb": "sebastien",
    "steph": "stephane stephanie", "theo": "theodore", "tony": "anthony antoine", "vero": "veronique", "xav": "xavier"}


def _initiales(ici: _Vue, la: _Vue) -> bool:
    """« J. Martin », « JP Martin » à côté de Jean-Pierre Martin, « Jo » à côté de Joseph."""
    court, entier = sorted((ici, la), key=lambda vue: len(vue.prenom))
    noms = [vue.mots[len(vue.prenom.split()):] for vue in (court, entier)]
    entiers = (entier.prenom[:1], "".join(mot[0] for mot in entier.prenom.split()))
    return bool(court.prenom) and noms[0] == noms[1] and (court.prenom.replace(" ", "") in entiers or entier.prenom in _DIMINUTIFS.get(court.prenom, "").split())


def _compris(court: _Vue, entier: _Vue) -> bool:
    return not Counter(court.mots) - Counter(entier.mots)


def _noms(ici: _Vue, la: _Vue) -> int:
    """3 : le même nom entier. 2 : le même, mais incomplet, retourné ou en initiales. 1 : une personne et une entreprise, une adresse
    sans nom, ou le même prénom avec un autre nom. 0 : deux clients."""
    if ici.societe and la.societe and not _meme_societe(ici, la):
        return 0
    ensemble = bool(ici.societe and la.societe)
    if not ici.mots or not la.mots:
        return (3 if ici.mots == la.mots and ici.societe == la.societe else 2) if ensemble else 1
    if ici.mots == la.mots:
        return 3 if ensemble or len(set(ici.mots) - _PARTICULES) > 1 else 2
    if _compris(ici, la) or _compris(la, ici) or _initiales(ici, la):
        return 2
    return int(bool(ici.prenom) and ici.prenom == la.prenom)


def _sa_boite(vue: _Vue) -> bool:
    """« anne@… » est à Anne, « contact@mistral… » au Garage Mistral. « gestion@syndic… » peut servir à tout le monde."""
    boite = vue.courriel.split("@")[0] if vue.prenom else vue.courriel
    return any(len(mot) > 2 and mot in boite for mot in vue.prenom.split() or vue.societe)


def _preuve(ligne: _Vue, fiche: _Vue) -> int:
    """À quel point cette ligne et cette fiche sont la même personne ; 0 dans le doute, et ce seront deux fiches.

    Il faut une chose qui concorde et rien qui contredise. Un nom de famille seul ne suffit jamais. Une seule exception : sa propre
    boîte, qui porte son nom (« anne@… »), dit que c'est elle, même quand elle a changé de numéro, d'adresse ou de nom."""
    noms, (concorde, contredit) = _noms(ligne, fiche), _coordonnees(ligne, fiche)
    a_elle = "email" in concorde and _sa_boite(ligne)
    if contredit:
        # La moins forte des preuves : une autre fiche que rien ne contredit passe devant.
        return int(noms == 3 and a_elle and len(contredit) == 1)
    if noms == 2:
        # Sous le même toit, « Martin » peut être l'un ou l'autre : la maison ne suffit que si le nom est écrit pareil.
        sure = concorde not in ([], ["address"]) or (ligne.mots == fiche.mots and (bool(concorde) or not _apporte(ligne, fiche)))
    else:
        sure = noms == 3 or (noms == 1 and "email" in concorde and (a_elle or not (ligne.mots and fiche.mots)))
    exacte = ligne.mots == fiche.mots and ligne.societe == fiche.societe
    return 2 + 16 * ("email" in concorde) + 8 * ("phone" in concorde) + 4 * ("address" in concorde) + 2 * exacte if sure else 0


def sans_appauvrir(lu: dict[str, Any], contact: Any) -> dict[str, Any]:
    """« Manosque » ne remplace pas « 1 rue Haute, 04100 Manosque », ni « J. Martin » Jean Martin, ni « Martin Jean » des colonnes inversées."""
    ligne, fiche = _vue(lu), _vue(contact)
    garder = {champ for champ, moins, plus in (("address", ligne.adresse, fiche.adresse), ("company", ligne.societe, fiche.societe)) if moins < plus}
    if ligne.telephone != fiche.telephone and len(ligne.telephone) == 9 and ligne.telephone in fiche.notes:
        garder.add("phone")  # Son second numéro, déjà noté : il ne prend pas la place du premier.
    if ligne.mots != fiche.mots and (_compris(ligne, fiche) or (_initiales(ligne, fiche) and len(ligne.prenom) < len(fiche.prenom))):
        garder |= {"first_name", "last_name"}
    return {champ: valeur for champ, valeur in lu.items() if champ not in garder}


def _dire_la_fiche(lu: dict[str, Any], ligne: _Vue, contact: Any, fiche: _Vue) -> str:
    """Ce que cette ligne change et qui mérite un regard : une valeur remplacée, un autre nom, un rapprochement sur le nom seul."""
    concorde, contredit = _coordonnees(ligne, fiche)
    if contredit:
        return f"{contact.display_name} : {getattr(contact, contredit[0])} remplacé par {lu[contredit[0]]}. Même nom, même adresse e-mail."
    if ligne.mots and fiche.mots and not _compris(ligne, fiche) and not (_initiales(ligne, fiche) and len(ligne.prenom) < len(fiche.prenom)):
        raisons = ["même prénom"] * (bool(ligne.prenom) and ligne.prenom == fiche.prenom) + [_RAISONS[champ] for champ in concorde]
        return f"{contact.display_name} s’appelle maintenant {_nom_de(lu)} : {', '.join(raisons)}."
    if not concorde and _apporte(ligne, fiche) and _joignable(fiche):
        return f"Fiche {_de(contact.display_name)} complétée sur le nom seul : ni téléphone, ni e-mail, ni adresse en commun. Si c’est quelqu’un d’autre, sépare les deux."
    if _noms(ligne, fiche) == 1 and not (_sa_boite(ligne) or _sa_boite(fiche)):
        return f"{_nom_de(lu)} et {contact.display_name} partagent {lu['email']} : une seule fiche. Si ce sont deux clients, sépare les deux."
    return ""


def _dire_a_part(lu: dict[str, Any], ligne: _Vue, proches: Iterable[tuple[Any, _Vue]]) -> str:
    """La ligne ouvre sa propre fiche à côté d'une autre qui lui ressemble."""
    partage = ""
    for contact, fiche in proches:
        if _noms(ligne, fiche) > 1:
            contraires = " et ".join(_CONTRAIRES[champ] for champ in _CONTRAIRES if champ in _coordonnees(ligne, fiche)[1])
            return (f"{_nom_de(lu)} a sa propre fiche : {contact.display_name} est déjà là, "
                    f"{f'avec {contraires}' if contraires else 'et rien d’autre que le nom ne les rapproche'}. Si c’est la même personne, garde une seule des deux.")
        if not partage and ligne.courriel and ligne.courriel == fiche.courriel:
            partage = f"{_nom_de(lu)} a sa propre fiche : {lu['email']} est aussi l’adresse {_de(contact.display_name)}."
        elif not partage and ligne.telephone and ligne.telephone == fiche.telephone:
            partage = f"{_nom_de(lu)} a sa propre fiche : {lu['phone']} est aussi le téléphone {_de(contact.display_name)}."
    return partage


def _nom_de(lu: dict[str, Any]) -> str:
    return " ".join(str(lu.get(champ) or "") for champ in ("first_name", "last_name")).strip() or str(lu.get("company") or "")


def _de(nom: str) -> str:
    return f"d’{nom}" if _replier(nom)[:1] in ("a", "e", "i", "o", "u") else f"de {nom}"


def _cles(vue: _Vue) -> list[tuple[str, Any]]:
    """Par où deux fiches peuvent se ressembler : on ne compare pas tout le fichier à tout le carnet."""
    cles = [("email", vue.courriel), ("phone", vue.telephone), ("nom", frozenset(vue.mots)), ("famille", vue.mots[len(vue.prenom.split()):]), ("societe", vue.societe - _FORMES)]
    return [(genre, valeur) for genre, valeur in cles if valeur]


def rapprocher(fiches: Sequence[dict[str, Any]], contacts: Sequence[Any]) -> list[tuple[list[Any], str]]:
    """Pour chaque ligne du fichier, les fiches déjà là, et ce qu'il faut dire d'un rapprochement ou d'une séparation qui n'est pas sûr.

    La ligne la mieux prouvée prend sa fiche la première. Une autre ne la rejoint que si elle porte le même nom et ne la contredit pas :
    Paul, qui partage l'adresse d'Anne, remplaçait Anne, et ses factures passaient à son nom."""
    lignes, connues = [_vue(fiche) for fiche in fiches], [_vue(contact) for contact in contacts]
    ou: dict[tuple[str, Any], list[int]] = {}
    for rang, vue in enumerate(connues):
        for cle in _cles(vue):
            ou.setdefault(cle, []).append(rang)
    proches = [sorted({rang for cle in _cles(ligne) for rang in ou.get(cle, ())}) for ligne in lignes]
    preuves = [{rang: force for rang in voisins if (force := _preuve(ligne, connues[rang]))} for ligne, voisins in zip(lignes, proches, strict=True)]
    prises: dict[int, list[_Vue]] = {}
    trouvees: list[list[int]] = [[] for _ in lignes]
    for force in sorted({force for preuve in preuves for force in preuve.values()}, reverse=True):
        for numero, ligne in enumerate(lignes):
            if trouvees[numero]:
                continue
            trouvees[numero] = [rang for rang, sienne in preuves[numero].items() if sienne == force and all(
                autre.mots == ligne.mots and autre.societe == ligne.societe and not _coordonnees(ligne, autre)[1] for autre in prises.get(rang, ()))]
            if len(trouvees[numero]) == 1:
                prises.setdefault(trouvees[numero][0], []).append(ligne)
    rendu: list[tuple[list[Any], str]] = []
    for lu, ligne, rangs, voisins in zip(fiches, lignes, trouvees, proches, strict=True):
        note = ""
        if not rangs:
            note = _dire_a_part(lu, ligne, ((contacts[rang], connues[rang]) for rang in voisins))
        elif len(rangs) == 1:
            note = _dire_la_fiche(lu, ligne, contacts[rangs[0]], connues[rangs[0]])
        rendu.append(([contacts[rang] for rang in rangs], note))
    return rendu
