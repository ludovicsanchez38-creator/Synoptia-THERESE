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
_NOM_PROPRE_RE = re.compile(rf"(?:{_CIVILITE}\w[\w'’-]*|\b[A-ZÀ-Ý][\w'’-]+)(?:\s+[A-ZÀ-Ý][\w'’-]+)*")
#: Ce qui peut séparer « une fiche client » du nom de la personne à qui elle est destinée.
_JUSQU_AU_NOM_RE = re.compile(r"[\s,:«\"]*(?:(?:de|du|des|la|le|les|pour|à|au|aux|c['’]est|l['’]|d['’])[\s:]*)*", re.IGNORECASE)


#: « Rexel en simple contact », « Rexel, mon fournisseur », « Rexel (grossiste) », « Rexel qui est… » : ce nom a déjà sa qualité.
_SA_PROPRE_SUITE_RE = re.compile(r"\s*,?\s*(?:\(|(?:en|comme|est|sera|c['’]est|lui|elle|qui|mon|ma|notre|un|une|le|la)\b)", re.IGNORECASE)


def _mots_du_nom(fiche: dict[str, Any]) -> set[str]:
    noms = " ".join(str(fiche.get(champ) or "") for champ in ("first_name", "last_name", "company"))
    return {_replier(mot) for mot in re.findall(r"[^\W\d_]{3,}", noms)}


def _parle_de_lui(mention: re.Match[str], fiche: dict[str, Any], autres: Iterable[dict[str, Any]]) -> bool:
    """« Une fiche fournisseur pour Rexel et une fiche client pour Mme Durand » : Rexel n'est pas un client.

    Une fiche nommée dans la phrase ne prend l'étape que si « client » la désigne. Sinon, le prochain mail
    « à tous mes clients » partait aussi au fournisseur. Un nom lu ailleurs, dans un fichier, suit la phrase entière."""
    texte, siens = mention.string, _mots_du_nom(fiche)
    noms = [(n.start(), n.end(), {_replier(mot) for mot in re.findall(r"\w+", n.group())}) for n in _NOM_PROPRE_RE.finditer(texte)
            if not re.search(r"(?:^|[.!?\n])\s*$", texte[:n.start()]) or est_civilite(n.group().split()[0])]
    # Une demande dictée n'a pas de majuscule : les noms des fiches du tour s'y cherchent aussi.
    noms += [(m.start(), m.end(), {_replier(m.group())}) for m in re.finditer(r"[^\W\d_]{3,}", texte)
             if _replier(m.group()) in siens.union(*map(_mots_du_nom, autres))]
    if not any(mots & siens for _, _, mots in noms):
        return True

    def designe(proches: list[tuple[int, int, set[str]]]) -> bool:
        """Le nom le plus proche, et ceux qu'une virgule ou « et » lui attache : « Mme Durand et Paul Roy ».
        Pas « …, et Rexel en simple contact », qui a sa propre suite."""
        dernier = proches[0]
        for nom in proches:
            if not re.fullmatch(r"[\s,]*(?:et|puis|&)?\s*", texte[min(dernier[1], nom[1]):max(dernier[0], nom[0])]):
                return False
            if nom[2] & siens:
                fin = nom[1]
                while (mot := re.match(r"\s+([^\W\d_]{2,})", texte[fin:])) and _replier(mot[1]) in siens:
                    fin += mot.end()  # « karim benali », lu mot à mot.
                return nom[1] <= proches[0][1] or not _SA_PROPRE_SUITE_RE.match(texte, fin)
            dernier = nom
        return False

    apres = sorted(n for n in noms if n[0] >= mention.end())
    # « Mme Durand est une nouvelle cliente, Rexel mon fournisseur » : le verbe rattache la mention à ce qui précède.
    attribut = re.search(r"\b(?:est|sont|c['’]est|devient|deviennent|était|reste)\s+(?:\w+\s+){0,2}$", texte[:mention.start()], re.IGNORECASE)
    if apres and not attribut and _JUSQU_AU_NOM_RE.fullmatch(texte[mention.end():apres[0][0]]):
        return designe(apres)
    if mention.re is _TYPE_FICHE_RE and re.search(r"\b(?:la|ma|ta|cette)\s+$", texte[:mention.start()], re.IGNORECASE):
        return False  # « comme ma fiche client » : une autre fiche, déjà là.
    debut = max(texte.rfind(fin, 0, mention.start()) for fin in ".!?\n")
    avant = sorted((n for n in noms if debut < n[0] and n[1] <= mention.start()), reverse=True)
    return not avant or designe(avant)


def noter_l_etape(arguments: dict[str, Any], message: str, autres: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    """L'étape dite par la personne, jamais celle qu'un modèle ajouterait de lui-même. « Garde-les avec ma clientèle », « ils m'ont acheté
    du vin au salon », « dan mes client » : le champ `deja_client` porte ce qu'il a compris, et la carte montre l'étape (passe 9).

    `autres` : les autres fiches demandées dans le même tour."""
    from app.services.oreille import bien_ecrit, entendu

    ranges = {k: v for k, v in arguments.items() if k not in ("stage", "etape", "deja_client")}
    compris = str(arguments.get("deja_client")).strip().lower() == "true"
    # « Sé dé nouvo clien de la foire, met lé dan mon carné » : la même phrase, entendue (passe 11). La carte montre l'étape.
    # Le type de fiche suffit, même sans verbe. Un nom de pièce jointe ne donne pas le statut.
    texte = re.sub(r"\[Fichiers joints\s*:[^\]]*\]", "", message or "", flags=re.IGNORECASE)
    autres = list(autres)

    def dit() -> bool:
        # La phrase telle qu'elle est écrite, sinon telle qu'elle s'entend.
        for lue in (texte, bien_ecrit(texte, _MOTS_DE_CLIENT)):
            if mentions := [m for motif in (_TYPE_FICHE_RE, _EN_CLIENT_RE) for m in motif.finditer(lue)]:
                return any(_parle_de_lui(m, ranges, autres) for m in mentions)
        return False

    if (compris or dit()) and not entendu(_PAS_ENCORE_RE, texte, _MOTS_DE_CLIENT):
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
