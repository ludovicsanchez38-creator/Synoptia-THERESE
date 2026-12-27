"""Logo du profil. Seuls les pixels de l'image choisie entrent dans les documents."""

from base64 import b64decode, b64encode
from io import BytesIO

from PIL import Image, ImageOps, ImageStat

_OCTETS_MAX = 5 * 1024 * 1024
_REFUS = "Logo illisible ou trop grand. Choisis une image PNG ou JPEG de 5 Mo et 12 millions de pixels maximum."


def preparer_logo(source: str) -> str:
    """Normalise en PNG, sans chemin, animation, EXIF ni commentaire."""
    if len(source) > 4 * ((_OCTETS_MAX + 2) // 3):
        raise ValueError(_REFUS)
    try:
        donnees = b64decode(source, validate=True)
        if len(donnees) > _OCTETS_MAX:
            raise ValueError(_REFUS)
        with Image.open(BytesIO(donnees), formats=["PNG", "JPEG"]) as image:
            if image.width * image.height > 12_000_000 or getattr(image, "is_animated", False):
                raise ValueError(_REFUS)
            orientee = ImageOps.exif_transpose(image)
            logo = orientee.convert("RGBA")
            logo.thumbnail((720, 360), Image.Resampling.LANCZOS)
            logo.info.clear()
            if logo.getbbox() is None:
                raise ValueError(_REFUS)
            sortie = BytesIO()
            logo.save(sortie, format="PNG")
            return b64encode(sortie.getvalue()).decode("ascii")
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError(_REFUS) from None


def fond_du_logo(image: Image.Image) -> str | None:
    """Laisse un logo opaque tel quel, choisit le support d'une marque transparente."""
    if "A" not in image.getbands():
        return None
    alpha = image.getchannel("A")
    if alpha.histogram()[255] == image.width * image.height:
        return None
    clair = ImageStat.Stat(image.convert("L"), mask=alpha).mean[0] > 170
    return "0B1226" if clair else "FFFFFF"


def sur_papier(logo: bytes) -> bytes:
    """Un logo blanc sur transparent disparaîtrait à l'impression. Seule la copie change."""
    with Image.open(BytesIO(logo), formats=["PNG"]) as image:
        fond = fond_du_logo(image)
        if not fond or fond == "FFFFFF":
            return logo
        support = Image.new("RGBA", image.size, f"#{fond}")
        support.alpha_composite(image.convert("RGBA"))
        sortie = BytesIO()
        support.save(sortie, format="PNG")
        return sortie.getvalue()
