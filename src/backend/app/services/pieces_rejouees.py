"""Ce qui reste d'une pièce jointe au message d'après (0.94, relecture du 28/12).

Six devis joints pour les comparer : au second message, quatre seulement étaient relus, les deux autres disparaissaient
sans un mot. Quatre photos ajoutées après un contrat prenaient les quatre places et chassaient le contrat. Et la photo,
elle, n'était plus montrée du tout : « et la porte, elle est de quelle couleur ? » se répondait de mémoire.

Les documents tiennent maintenant dans la fenêtre du modèle, dont le plafond en caractères se dit déjà ; les images ne
prennent plus leur place, et celles du dernier envoi se remontrent au modèle qui les a lues.
"""
from __future__ import annotations

import base64
import logging
from io import BytesIO
from pathlib import Path
from typing import Any

from app.models.entities import Message
from app.services.images_jointes import PLAFOND_IMAGES_PAR_TOUR, charger_images_jointes
from app.services.providers.base import ImageJointe
from sqlmodel import col, select

logger = logging.getLogger(__name__)

#: Documents relus à chaque message, au plus. La vraie borne est le nombre de caractères que le modèle peut recevoir.
DOCUMENTS_RELUS = 12
#: Une photo reste sous les yeux du modèle pendant ces messages-là, puis elle se redemande.
MESSAGES_AVEC_L_IMAGE = 6
#: Une photo de téléphone repart à chaque message : réduite, elle reste lisible et ne pèse plus rien.
_COTE_MAX = 1600


class PiecesRejouees(list[str]):
    """Les documents à relire, et à part ce qui ne l'est pas."""

    def __init__(self) -> None:
        super().__init__()
        #: Documents au-delà du plafond, par leur nom.
        self.laissees: list[str] = []
        self.images: list[str] = []
        self.images_anciennes: list[str] = []
        self.message_des_images: Message | None = None

    def ajouter(self, chemin: str) -> None:
        if len(self) < DOCUMENTS_RELUS:
            self.append(chemin)
        else:
            self.laissees.append(Path(chemin).name)

    def ajouter_image(self, chemin: str, message: Message, rang: int) -> None:
        """`rang` : combien de messages plus récents que celui-ci."""
        if self.message_des_images is None and rang < MESSAGES_AVEC_L_IMAGE:
            self.message_des_images = message
        if message is self.message_des_images:
            self.images.append(chemin)
        else:
            self.images_anciennes.append(Path(chemin).name)

    def avis(self) -> list[str]:
        if not self.laissees:
            return []
        noms = ", ".join(f"« {nom} »" for nom in self.laissees[:5]) + (f" et {len(self.laissees) - 5} autres" if len(self.laissees) > 5 else "")
        return [f"Je relis les {DOCUMENTS_RELUS} derniers documents joints à cette conversation. {noms} : joins de nouveau celui dont tu parles."]


def _reduite(image: ImageJointe) -> ImageJointe:
    try:
        from PIL import Image, ImageOps

        with Image.open(BytesIO(base64.b64decode(image.donnees_base64))) as lue:
            droite = ImageOps.exif_transpose(lue)
            if max(droite.size) <= _COTE_MAX or getattr(lue, "is_animated", False):
                return image
            droite.thumbnail((_COTE_MAX, _COTE_MAX))
            sortie = BytesIO()
            droite.convert("RGB").save(sortie, "JPEG", quality=82)
        return ImageJointe(media_type="image/jpeg", donnees_base64=base64.b64encode(sortie.getvalue()).decode("ascii"))
    except Exception:  # noqa: BLE001 - l'original vaut mieux que rien
        logger.info("Image rejouée sans réduction", exc_info=True)
        return image


async def _lue_par(session: Any, source: Message, modele: str) -> bool:
    """Le même modèle a répondu à ce message. Un modèle sans vision, lui, refuserait chaque message suivant."""
    suivante = (await session.execute(
        select(Message.model, Message.content).where(
            Message.conversation_id == source.conversation_id, Message.role == "assistant", col(Message.created_at) >= source.created_at)
        .order_by(col(Message.created_at), col(Message.id)).limit(1))).first()
    return suivante is not None and suivante[0] == modele and bool((suivante[1] or "").strip())


async def remontrer_les_images(messages: list[Any], pieces: Any, session: Any, modele: str) -> str | None:
    """Pose les images du dernier envoi sur ce message ; rend ce que le modèle doit savoir d'elles."""
    if not isinstance(pieces, PiecesRejouees) or not messages or not (pieces.images or pieces.images_anciennes):
        return None
    absentes = list(pieces.images_anciennes)
    notes: list[str] = []
    place = PLAFOND_IMAGES_PAR_TOUR - len(messages[-1].images or [])
    if pieces.images and pieces.message_des_images is not None and place > 0 and await _lue_par(session, pieces.message_des_images, modele):
        images, _ = charger_images_jointes(pieces.images[:place])
        messages[-1].images = [*(messages[-1].images or []), *map(_reduite, images)]
        if images:
            montrees = ", ".join(f"« {Path(c).name} »" for c in pieces.images[:len(images)])
            notes.append(f"Images jointes plus haut, montrées de nouveau à la fin de ce message : {montrees}.")
        absentes = [Path(c).name for c in pieces.images[len(images):]] + absentes
    else:
        absentes = [Path(c).name for c in pieces.images] + absentes
    if absentes:
        notes.append(
            f"Images jointes plus haut que tu ne vois pas à ce message : {', '.join(f'« {n} »' for n in absentes[:8])}. N'en décris rien de plus que ce "
            "qui en a déjà été dit ; si la question demande de les regarder, demande à la personne de les joindre de nouveau.")
    return f"[{' '.join(notes)}]"
