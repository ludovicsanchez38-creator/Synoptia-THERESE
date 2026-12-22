"""Vérification et écriture des dossiers locaux, après le choix de l’utilisateur."""

import os
import re
import shlex
import stat
import subprocess
import sys
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path
from typing import Any, Iterator

from app.models.entities import Preference
from app.services.path_security import (
    INDEXABLE_EXTENSIONS,
    dossier_de_cles,
    refuse_comme_dossier_de_travail,
    validate_file_path,
    validate_indexable_file,
)
from app.services.tool_confirmations import (
    AUTORISER_DOSSIER,
    CREER_DOSSIER,
    OUVRIR_DOSSIER,
    register_pending,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from starlette.concurrency import run_in_threadpool

LIEUX = {"bureau": ("Bureau", "Desktop"), "documents": ("Documents", "Documents")}
_NOM_RESERVE = re.compile(r"^(?:AUX|CON|NUL|PRN|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?$", re.IGNORECASE)


def nom_de_dossier(texte: str) -> str:
    nom = texte.strip().strip('«»"').strip()
    if (
        not nom or len(nom) > 120 or nom.startswith(".") or nom.endswith(".")
        or re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', nom) or _NOM_RESERVE.fullmatch(nom)
    ):
        raise ValueError("Indique un nom simple pour le dossier, sans chemin ni caractère réservé.")
    return nom


def _dossier_connu_windows(lieu: str) -> Path:
    if sys.platform != "win32":
        raise OSError("La recherche des dossiers Windows est indisponible.")
    import ctypes
    from uuid import UUID

    identifiant = UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641" if lieu == "bureau"
                       else "FDD39AD0-238F-46AF-ADB4-6C85480369C7")
    buffer = (ctypes.c_byte * 16).from_buffer_copy(identifiant.bytes_le)
    chemin = ctypes.c_wchar_p()
    try:
        if ctypes.windll.shell32.SHGetKnownFolderPath(buffer, 0, None, ctypes.byref(chemin)) or not chemin.value:
            raise OSError("Dossier Windows indisponible")
        return Path(chemin.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(chemin)


def dossier_du_systeme(lieu: str) -> Path:
    domicile = Path.home()
    if os.name == "nt":
        return _dossier_connu_windows(lieu)
    if sys.platform == "linux":
        config = Path(os.getenv("XDG_CONFIG_HOME") or domicile / ".config")
        variable = "XDG_DESKTOP_DIR" if lieu == "bureau" else "XDG_DOCUMENTS_DIR"
        try:
            for ligne in (config / "user-dirs.dirs").read_text(encoding="utf-8").splitlines():
                cle, _, valeur = ligne.partition("=")
                if cle.strip() == variable:
                    morceaux = shlex.split(valeur, comments=True)
                    if len(morceaux) == 1:
                        return Path(morceaux[0].replace("$HOME", str(domicile), 1))
        except (OSError, ValueError):
            pass
    return domicile / LIEUX[lieu][1]


def verifier_dossier(chemin: Path) -> Path:
    """Contrôle le chemin réel et les droits observables, sans écrire de sonde."""
    if not chemin.is_absolute():
        raise PermissionError("Un chemin absolu est nécessaire.")
    racine: Path = validate_file_path(chemin)
    domicile = Path.home().resolve()
    if racine in (Path(racine.anchor), domicile) or racine.is_relative_to(domicile / ".therese"):
        raise PermissionError("Ce dossier ne peut pas être ouvert à Thérèse.")
    if not os.access(racine, os.R_OK | os.W_OK | os.X_OK):
        raise PermissionError("Le système ne permet pas l’accès à ce dossier.")
    with os.scandir(racine):
        pass
    return racine


def identite_du_dossier(racine: Path) -> tuple[int, int]:
    info = racine.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise PermissionError("Le dossier a changé.")
    return info.st_dev, info.st_ino


@contextmanager
def _dossier_posix(racine: Path) -> Iterator[int]:
    """Ouvre chaque composant réel sans suivre un lien remplacé entre deux tours."""
    options = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(racine.anchor, options)
    try:
        for composant in racine.parts[1:]:
            enfant = os.open(composant, options, dir_fd=fd)
            os.close(fd)
            fd = enfant
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _dossier_windows(racine: Path) -> Iterator[None]:
    """Maintient le chemin stable pendant la création, sans suivre un point de jonction."""
    if sys.platform != "win32":
        raise OSError("Le verrou de dossier Windows est indisponible.")
    import ctypes
    from ctypes import wintypes

    noyau = ctypes.WinDLL("kernel32", use_last_error=True)
    ouvrir = noyau.CreateFileW
    ouvrir.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    ouvrir.restype = wintypes.HANDLE
    fermer = noyau.CloseHandle
    fermer.argtypes = [wintypes.HANDLE]
    invalide = ctypes.c_void_p(-1).value

    with ExitStack() as fermetures:
        for dossier in (*reversed(racine.parents), racine):
            # Partage en lecture/écriture seulement. Le renommage et la
            # suppression demandent FILE_SHARE_DELETE, que l'on ne donne pas.
            lecture_attributs = 0x80
            partage_lecture_ecriture = 0x03
            ouvrir_existant = 3
            dossier_sans_suivre_les_liens = 0x02200000
            descripteur = ouvrir(
                str(dossier), lecture_attributs, partage_lecture_ecriture,
                None, ouvrir_existant, dossier_sans_suivre_les_liens, None,
            )
            if descripteur == invalide:
                raise ctypes.WinError(ctypes.get_last_error())
            fermetures.callback(fermer, descripteur)
            info = dossier.lstat()
            if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise PermissionError("Le chemin a été redirigé.")
        yield


def creer_dossier(racine: Path, nom: str, identite: tuple[int, int]) -> Path:
    """Crée un seul enfant direct et constate sa présence avant de l’annoncer."""
    cible = racine / nom_de_dossier(nom)
    if os.name == "nt":
        with _dossier_windows(racine):
            if identite_du_dossier(racine) != identite:
                raise PermissionError("Le dossier a changé.")
            cible.mkdir()
            info = cible.lstat()
    else:
        with _dossier_posix(racine) as fd:
            avant = os.fstat(fd)
            if (avant.st_dev, avant.st_ino) != identite or not os.path.samestat(avant, racine.lstat()):
                raise PermissionError("Le dossier a changé.")
            os.mkdir(cible.name, dir_fd=fd)
            info = os.stat(cible.name, dir_fd=fd, follow_symlinks=False)
            if not os.path.samestat(avant, racine.lstat()):
                raise OSError("Le dossier a été déplacé.")
    if not stat.S_ISDIR(info.st_mode) or not os.path.samestat(info, cible.lstat()):
        raise OSError("La création n’a pas pu être vérifiée.")
    return cible


DEMANDE_NOM = "Quel nom veux-tu donner au dossier ?"
# 0.90.2 (persona Hélène, paquet du 08/12) : « Crée un dossier ici » sans
# dossier ouvert partait au modèle, qui répondait « Je n'ai pas d'outil pour
# créer un dossier ». Le logiciel demande où, comme il demande le nom ; la
# réponse « Bureau » ou « Documents » reprend le parcours (lieu_en_reponse).
DEMANDE_LIEU = (
    "Où veux-tu créer ce dossier ? Ouvre le dossier voulu dans le volet Fichiers "
    "puis redemande, ou réponds « Bureau » ou « Documents »."
)

# 0.91 (lot banc, 07/12) : « Crée-moi », « Fais », « le » ou « nouveau »
# dossier, « me créer », « stp » et « dans Documents » partaient au modèle ;
# « appelé » ou « nommé » entrait dans le nom. Motif jumeau côté écran :
# DEMANDE_DOSSIER dans src/frontend/src/lib/premiersGestes.ts.
# 0.91 (lot dossier2, 07/12, persona Hélène) : « tu me fais un dossier pour le
# chantier Martin sur le bureau ? » partait au modèle, et « Fais-moi un dossier
# pour le chantier Martin » créait « pour le chantier Martin ». Le motif suit
# les mots d'une gérante (question, vouvoiement, « il me faudrait ») ; le lieu
# reste obligatoire, et « fais » ou « il me faut » ne valent qu'avec « un
# dossier » (« fais le dossier Martin » est une tâche, pas un dossier à créer).
# Un faux déclenchement coûte plus qu'un raté : sans lieu, le modèle répond.
# 0.91 (lot écran3, Hélène) : « … sur le bureau, » (virgule, point-virgule,
# deux-points, points de suspension en fin de phrase) partait au modèle, qui
# répondait « je n'ai pas accès au système de fichiers ».
_DEMANDE_DOSSIER = re.compile(
    r"^(?:est[- ]ce\s+que\s+)?(?:"
    r"(?:(?:tu\s+(?:peux|pourrais)|peux[- ]tu|pourrais[- ]tu|vous\s+(?:pouvez|pourriez)"
    r"|pouvez[- ]vous|pourriez[- ]vous|merci\s+de)\s+(?:me\s+|m['’]\s*)?)?"
    r"(?:cr[ée]{2}[rz]?(?:[- ]moi)?\s+(?:(?:un|le)\s+)?|(?:fais|faire|faites)(?:[- ]moi)?\s+un\s+"
    r"|(?:ouvre|ouvrir|ouvrez)(?:[- ]moi)?\s+un\s+|pr[ée]pare[rz]?(?:[- ]moi)?\s+un\s+)"
    r"|(?:tu|vous)\s+me\s+(?:fais|faites|cr[ée]{2}[sz]?)\s+un\s+"
    r"|(?:il\s+me\s+(?:faut|faudrait)|j['’]\s*(?:ai|aurais)\s+besoin\s+d['’]\s*"
    r"|je\s+(?:voudrais|veux|souhaite|souhaiterais))\s*un\s+"
    r")(?:nouveau\s+)?dossier(?:[\s,:;]+(?P<nom>.+?))?[\s,;:]+"
    r"(?P<lieu>sur\s+(?:mon|le)\s+bureau|dans\s+(?:(?:mes|les)\s+)?documents"
    r"|ici|dans\s+ce\s+(?:r[ée]pertoire|dossier))"
    r"(?:[\s,]+(?:stp|svp|s['’]il\s+(?:te|vous)\s+pla[iî]t|merci(?:\s+(?:beaucoup|bien))?))?[\s.,;:?!…]*$",
    re.IGNORECASE,
)
# Ce qui précède le nom dans la phrase n'en fait pas partie : « pour le
# chantier Martin » donne « Chantier Martin », « au nom de Martin » « Martin ».
_AVANT_LE_NOM = re.compile(
    r"^(?:(?:(?:au\s+nom\s+|pour\s+|de\s+)l['’]|(?:au\s+nom\s+)?d['’])\s*"
    r"|(?:appel[ée]e?|nomm[ée]e?|intitul[ée]e?|qui\s+s['’]appelle"
    r"|au\s+nom\s+(?:de(?:\s+la)?|du|des)|pour(?:\s+(?:le|la|les))?|de(?:\s+la)?|du|des)\s+"
    r"|nom\s*:?\s+)",
    re.IGNORECASE,
)
# Un « dossier » en Word, en PDF ou « sur » un sujet est un document à
# rédiger : le doute va au modèle, jamais à une carte de création.
_DOSSIER_DOCUMENT = re.compile(
    r"(?:^|\s)sur\s|\b(?:presse|candidature|word|excel|pdf|powerpoint|docx|xlsx|pptx|document|r[ée]sum[ée]|synth[èe]se|pr[ée]sentation|existant)\b",
    re.IGNORECASE,
)


# 0.91 (lot cartes, persona Hélène) : « chantier Blanc, sur le bureau » créait
# « chantier Blanc, ». Le nom perd la ponctuation de fin de phrase, les
# guillemets qui l'entourent et un mot de liaison ou de politesse final ;
# un « et » au milieu (« Martin et Fils ») reste.
_FIN_DU_NOM = re.compile(
    r"(?:[\s,;:.!?…]+|\s+(?:et|ou|puis|donc|alors|aussi|là|stp|svp|s['’]il\s+(?:te|vous)\s+pla[iî]t"
    r"|merci(?:\s+(?:beaucoup|bien))?))+$",
    re.IGNORECASE,
)
_GUILLEMETS = {"«": "»", '"': '"', "“": "”", "'": "'", "‘": "’", "„": "“"}


def nettoyer_nom(nom: str, *, guillemets: bool = True) -> str:
    """Le nom tel qu'une personne le lirait sur son disque. Les guillemets
    « » et " sont de toute façon retirés par nom_de_dossier."""
    precedent = None
    while nom != precedent:
        precedent = nom
        nom = _FIN_DU_NOM.sub("", nom.strip(" \t,;:")).strip()
        if guillemets and len(nom) >= 2 and _GUILLEMETS.get(nom[0]) == nom[-1]:
            nom = nom[1:-1].strip()
    return nom


def nom_propose(texte: str | None) -> str | None:
    """Le nom que la personne attend, tiré de sa phrase (affiché sur la carte)."""
    if not texte:
        return None
    nom = nettoyer_nom(_AVANT_LE_NOM.sub("", nettoyer_nom(texte), count=1))
    premier = nom.split()[0] if nom else ""
    # « chantier Rossi » devient « Chantier Rossi » ; « iPhone » reste tel quel.
    if premier[:1].isalpha() and premier[:1].islower() and premier == premier.lower():
        nom = nom[0].upper() + nom[1:]
    return nom or None
# 0.91 (point 17 quinquies) : « Appelle-le Clients 2027 » ou « Clients 2027 »
# en réponse à la question du nom. Sans formule d'appel, une réponse courte
# (six mots au plus, sans « ? ») ; « annule », « non », « stop » ne sont pas
# des noms. Jumeau côté écran : nomEnReponse dans premiersGestes.ts.
_NOM_EN_REPONSE = re.compile(
    r"^(?P<annonce>(?:ok[, ]+)?(?:dossier|appelle[- ]l[ea]|nomme[- ]l[ea]|ce sera|son nom (?:sera|est))\s+"
    r"|ok[, ]+)?(?P<nom>.+?)[ .!]*$",
    re.IGNORECASE,
)
_PAS_UN_NOM = re.compile(
    r"^(?:annule[rz]?|non(?:\s+merci)?|stop|laisse[rz]?\s+tomber|rien|pas maintenant)[ .!]*$",
    re.IGNORECASE,
)


# Jumeau côté écran : LIEU_EN_REPONSE dans premiersGestes.ts.
_LIEU_EN_REPONSE = re.compile(
    r"^(?:(?:ok|oui)[\s,]+)?(?:(?:sur|dans)\s+(?:(?:mon|le|mes|les)\s+)?)?(?P<lieu>bureau|documents)[\s.!]*$",
    re.IGNORECASE,
)


def lieu_en_reponse(message: str) -> str | None:
    """« Bureau », « sur le bureau » ou « dans Documents » en réponse à DEMANDE_LIEU."""
    reponse = _LIEU_EN_REPONSE.fullmatch(message.strip())
    return reponse["lieu"].lower() if reponse else None


# 0.90.2 (rejeu b, geste 4) : « Crée un dossier ici, nom « Photos » » ou
# « Crée ici un dossier Photos » partaient au modèle. « ici » placé avant le nom,
# ou juste après le verbe, est ramené en fin de phrase avant la reconnaissance
# habituelle. Le nom qui suit doit en être un : annoncé (« nom », « appelé »,
# « qui s'appelle »...) ou court et sans mot de liaison en tête ; « ici et
# mets-y le devis » ou « ici pour que je range » restent au modèle.
_ICI = r"ici|dans\s+ce\s+(?:r[ée]pertoire|dossier)"
_ICI_APRES_LE_VERBE = re.compile(
    rf"^(?P<verbe>.+?)\s+(?P<ici>{_ICI})\s+(?P<suite>un\s+(?:nouveau\s+)?dossier\b.*)$", re.IGNORECASE,
)
_ICI_AVANT_LE_NOM = re.compile(
    rf"^(?P<debut>.+?\bdossier)[\s,]+(?P<ici>{_ICI})(?:[\s,;:]+(?P<nom>.+?))?(?P<fin>[\s.,;:?!…]*)$",
    re.IGNORECASE,
)
_NOM_ANNONCE = re.compile(
    r"^(?:nom\b|appel[ée]e?\b|nomm[ée]e?\b|intitul[ée]e?\b|qui\s+s['’]appelle\b|[«\"“])", re.IGNORECASE,
)
_PAS_UN_NOM_APRES_ICI = re.compile(
    r"^(?:et|ou|puis|pour|avec|afin|mets|range|o[uù]|dans|sur|qui|que|car|mais|stp|svp|merci)\b", re.IGNORECASE,
)


def _ici_en_fin(texte: str) -> str:
    """« Crée ici un dossier Photos » devient « Crée un dossier Photos ici »."""
    if avance := _ICI_APRES_LE_VERBE.fullmatch(texte):
        texte = f"{avance['verbe']} {avance['suite']} {avance['ici']}"
    place = _ICI_AVANT_LE_NOM.fullmatch(texte)
    if place is None or not place["nom"]:
        return texte
    nom = place["nom"]
    if not _NOM_ANNONCE.match(nom) and (len(nom.split()) > 4 or _PAS_UN_NOM_APRES_ICI.match(nom)):
        return texte
    return f"{place['debut']} {nom} {place['ici']}{place['fin']}"


# 0.93 (Plateau, passe 4) : « un dossier Chantiers avec deux sous-dossiers Volx et
# Tilleuls » créait un dossier nommé « Chantiers avec deux sous-dossiers Volx et Tilleuls ».
# Jumeau côté écran : SOUS_DOSSIERS dans premiersGestes.ts.
_LIEU_EN_FIN = (r"sur\s+(?:mon|le)\s+bureau|dans\s+(?:(?:mes|les)\s+)?documents|ici|dans\s+ce\s+(?:r[ée]pertoire|dossier)")
_SOUS_DOSSIERS = re.compile(
    r"[\s,;.]*(?:[,;.]\s*|\s)(?:(?:et\s+)?(?:avec|contenant|qui\s+contient|dedans|mets[- ]y|à\s+l['’]int[ée]rieur)[\s,:]+){0,2}"
    r"(?:(?:un|une|deux|trois|quatre|cinq|six|sept|huit|des|les|\d{1,2})\s+)?sous[- ]?dossiers?\b[\s,:]*(?P<noms>.+?)"
    rf"(?P<fin>[\s,]+(?:{_LIEU_EN_FIN}))?[\s.,;:?!…]*$", re.IGNORECASE)
_ENTRE_DEUX_NOMS = re.compile(r"\s*(?:[,;]|\bet\b|\bpuis\b)\s*(?:(?:une?\s+)?(?:autre\s+)?sous[- ]?dossiers?\s+)?", re.IGNORECASE)
_PAR_QUOI = re.compile(r"^(?:par|pour\s+chaque|dans\s+chaque|vides?|dedans)\b", re.IGNORECASE)
_NOMBRE_DE_SOUS_DOSSIERS = 12


def separer_les_sous_dossiers(message: str) -> tuple[str, list[str]]:
    """La demande sans ses sous-dossiers, et leurs noms. « Un par client » ne donne aucun
    nom : le dossier se crée, et la réponse demande lesquels."""
    # Une demande tient en une phrase : un long texte collé ne passe pas dans le motif.
    trouves = _SOUS_DOSSIERS.search(message) if len(message) <= 600 and "dossier" in message.casefold() else None
    if trouves is None:
        return message, []
    entre_guillemets = re.findall(r"[«“\"]\s*([^»”\"]+?)\s*[»”\"]", trouves["noms"])
    noms = entre_guillemets or _ENTRE_DEUX_NOMS.split(trouves["noms"])
    propres: list[str] = []
    for nom in noms:
        lu = nom_propose(nom)
        if not lu or _PAR_QUOI.match(nom.strip()):
            continue
        try:
            lu = nom_de_dossier(lu)
        except ValueError:
            continue
        if lu.casefold() not in {x.casefold() for x in propres}:
            propres.append(lu)
    return message[:trouves.start()] + (trouves["fin"] or ""), propres[:_NOMBRE_DE_SOUS_DOSSIERS]


def avec_ses_sous_dossiers(sous_dossiers: list[str]) -> str:
    dits = [f"« {x} »" for x in sous_dossiers]
    if not dits:
        return ""
    return f" avec le sous-dossier {dits[0]}" if len(dits) == 1 else f" avec les sous-dossiers {', '.join(dits[:-1])} et {dits[-1]}"


LESQUELS = " Pour les sous-dossiers, donne-moi leurs noms : « Crée un dossier {nom} avec les sous-dossiers A et B {lieu} »."


def demande_de_dossier(
    message: str, lieu_en_attente: str | None,
) -> tuple[str, str | None] | None:
    texte = _ici_en_fin(message.strip())
    if (demande := _DEMANDE_DOSSIER.fullmatch(texte)) and not _DOSSIER_DOCUMENT.search(demande["nom"] or ""):
        mot = demande["lieu"].lower()
        lieu = "bureau" if mot.endswith("bureau") else "documents" if mot.endswith("documents") else "ici"
        return lieu, nom_propose(demande["nom"])
    if lieu_en_attente in ("bureau", "documents", "ici") and "?" not in texte and not _PAS_UN_NOM.fullmatch(texte):
        reponse = _NOM_EN_REPONSE.fullmatch(texte)
        nom = nettoyer_nom(reponse["nom"], guillemets=False) if reponse else ""
        if reponse is not None and nom and len(nom) <= 120 and (reponse["annonce"] or len(nom.split()) <= 6):
            return lieu_en_attente, nom
    return None


async def _dossier_de_travail(session: AsyncSession) -> Preference | None:
    resultat = await session.execute(select(Preference).where(Preference.key == "working_directory"))
    return resultat.scalar_one_or_none()


_DESTINATION_EXPLICITE = re.compile(
    r"^(?:écris|écrivez|écrire|enregistre[rz]?)\s+(?:[^\n]+?\s+)?dans le fichier\s+"
    r"[`«“\"]?\s*(?P<chemin>(?:/|[a-z]:[\\/]|\\\\)[^\n]+?)\s*[`»”\"]?[.!?]?$",
    re.IGNORECASE,
)


async def destination_hors_dossier(session: AsyncSession, message: str) -> bool:
    """Ne pas confier au modèle le choix d'un homonyme pour une cible déjà hors périmètre."""
    demande = _DESTINATION_EXPLICITE.fullmatch(message.strip())
    if not demande:
        return False
    choix = await _dossier_de_travail(session)
    if not choix or not choix.value:
        return False
    # Refus lexical uniquement, sans consulter la cible. Les contrôles réels
    # du connecteur et l'accord restent nécessaires pour toute écriture.
    cible = Path(demande["chemin"])
    return ".." in cible.parts or not cible.is_relative_to(Path(choix.value))


_INVENTAIRE_DU_VOLET = re.compile(
    r"(?:(?:(?:dis[- ]moi|indique[- ]moi)\s+)?quels fichiers (?:tu peux lire|sont lisibles) dans"
    r"|(?:présente|montre|liste)(?:[- ]moi)? le contenu de)"
    r" ce dossier(?P<court> en (?:cinq|5) lignes)?[.?!]?"
    r"(?:\s+ne modifie (?:rien|aucun fichier)[.?!]?)?"
    r"(?:\s+indique ce que tu peux lire et ce qui te manque[.?!]?)?",
    re.IGNORECASE,
)


async def inventaire_du_volet(session: AsyncSession, message: str, ouvert: str | None) -> str | None:
    """Liste les noms visibles directement dans le dossier déjà autorisé."""
    demande = _INVENTAIRE_DU_VOLET.fullmatch(message.strip())
    if not ouvert or not demande:
        return None
    choix = await _dossier_de_travail(session)
    if choix is None:
        return "Choisis ce dossier comme dossier de travail dans les réglages pour que je puisse vérifier ses fichiers."
    return await run_in_threadpool(
        _lister_fichiers_du_volet, Path(choix.value), Path(ouvert), court=bool(demande["court"]),
    )


def _lister_fichiers_du_volet(racine: Path, ouvert: Path, *, court: bool = False) -> str:
    try:
        if racine != verifier_dossier(racine) or not ouvert.is_absolute() or not ouvert.is_relative_to(racine):
            return "Le dossier ouvert est hors de ton dossier de travail."
        if ouvert.resolve(strict=True) != ouvert or any(
            morceau.startswith(".") for morceau in ouvert.relative_to(racine).parts
        ):
            return "Le dossier ouvert est hors de ton dossier de travail ou n’est pas accessible."
        noms: list[str] = []
        verrou = _dossier_windows(ouvert) if os.name == "nt" else _dossier_posix(ouvert)
        with verrou as fd, os.scandir(ouvert if fd is None else fd) as entrees:
            plafond = 200
            compte = 0
            for compte, entree in enumerate(islice(entrees, plafond + 1), 1):
                if compte > plafond:
                    break
                nom = entree.name
                if nom.startswith(".") or not nom.isprintable() or not entree.is_file(follow_symlinks=False):
                    continue
                if Path(nom).suffix.lower() not in INDEXABLE_EXTENSIONS:
                    continue
                try:
                    validate_indexable_file(ouvert / nom, racine)
                except (OSError, ValueError):
                    continue
                noms.append(nom)
    except (OSError, RuntimeError, ValueError):
        return "Le dossier ouvert n’est pas accessible. Vérifie le dossier de travail dans les réglages."

    limite = "\nL’inventaire s’arrête aux 200 premières entrées du dossier." if compte > plafond else ""
    if not noms:
        return "Je n’ai vu aucun fichier d’un format lisible dans les entrées parcourues." + limite
    noms.sort(key=str.casefold)
    presentation = "Voici les fichiers d’un format lisible dans ce dossier."
    if court:
        if len(noms) > 2:
            presentation = f"J’ai repéré {len(noms)} fichiers d’un format lisible. Voici les deux premiers."
            noms = noms[:2]
        presentation += limite.replace("\n", " ")
        limite = ""
    liste = "\n".join(f"- {nom}" for nom in noms)
    return (
        f"{presentation} Leur contenu n’a pas été ouvert.\n"
        "Pour une synthèse, tu peux joindre les fichiers à ton message.\n\n"
        f"{liste}{limite}"
    )


def _avec_sous(arguments: dict[str, Any], sous_dossiers: list[str]) -> dict[str, Any]:
    return {**arguments, "sous_dossiers": sous_dossiers} if sous_dossiers else arguments


def _carte_ecriture(racine: Path, nom: str, fil: str, *, lieu: str, sous_dossiers: list[str] | None = None) -> dict[str, Any]:
    chemin = str(racine / nom)
    sous = list(sous_dossiers or [])
    confirmation_id = register_pending(CREER_DOSSIER, _avec_sous({
        "racine": str(racine), "nom": nom, "identite": identite_du_dossier(racine), "lieu": lieu,
    }, sous), fil)
    return {
        "confirmation_id": confirmation_id, "tool_name": CREER_DOSSIER,
        # 0.91 (lot dossier2) : la carte nomme le dossier, pas seulement le chemin.
        "arguments": _avec_sous({"chemin": chemin, "nom": nom}, sous),
    }


def _racine_verifiee(lieu: str, choix: str | None) -> Path | None:
    if choix is None:
        return None
    try:
        racine = verifier_dossier(Path(choix))
        return racine if racine == dossier_du_systeme(lieu).resolve(strict=True) else None
    except (OSError, RuntimeError, ValueError):
        return None


async def preparer(
    session: AsyncSession, lieu: str, texte_du_nom: str | None, fil: str, sous_dossiers: list[str] | None = None,
) -> tuple[str, dict[str, Any] | None]:
    libelle = LIEUX[lieu][0]
    pref = await _dossier_de_travail(session)
    racine = await run_in_threadpool(_racine_verifiee, lieu, pref.value if pref else None)
    if not texte_du_nom:
        acces = f"J’ai vérifié l’accès à {libelle}." if racine else f"{libelle} doit être autorisé pour cette création."
        return f"{acces} {DEMANDE_NOM}", None
    try:
        nom = nom_de_dossier(texte_du_nom)
        if racine:
            return (f"Confirme la création du dossier « {nom} »{avec_ses_sous_dossiers(sous_dossiers or [])}.",
                    _carte_ecriture(racine, nom, fil, lieu=lieu, sous_dossiers=sous_dossiers))
    except ValueError as exc:
        return f"{exc} {DEMANDE_NOM}", None
    except OSError:
        return "Le dossier a changé. Redemande sa création pour vérifier l’accès.", None
    carte = {
        "confirmation_id": register_pending(AUTORISER_DOSSIER, _avec_sous({"lieu": lieu, "nom": nom}, sous_dossiers or []), fil),
        "tool_name": AUTORISER_DOSSIER,
        "arguments": _avec_sous({"libelle": libelle, "nom": nom}, sous_dossiers or []),
    }
    return f"{libelle} doit être autorisé. Choisis ce dossier dans la fenêtre qui s’ouvrira.", carte


REFUS_DOSSIER_DE_TRAVAIL = (
    "Ce dossier ne peut pas être ouvert à THÉRÈSE : ni la racine du disque, ni un dossier système, "
    "ni ton dossier personnel entier. Ouvre dans le volet Fichiers un de ses sous-dossiers "
    "(le Bureau, Documents ou un dossier de projet), puis redemande."
)
# 0.91 (lot cartes, persona Hélène) : le refus de ~/.ssh disait seulement
# « ni la racine du disque, ni un dossier système… ». Il dit pourquoi.
REFUS_DOSSIER_DE_CLES = (
    "Ce dossier contient tes clés d’accès (connexions sécurisées, comptes en ligne) : "
    "THÉRÈSE n’y travaille pas. Choisis plutôt un dossier de projet, par exemple "
    "dans Documents ou sur le Bureau."
)


def refus_du_dossier(chemin: Path) -> str:
    """La phrase de refus d'un dossier de travail, avec sa raison quand elle est connue."""
    try:
        return REFUS_DOSSIER_DE_CLES if dossier_de_cles(chemin.resolve()) else REFUS_DOSSIER_DE_TRAVAIL
    except (OSError, RuntimeError, ValueError):
        return REFUS_DOSSIER_DE_TRAVAIL


NON_A_L_OUVERTURE = "Rien n’a changé : THÉRÈSE n’a pas accès à ce dossier et aucun dossier n’a été créé."
_LIEU_DANS_LA_PHRASE = {"bureau": "sur le bureau", "documents": "dans Documents", "ici": "ici"}


def non_a_la_creation(arguments: dict[str, Any]) -> str:
    """0.91 (lot dossier2) : Annuler se dit dans le fil, avec la façon de
    redemander sous un autre nom (Hélène : la carte disparaissait sans un mot)."""
    nom = arguments.get("nom") or "Chantier Martin"
    lieu = _LIEU_DANS_LA_PHRASE.get(str(arguments.get("lieu")), "sur le bureau")
    return (f"Rien n’a été créé. Pour un autre nom, redemande avec le nom voulu, "
            f"par exemple : « Crée un dossier {nom} {lieu} ».")


def _dossier_ouvrable(chemin: str) -> Path:
    """Le dossier du volet, s'il peut devenir le dossier de travail (B-513)."""
    ouvert = verifier_dossier(Path(chemin))
    if refuse_comme_dossier_de_travail(ouvert):
        raise PermissionError("Ce dossier ne peut pas devenir le dossier de travail.")
    return ouvert


async def preparer_ici(
    session: AsyncSession, texte_du_nom: str | None, fil: str, repertoire_ouvert: str | None,
    sous_dossiers: list[str] | None = None,
) -> tuple[str, dict[str, Any] | None] | None:
    """0.91 (point 17 quinquies) : « ici » ou « dans ce répertoire » désigne le
    dossier du volet Fichiers. Déjà autorisé : carte de création. Hors du
    périmètre : carte « Ouvrir ce dossier à THÉRÈSE ? » (oui de Ludo, carte
    val-2026-12-07-14 q4). Racine, dossier système ou dossier personnel entier :
    une phrase de refus. Sans dossier ouvert : le logiciel demande où
    (DEMANDE_LIEU), la demande ne part pas au modèle (0.90.2)."""
    if not repertoire_ouvert:
        return DEMANDE_LIEU, None
    pref = await _dossier_de_travail(session)

    def examiner() -> tuple[Path | None, Path | None]:
        try:
            ouvert = _dossier_ouvrable(repertoire_ouvert)
        except (OSError, RuntimeError, ValueError):
            return None, None
        try:
            racine = verifier_dossier(Path(pref.value)) if pref else None
        except (OSError, RuntimeError, ValueError):
            racine = None
        autorise = racine if racine is not None and pref is not None and str(racine) == pref.value and racine == ouvert else None
        return ouvert, autorise

    ouvert, autorise = await run_in_threadpool(examiner)
    if ouvert is None:
        return refus_du_dossier(Path(repertoire_ouvert)), None
    nom: str | None = None
    try:
        if texte_du_nom:
            nom = nom_de_dossier(texte_du_nom)
    except ValueError as exc:
        return f"{exc} {DEMANDE_NOM}", None
    try:
        if autorise is not None:
            if nom is None:
                return f"J’ai vérifié l’accès au dossier ouvert, {autorise}. {DEMANDE_NOM}", None
            return (f"Confirme la création du dossier « {nom} »{avec_ses_sous_dossiers(sous_dossiers or [])}.",
                    _carte_ecriture(autorise, nom, fil, lieu="ici", sous_dossiers=sous_dossiers))
        identite = identite_du_dossier(ouvert)
    except OSError:
        return "Le dossier a changé. Redemande sa création pour vérifier l’accès.", None
    arguments: dict[str, Any] = {"chemin": str(ouvert)}
    if nom:
        arguments = _avec_sous({**arguments, "nom": nom}, sous_dossiers or [])
    carte = {
        "confirmation_id": register_pending(OUVRIR_DOSSIER, {**arguments, "identite": identite}, fil),
        "tool_name": OUVRIR_DOSSIER,
        "arguments": arguments,
    }
    suite = f" puis j’y créerai le dossier « {nom} »." if nom else "."
    return (f"Ouvrir ce dossier à THÉRÈSE ? {ouvert} deviendra son dossier de travail, celui du "
            f"connecteur Fichiers{suite} Tu pourras le changer dans les réglages."), carte


async def executer(
    session: AsyncSession, outil: str, arguments: dict[str, Any], fil: str,
    choix: str | None,
) -> dict[str, Any]:
    """Applique le choix explicite ou réalise l’écriture déjà approuvée."""
    def refus(message: str) -> dict[str, Any]:
        return {"status": "refused", "tool_name": outil, "result": message}

    # Le réglage et l’écriture ne se croisent pas. Une ancienne carte ne
    # rouvre pas un accès remplacé dans les réglages ou dans un autre fil.
    await session.execute(text("BEGIN IMMEDIATE"))
    pref = await _dossier_de_travail(session)
    if outil == OUVRIR_DOSSIER:
        return await _ouvrir_le_dossier_du_volet(session, pref, arguments, refus)
    if outil == AUTORISER_DOSSIER:
        lieu = arguments["lieu"]
        racine = await run_in_threadpool(_racine_verifiee, lieu, choix)
        if racine is None:
            return refus(
                "Ce dossier n’a pas pu être autorisé. Choisis le dossier demandé et vérifie les autorisations du système."
            )
        try:
            carte = _carte_ecriture(racine, arguments["nom"], fil, lieu=lieu, sous_dossiers=arguments.get("sous_dossiers"))
        except OSError:
            return refus("Le dossier a changé. Redemande l’accès.")
        if pref:
            pref.value = str(racine)
            pref.updated_at = datetime.now(UTC)
        else:
            session.add(Preference(key="working_directory", value=str(racine), category="files"))
        return {
            "status": "executed", "tool_name": outil, "confirmation": carte,
            "result": f"Accès vérifié pour la création de dossiers dans {racine}.",
        }

    if pref is None or pref.value != arguments["racine"]:
        return refus("L’accès à ce dossier a changé. Redemande sa création.")
    racine = Path(pref.value)
    try:
        if await run_in_threadpool(verifier_dossier, racine) != racine:
            return refus("Le chemin a changé. Redemande sa création.")
        cible = await run_in_threadpool(creer_dossier, racine, arguments["nom"], arguments["identite"])
    except FileExistsError:
        return {
            **refus(f"Un fichier ou un dossier porte déjà ce nom. {DEMANDE_NOM}"),
            "_dossier_a_nommer": arguments["lieu"],
        }
    except PermissionError:
        return refus("La création a été refusée. Vérifie que le dossier est toujours accessible en écriture.")
    except (OSError, RuntimeError, ValueError):
        return refus("La présence du dossier n’a pas pu être vérifiée. Regarde sur le disque avant de réessayer.")
    return {"status": "executed", "tool_name": outil, "result": await _creation_dite(cible, arguments), "dossier_cree": str(cible)}


async def _creation_dite(cible: Path, arguments: dict[str, Any]) -> str:
    """Les sous-dossiers demandés, puis ce qui est vraiment sur le disque."""
    voulus = [str(x) for x in arguments.get("sous_dossiers") or []]
    faits = await run_in_threadpool(_creer_les_sous_dossiers, cible, voulus)
    dit = f"Dossier « {cible.name} » créé et vérifié sur le disque{',' if faits else ''}{avec_ses_sous_dossiers(faits)}."
    if manquants := [x for x in voulus if x not in faits]:
        dit += f" Non créé : {', '.join(manquants)}."
    return dit


def _creer_les_sous_dossiers(cible: Path, noms: list[str]) -> list[str]:
    """Chacun dans le dossier qui vient d'être créé, avec la même vérification que lui."""
    faits = []
    for nom in noms:
        try:
            creer_dossier(cible, nom, identite_du_dossier(cible))
        except (OSError, RuntimeError, ValueError):
            continue
        faits.append(nom)
    return faits


async def _ouvrir_le_dossier_du_volet(
    session: AsyncSession, pref: Preference | None, arguments: dict[str, Any],
    refus: Callable[[str], dict[str, Any]],
) -> dict[str, Any]:
    """Le oui à « Ouvrir ce dossier à THÉRÈSE ? » : dossier de travail,
    connecteur Fichiers recadré, puis la création demandée, sans redemande."""
    from app.routers import mcp as routeur_mcp

    chemin = arguments["chemin"]
    try:
        ouvert = await run_in_threadpool(_dossier_ouvrable, chemin)
        if str(ouvert) != chemin or identite_du_dossier(ouvert) != tuple(arguments["identite"]):
            return refus("Le dossier a changé depuis la demande. Rien n’a été modifié : redemande l’action.")
    except (OSError, RuntimeError, ValueError):
        return refus(REFUS_DOSSIER_DE_TRAVAIL)
    if pref:
        pref.value = chemin
        pref.updated_at = datetime.now(UTC)
    else:
        session.add(Preference(key="working_directory", value=chemin, category="files"))
    await session.commit()
    etat = await routeur_mcp.recadrer_connecteur_fichiers(chemin)
    ouverture = f"{chemin} est maintenant le dossier de travail de THÉRÈSE."
    if etat == "echec":
        ouverture += " Le connecteur Fichiers n’a pas redémarré : relance-le dans Paramètres > Connecteurs."
    nom = arguments.get("nom")
    if not nom:
        return {"status": "executed", "tool_name": OUVRIR_DOSSIER,
                "result": f"{ouverture} {DEMANDE_NOM}", "_dossier_a_nommer": "ici"}
    try:
        cible = await run_in_threadpool(creer_dossier, ouvert, nom, tuple(arguments["identite"]))
    except FileExistsError:
        return {**refus(f"{ouverture} Un fichier ou un dossier porte déjà ce nom. {DEMANDE_NOM}"),
                "_dossier_a_nommer": "ici"}
    except PermissionError:
        return refus(f"{ouverture} La création a été refusée par le système.")
    except (OSError, RuntimeError, ValueError):
        return refus(f"{ouverture} La présence du dossier n’a pas pu être vérifiée. Regarde sur le disque.")
    return {
        "status": "executed", "tool_name": OUVRIR_DOSSIER,
        "result": f"{ouverture} {await _creation_dite(cible, arguments)}",
        "dossier_cree": str(cible),
    }


def ouvrir_dossier_cree(cible: Path, dossier_de_travail: str) -> None:
    """Ouvre un dossier existant, parent direct dans le périmètre actuel."""
    if cible.parent != Path(dossier_de_travail) or verifier_dossier(cible) != cible:
        raise PermissionError("Le dossier n’est plus dans le périmètre ouvert.")
    chemin = str(cible) + os.sep
    if sys.platform == "win32":
        os.startfile(chemin)
    else:
        commande = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.run(
            [commande, chemin], check=True, timeout=8,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )


async def ouvrir_depuis_le_recu(session: AsyncSession, chemin: str) -> None:
    pref = await _dossier_de_travail(session)
    if pref is None:
        raise PermissionError("Aucun dossier de travail ouvert.")
    await run_in_threadpool(ouvrir_dossier_cree, Path(chemin), pref.value)
