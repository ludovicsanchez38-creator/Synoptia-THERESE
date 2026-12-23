"""0.93 (Plateau, passe 6) : une étiquette demandée pour le « Rwanda Nyamasheke » sortait « NYAMSHEKE ».

Le modèle recopie presque toujours un nom juste ; quand il en perd une lettre, personne ne relit une
étiquette, une affiche ou un en-tête. Le moteur compare les noms propres de la demande à ceux du document
et rend la main au modèle une fois, avant que la carte ne se pose."""

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from app.services.demande_comprise import CLE_COMPRISE
from app.services.retouche.annonce import MARQUE_A_REVOIR

#: Traduire change les noms de lieux : « Éthiopie » devient « Ethiopia » sans que ce soit une faute.
_TRADUIRE_RE = re.compile(r"\btradui\w*|\btranslat\w*|\b(?:en|version|langue)\s+(?:anglais|allemand|italien|espagnol|portugais|n[ée]erlandais)\w*", re.IGNORECASE)
_MOT_RE = re.compile(r"[^\W\d_]{6,}")
#: Un pluriel ou un accord n'est pas une lettre perdue.
_ACCORDS = ("s", "e", "es", "x", "nt", "r", "ne", "nes", "le", "les")


def _plat(mot: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", mot.casefold()) if unicodedata.category(c) != "Mn")


def _accorde(a: str, b: str) -> bool:
    court, long = sorted((a, b), key=len)
    return long.startswith(court) and long[len(court):] in ("", *_ACCORDS)


def nom_ecorche(demande: str, contenu: str) -> tuple[str, str] | None:
    """(écrit par la personne, écrit dans le document) pour le premier nom propre qui a perdu ou changé une lettre."""
    demande = re.sub(r"\s*\[Fichiers joints: [^\]]*\]\s*$", "", demande)
    if _TRADUIRE_RE.search(demande):
        return None
    ecrits = {_plat(m): m for m in _MOT_RE.findall(contenu)}
    connus = {_plat(m) for m in _MOT_RE.findall(demande)}
    for trouve in _MOT_RE.finditer(demande):
        nom, debut = trouve[0], demande[:trouve.start()].rstrip()
        # « Prépare… » : la majuscule d'un début de phrase ne fait pas un nom.
        if not nom[0].isupper() or not debut or debut[-1] in ".!?\n:" or _plat(nom) in ecrits:
            continue
        voisins = [e for e in ecrits if e[0] == _plat(nom)[0] and e not in connus and abs(len(e) - len(nom)) <= 2 and not _accorde(e, _plat(nom))]
        proche = max(voisins, key=lambda e: SequenceMatcher(None, _plat(nom), e).ratio(), default=None)
        if proche and SequenceMatcher(None, _plat(nom), proche).ratio() >= 0.88:
            return nom, ecrits[proche]
    return None


_ADRESSES_RE = re.compile(r"\S+@\S+|https?://\S+|www\.\S+")


def _le_sien_ecorche(contenu: str) -> tuple[str, str] | None:
    """« DOMAINE SAUVIRE », en grand sur l'affiche du Domaine Sauvaire : le nom de la personne et celui de son entreprise, pris au profil (passe 9)."""
    from app.services.user_profile import get_cached_profile

    profil = get_cached_profile()
    noms = " ; ".join(str(n) for n in (getattr(profil, "company", None), getattr(profil, "name", None)) if n)
    # Son adresse e-mail porte souvent le nom, bien écrit : elle ne prouve rien du titre.
    return nom_ecorche(f"Pour {noms}", _ADRESSES_RE.sub(" ", contenu)) if noms else None


def affiche_en_pdf(arguments: dict[str, Any], demande: str) -> str | None:
    """« Quelque chose à accrocher au portail » : le modèle choisissait un PDF, que THÉRÈSE ne sait ni agrandir ni colorer (passe 9)."""
    fmt = str(arguments.get("format") or "").strip().lower()
    if fmt != "pdf" or not (arguments.get(CLE_COMPRISE) or {}).get("affiche") or re.search(r"\bpdf\b", demande, re.IGNORECASE):
        return None
    return (f"{MARQUE_A_REVOIR} : une affiche se fait en Word, que THÉRÈSE sait écrire en très grand et en couleur, pas en PDF. Aucune carte n'est posée. "
            "Rappelle generate_document avec format=docx, le même contenu et affiche=true, et dis que c'est un Word à imprimer.")


def document_a_revoir(demande: str, titre: str, contenu: str) -> str | None:
    """Pour le modèle, à la place de la carte."""
    # Le titre est souvent juste quand le texte ne l'est pas : chacun se lit seul.
    if trouve := nom_ecorche(demande, contenu) or nom_ecorche(demande, titre):
        return (f"{MARQUE_A_REVOIR} : l'utilisateur a écrit « {trouve[0]} », ton document porte « {trouve[1]} ». Aucune carte n'est posée. "
                "Rappelle generate_document avec tout le contenu et le nom tel qu'il l'a écrit ; si c'est lui qui a fait une faute de frappe, garde le tien et dis-le.")
    if trouve := _le_sien_ecorche(contenu) or _le_sien_ecorche(titre):
        return (f"{MARQUE_A_REVOIR} : l'utilisateur ou son entreprise s'appelle « {trouve[0]} », ton document porte « {trouve[1]} ». Aucune carte n'est posée. "
                "Rappelle generate_document avec tout le contenu et ce nom bien écrit ; si « " + trouve[1] + " » est quelqu'un d'autre, rappelle-le tel quel.")
    return None
