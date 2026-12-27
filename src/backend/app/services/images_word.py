"""Rétablir les déclarations des images incorporées, avant d'ouvrir un Word."""

from __future__ import annotations

from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile

from lxml import etree

_TYPES = "[Content_Types].xml"
_NS = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_ENTETES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"II*\x00", "image/tiff"),
    (b"MM\x00*", "image/tiff"),
)
_EXTENSIONS = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "tif": "image/tiff", "tiff": "image/tiff"}


def images_declarees(archive: ZipFile) -> BytesIO | None:
    """Une copie en mémoire seulement si le manifeste contredit une image reconnue.

    Une image sans type suffit à rendre tout le document illisible pour python-docx.
    Ne jamais déduire le type du seul nom ni ouvrir de lien extérieur.
    """
    noms = archive.namelist()
    medias = [n for n in noms if n.startswith(("word/media/", "docProps/thumbnail.")) and not n.endswith("/")]
    if not medias or _TYPES not in noms or archive.getinfo(_TYPES).file_size > 2 * 1024 * 1024:
        return None
    types = etree.fromstring(archive.read(_TYPES), etree.XMLParser(resolve_entities=False, no_network=True))
    if types.tag != _NS + "Types":
        return None
    generaux = {x.get("Extension", "").lower(): x for x in types.iterchildren(_NS + "Default")}
    particuliers = {x.get("PartName"): x for x in types.iterchildren(_NS + "Override")}
    change = False
    for nom in medias:
        with archive.open(nom) as fichier:
            debut = fichier.read(8)
        mime = next((type_ for marque, type_ in _ENTETES if debut.startswith(marque)), None)
        if not mime:
            continue
        extension = PurePosixPath(nom).suffix[1:].lower()
        declaration = particuliers.get("/" + nom)
        if declaration is None:
            generale = generaux.get(extension)
            if generale is not None and generale.get("ContentType") == mime:
                continue
            if generale is None and _EXTENSIONS.get(extension) == mime:
                declaration = etree.SubElement(types, _NS + "Default", Extension=extension)
                generaux[extension] = declaration
            else:
                declaration = etree.SubElement(types, _NS + "Override", PartName="/" + nom)
        if declaration.get("ContentType") != mime:
            declaration.set("ContentType", mime)
            change = True
    if not change:
        return None

    # Ne pas entreprendre une seconde décompression démesurée pour une réparation.
    if len(set(noms)) != len(noms) or sum(x.file_size for x in archive.infolist()) > 100 * 1024 * 1024:
        return None
    resultat = BytesIO()
    with ZipFile(resultat, "w") as copie:
        for entree in archive.infolist():
            contenu = etree.tostring(types, encoding="UTF-8", xml_declaration=True) if entree.filename == _TYPES else archive.read(entree)
            copie.writestr(entree, contenu)
    resultat.seek(0)
    return resultat
