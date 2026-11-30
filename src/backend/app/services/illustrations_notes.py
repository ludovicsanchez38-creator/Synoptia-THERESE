"""Prépare une illustration JPEG, PNG ou WebP pour le stockage local dans une note."""

from io import BytesIO

from PIL import Image, ImageOps

TAILLE_MAX_SOURCE = 10 * 1024 * 1024
TAILLE_MAX_ILLUSTRATION = 512 * 1024
CLE_ILLUSTRATION = "illustration_webp"


def preparer_illustration(source: bytes) -> bytes:
    # Les dimensions sont vérifiées avant de décoder les pixels. Le fichier
    # final ne conserve ni les métadonnées ni les octets du fichier original.
    resultat = BytesIO()
    try:
        with Image.open(BytesIO(source), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 25_000_000 or getattr(image, "is_animated", False):
                raise ValueError("Image trop grande ou animée.")
            orientee = ImageOps.exif_transpose(image)
            orientee.thumbnail((1280, 1280))
            mode = "RGBA" if "A" in orientee.getbands() or "transparency" in orientee.info else "RGB"
            illustration = orientee.convert(mode)
            illustration.save(resultat, format="WEBP", quality=78)
    except Image.DecompressionBombError:
        raise ValueError("Image trop grande.") from None
    donnees = resultat.getvalue()
    if len(donnees) > TAILLE_MAX_ILLUSTRATION:
        raise ValueError("Illustration trop détaillée.")
    return donnees
