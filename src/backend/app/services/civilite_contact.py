"""Civilités dans les arguments de création de contact (0.90.2, lot civilite).

Campagne de personas du 08/12, Hélène, défaut 3 : « Ajoute Monsieur Martin,
12 rue des Lilas à Manosque, dans mes contacts… ». Mistral rendait
« Prénom : Monsieur », « Nom : Martin » ; Synthetic rendait « Prénom :
Martin » sans nom. La carte le montrait, mais une gérante confirme sans relire
chaque champ, et la fiche gardait l'erreur.

La remise en ordre est faite par le logiciel AVANT la carte : ce que la carte
montre est ce qui est enregistré. La fiche n'a pas de champ de civilité, la
civilité tombe donc.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Any

# Formes repliées (minuscules, sans accent, sans point final).
CIVILITES = frozenset({
    "monsieur", "madame", "mademoiselle",
    "m", "mme", "mlle", "mr",
    "me", "maitre",
    "dr", "docteur",
    "pr", "professeur",
})

_LIENS = frozenset({"et", "&", "ou", "/"})


def _replier(mot: str) -> str:
    sans_accent = "".join(
        c for c in unicodedata.normalize("NFKD", mot) if not unicodedata.combining(c)
    )
    return sans_accent.casefold().rstrip(".")


def est_civilite(mot: str) -> bool:
    """Vrai si le mot, seul, est une civilité (casse et point indifférents)."""
    return _replier(mot.strip()) in CIVILITES


def retirer_civilite(texte: str) -> str:
    """Retire la ou les civilités placées en tête d'un champ de nom.

    « Monsieur » -> « », « M. Jean » -> « Jean », « Madame Dupont » -> « Dupont ».
    Un prénom qui commence comme une civilité (« Marc », « Prudence ») ne bouge pas.
    """
    mots = texte.split()
    while mots and est_civilite(mots[0]):
        mots.pop(0)
        # Un couple : « M. et Mme », « Monsieur & Madame ».
        if len(mots) >= 2 and mots[0].casefold() in _LIENS and est_civilite(mots[1]):
            mots.pop(0)
    return " ".join(mots)


def _civilite_suivie_de(message: str, mot: str) -> bool:
    """Le message dit-il « <civilité> <mot> », sans autre nom juste après ?

    « Monsieur Martin, 12 rue… » établit que Martin est un nom de famille.
    « Monsieur Jean Martin » ne l'établit pas pour « Jean » : le mot suivant
    commence par une majuscule, c'est encore un nom, on ne devine rien.
    """
    cible = _replier(mot)
    # Un mot = lettres, apostrophes, traits d'union, points (M.).
    jetons = list(re.finditer(r"[^\W\d_][\w'’.-]*", message))
    for i in range(len(jetons) - 1):
        civilite = jetons[i].group()
        if not est_civilite(civilite):
            continue
        # « me », « m » en minuscule sont d'abord des pronoms (« tu peux me… ») :
        # seules les civilités écrites en toutes lettres valent en minuscule.
        if len(_replier(civilite)) <= 4 and not civilite[:1].isupper():
            continue
        suivant = jetons[i + 1]
        entre = message[jetons[i].end():suivant.start()]
        if entre.strip() or _replier(suivant.group().rstrip(".")) != cible:
            continue
        apres = jetons[i + 2] if i + 2 < len(jetons) else None
        if apres is not None:
            separation = message[suivant.end():apres.start()]
            if not separation.strip() and apres.group()[:1].isupper():
                continue
        return True
    return False


#: « Mets ces gens dans mes clients », « j'ai une nouvelle cliente » : la fiche naît à l'étape « client actif » (0.93, passe 8).
_EN_CLIENT_RE = re.compile(
    r"\b(?:dans|à|parmi|comme|en)\s+(?:(?:mes|nos|les|ma|mon|la|le)\s+)?(?:(?:liste|fichier|base|carnet)\s+(?:de\s+(?:mes\s+)?)?)?client(?:e|s|es)?\b(?!\s+(?:potentiel|à\s+prospecter))"
    r"|\b(?:nouveau|nouvelle|nouveaux|nouvelles)\s+client(?:e|s|es)?\b"
    r"|\b(?:ajout|enregistr|cré|not|rentr|import)\w*\s+(?:(?:un|une|ce|cette|ces|le|la|les|\w{1,2}['’])\s*)?(?:\w+\s+)?client(?:e|s|es)?\b(?!\s+potentiel)",
    re.IGNORECASE)
_FICHE_CLIENT = r"fiches?[\s-]+cli[ae]nte?s?\b"
_TYPE_FICHE_RE = re.compile(rf"\b{_FICHE_CLIENT}", re.IGNORECASE)
_PAS_ENCORE_RE = re.compile(
    r"\bprospects?\b|\bcli[ae]nte?s?\s+(?:potentiel|à\s+prospecter)|\bfuture?s?\s+cli[ae]nt"
    r"|\bpas\s+(?:encore\s+)?(?:une?\s+)?cli[ae]nt"
    rf"|\b(?:pas(?:\s+besoin)?|sans|aucune?|ni)\s+(?:encore\s+)?(?:(?:de|des|une?|la|les|d['’]une)\s+)?{_FICHE_CLIENT}",
    re.IGNORECASE,
)
CLIENT = "client actif"
_MOTS_DE_CLIENT = ("nouveau", "nouvelle", "nouveaux", "nouvelles", "client", "clients", "cliente", "clientes", "dans", "mes", "prospect", "prospects", "futur", "pas", "encore")


#: « Me Roy » est un avocat ; « tu peux me la mettre » ne nomme personne.
_CIVILITE = r"(?:\b(?:(?i:mr|mme|mlle|monsieur|madame|mademoiselle|dr|docteur|maître)\b\.?|M\b\.?|m\.|Me)\s+)"
#: Ce que la phrase peut dire d'une personne qui n'est pas cliente. Cela ne se lit que près de son nom.
_AUTRE_ROLE_RE = re.compile(
    r"\b(?:fournisseu(?:r|se)|grossiste|prestataire|partenaire|sous[\s-]traitante?|comptable|coll[èe]gue|salari[ée]e?|employ[ée]e?|apprentie?)s?\b"
    r"|\bsimples?\s+contacts?\b|\b(?:à|dans|parmi|en|avec)\s+(?:(?:mes|nos|les|mon|le)\s+)?contacts?\b", re.IGNORECASE)
#: Ce qui sépare deux personnes dans une phrase, et ce qui les met dans la même liste.
_COUPE_RE = re.compile(r"\b(?:et|puis|ainsi\s+que|mais)\b|[.!?;](?=\s|$)|\n", re.IGNORECASE)
_MEME_LISTE_RE = re.compile(r"[\s,&]*(?:(?:et|puis|ainsi\s+que)\s+)?(?:(?:de|du|des|la|le|les|pour|à|chez|avec)\s+|[ld]['’]\s*)*", re.IGNORECASE)
_FICHE_DEJA_LA_RE = re.compile(rf"\b(?:la|ma|ta|cette|les|mes|tes|ces)\s+{_FICHE_CLIENT}", re.IGNORECASE)
_PETITS_MOTS = frozenset(("aux", "avec", "chez", "dans", "des", "les", "mes", "nos", "pour", "sur", "une"))


def _mots_du_nom(fiche: dict[str, Any]) -> set[str]:
    noms = " ".join(str(fiche.get(champ) or "") for champ in ("first_name", "last_name", "company"))
    return {_replier(mot) for mot in re.findall(r"[^\W\d_]{3,}", noms)} - _PETITS_MOTS


def _autour_du_nom(message: str, fiche: dict[str, Any], autres: Iterable[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Les mots qui regardent cette personne : entre le nom d'avant et le nom d'après, sans passer un « et » ni une fin de phrase.

    Puis ceux qu'elle partage avec la liste où elle est : « Rexel et Sanidis, mes fournisseurs ». Vides si la phrase ne la nomme pas."""
    siens = _mots_du_nom(fiche)
    connus = [_mots_du_nom(autre) for autre in autres] + [{_replier(m[1])} for m in re.finditer(rf"{_CIVILITE}([^\W\d_][\w'’-]*)", message)]
    texte = re.sub(_CIVILITE, lambda m: " " * len(m.group()), message)
    noms: list[tuple[int, int, set[str]]] = []
    for mot in re.finditer(r"[^\W\d_]{3,}", texte):
        if (replie := _replier(mot.group())) not in siens.union(*connus):
            continue
        if noms and re.fullmatch(r"[ '’-]*(?:(?:de|du|des|la|le|les) |[ld]['’])*", texte[noms[-1][1]:mot.start()], re.IGNORECASE):
            noms[-1] = (noms[-1][0], mot.end(), noms[-1][2] | {replie})
        else:
            noms.append((mot.start(), mot.end(), {replie}))
    # Avant chaque nom et après le dernier : ce qui reste au nom d'avant, ce qui va au nom d'après.
    bords = [0, *(fin for _, fin, _ in noms)]
    entre = [texte[debut:fin] for debut, fin in zip(bords, [*(debut for debut, _, _ in noms), len(texte)], strict=True)]
    avant, apres = [""] * len(entre), [""] * len(entre)
    for rang, morceau in enumerate(entre):
        coupes = list(_COUPE_RE.finditer(morceau))
        virgule = morceau.rfind(",") if 0 < rang < len(entre) - 1 else -1
        if coupes:
            avant[rang], apres[rang] = morceau[:coupes[0].start()], morceau[coupes[-1].end():]
        elif virgule >= 0:
            avant[rang], apres[rang] = morceau[:virgule], morceau[virgule:]
        else:
            avant[rang], apres[rang] = morceau, "" if rang else morceau
    a_elle: list[str] = []
    a_sa_liste: list[str] = []
    for rang, (_, _, mots) in enumerate(noms):
        if not mots & siens or (not mots <= siens and any(mots <= autre for autre in connus)):
            continue
        # « … que ma fiche client », après le nom, parle d'une autre fiche, déjà là.
        a_elle += [apres[rang], _FICHE_DEJA_LA_RE.sub(" ", avant[rang + 1])]
        premier, dernier = rang, rang + 1
        while premier and _MEME_LISTE_RE.fullmatch(entre[premier]):
            premier -= 1
        while dernier < len(noms) and _MEME_LISTE_RE.fullmatch(entre[dernier]):
            dernier += 1
        a_sa_liste += [apres[premier], _FICHE_DEJA_LA_RE.sub(" ", avant[dernier])]
    return a_elle, a_sa_liste


def _ce_qu_elle_en_dit(message: str, fiche: dict[str, Any], autres: Iterable[dict[str, Any]]) -> str:
    """« client », « autre » (un fournisseur, un simple contact), « pas encore » (un prospect), ou rien de particulier."""
    from app.services.oreille import entendu

    for zones in _autour_du_nom(message, fiche, autres):
        for motifs, verdict in (((_PAS_ENCORE_RE,), "pas encore"), ((_EN_CLIENT_RE, _TYPE_FICHE_RE), "client"), ((_AUTRE_ROLE_RE,), "autre")):
            if any(entendu(motif, zone, _MOTS_DE_CLIENT) for motif in motifs for zone in zones):
                return verdict
    return ""


def noter_l_etape(arguments: dict[str, Any], message: str, autres: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    """L'étape dite par la personne, jamais celle qu'un modèle ajouterait de lui-même. « Garde-les avec ma clientèle », « ils m'ont acheté
    du vin au salon », « dan mes client » : le champ `deja_client` porte ce qu'il a compris, et la carte montre l'étape (passe 9).

    La phrase parle de ranger des clients : les personnes nommées le sont toutes, sauf celle qu'elle appelle autrement, tout près de son
    nom (« Rexel, mon fournisseur »). Le reste ne se devine pas : la carte dit où la fiche se range, avant l'accord.

    `autres` : les autres fiches demandées dans le même tour."""
    from app.services.oreille import entendu

    def compris(fiche: dict[str, Any]) -> str:
        return str(fiche.get("deja_client")).strip().lower()

    ranges = {k: v for k, v in arguments.items() if k not in ("stage", "etape", "deja_client")}
    autres = list(autres)
    # « Sé dé nouvo clien de la foire, met lé dan mon carné » : la même phrase, entendue (passe 11). La carte montre l'étape.
    # Le type de fiche suffit, même sans verbe. Un nom de pièce jointe ne donne pas le statut.
    texte = re.sub(r"\[Fichiers joints\s*:[^\]]*\]", "", message or "", flags=re.IGNORECASE)
    dit = _ce_qu_elle_en_dit(texte, ranges, autres)
    if not dit and entendu(_PAS_ENCORE_RE, texte, _MOTS_DE_CLIENT) and not any(
            _ce_qu_elle_en_dit(texte, autre, [ranges, *(a for a in autres if a is not autre)]) == "pas encore" for autre in autres):
        dit = "pas encore"  # Un prospect nommé à côté ne retient que lui.
    if not dit and any(entendu(motif, texte, _MOTS_DE_CLIENT) for motif in (_TYPE_FICHE_RE, _EN_CLIENT_RE)):
        # Le modèle qui a mis l'une parmi les clients et pas l'autre a fait la différence lui-même.
        dit = "autre" if compris(arguments) == "false" and any(compris(autre) == "true" for autre in autres) else "client"
    if dit == "client" or (compris(arguments) == "true" and dit != "pas encore"):
        ranges["etape"] = CLIENT
    return ranges


def ranger_civilite(arguments: dict[str, Any], message_utilisateur: str = "") -> dict[str, Any]:
    """Rend une copie des arguments de create_contact sans civilité mal rangée.

    - Une civilité seule ou en tête de `first_name` / `last_name` est retirée ;
      un champ qui n'était qu'une civilité disparaît.
    - Prénom sans nom, alors que le message de la personne écrit la civilité
      immédiatement suivie de ce mot : ce mot est un nom de famille, il passe
      du prénom au nom. Sans cette preuve, rien n'est deviné.
    """
    ranges = dict(arguments)
    for champ in ("first_name", "last_name"):
        valeur = ranges.get(champ)
        if not isinstance(valeur, str):
            continue
        nettoye = retirer_civilite(valeur)
        if nettoye != valeur.strip():
            if nettoye:
                ranges[champ] = nettoye
            else:
                ranges.pop(champ)

    prenom = ranges.get("first_name")
    nom = ranges.get("last_name")
    nom_vide = not (isinstance(nom, str) and nom.strip())
    if (isinstance(prenom, str) and prenom.strip() and len(prenom.split()) == 1
            and nom_vide and isinstance(message_utilisateur, str)
            and _civilite_suivie_de(message_utilisateur, prenom.strip())):
        ranges["last_name"] = prenom.strip()
        ranges.pop("first_name")
    return ranges
