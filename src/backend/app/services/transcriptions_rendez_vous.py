"""Lecture locale des exports de transcription utilisés dans une note CRM."""

import re
from html import unescape
from io import BytesIO
from zipfile import ZipFile

from app.services.file_parser import AVIS_DOCX_TRONQUE, _extract_docx

TAILLE_MAX_TRANSCRIPTION = 5 * 1024 * 1024
_TAILLE_MAX_DOCX_DECOMPRESSE = 32 * 1024 * 1024
_HORODATAGE = r"(?:[0-9]{2,}:)?[0-5][0-9]:[0-5][0-9]\.[0-9]{3}"
_TEMPS = re.compile(rf"^{_HORODATAGE}[ \t]+-->[ \t]+{_HORODATAGE}(?:[ \t].*)?$")
_VOIX = re.compile(r"<v(?:\.[^\s>.]+)*[ \t]+([^>]+)>")
_BALISE = re.compile(r"<[^>]*>")


def _lire_vtt(contenu: bytes) -> str:
    texte = contenu.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    entete, *blocs = re.split(r"\n[ \t]*\n(?:[ \t]*\n)*", texte)
    if not re.fullmatch(r"WEBVTT(?:[ \t][^\n]*)?", entete.split("\n", 1)[0]):
        return ""
    lignes_lues = []
    for bloc in blocs:
        lignes = bloc.splitlines()
        if not lignes or lignes[0].split(maxsplit=1)[:1] == ["NOTE"] or lignes[0] in {"STYLE", "REGION"}:
            continue
        # L’identifiant d’une réplique, quand il existe, précède ses horaires.
        index = 0 if _TEMPS.fullmatch(lignes[0]) else 1
        if index >= len(lignes) or not _TEMPS.fullmatch(lignes[index]):
            continue
        replique = " ".join(lignes[index + 1:]).strip()
        replique = _VOIX.sub(r"\1 : ", replique)
        if sans_balises := unescape(_BALISE.sub("", replique)).strip():
            lignes_lues.append(sans_balises)
    return "\n".join(lignes_lues)


def lire_transcription(contenu: bytes, extension: str) -> str:
    if extension == ".vtt":
        return _lire_vtt(contenu)

    flux = BytesIO(contenu)
    # La limite d’envoi porte sur le fichier compressé. Borne aussi ce que
    # python-docx devra charger avant de parcourir les paragraphes.
    with ZipFile(flux) as archive:
        if sum(entree.file_size for entree in archive.infolist()) > _TAILLE_MAX_DOCX_DECOMPRESSE:
            raise ValueError("Document Word décompressé trop volumineux.")
    flux.seek(0)
    contenu_word: str = _extract_docx(flux)
    texte = contenu_word.strip()
    if AVIS_DOCX_TRONQUE in texte:
        raise ValueError("Certains tableaux n’ont pas pu être lus en entier.")
    return texte
