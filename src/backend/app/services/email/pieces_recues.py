"""Lecture ponctuelle dans le compte choisi, sans indexation ni fichier joint au fil."""

from __future__ import annotations

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast
from zipfile import ZipFile

from app.services import file_parser
from app.services.email.archive_locale import nom_piece_a_enregistrer
from app.services.email.base_provider import EmailAttachmentDTO, EmailProvider
from app.services.lecture_documents import couper_document, taille_partie_lecture
from app.services.memory_card_context import AccordFichesRequis, documents_autorises
from app.services.prompt_security import get_prompt_security

OUTIL = "lire_piece_recue"
ACCORD_REQUIS = "Ton accord « documents » est nécessaire pour lire la pièce jointe avec ce fournisseur."
CHOISIR_MAIL = "Ouvre le message dans Mail ou précise son objet et son expéditeur."
ECHEC = "Impossible de lire cette pièce jointe. Vérifie le message dans Mail et réessaie."
_OFFICE = {".docx", ".xlsx", ".xlsm", ".pptx"}
_FORMATS = _OFFICE | {".pdf"} | file_parser.TEXT_EXTENSIONS | file_parser.CODE_EXTENSIONS | file_parser.CSV_EXTENSIONS

LECTURE = {
    "type": "function",
    "function": {
        "name": OUTIL,
        "description": (
            "Lit le texte d’une pièce jointe reçue par mail, sans l’enregistrer. "
            "Sans argument pour le message ouvert dans Mail. En cas d’ambiguïté, demande laquelle."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Seulement pour un autre mail, recherche unique par objet ou adresse comme read_emails."},
                "nom": {"type": "string", "description": "Nom exact de la pièce quand il y en a plusieurs."},
                "debut": {"type": "integer", "minimum": 0, "description": "Position indiquée pour lire la suite."},
            },
            "required": [],
        },
    },
}


class AccordPieceRequise(AccordFichesRequis):
    """Le tour doit reprendre après l’accord pour les documents, sans créer de fiche."""

    def __init__(self, destination: str):
        super().__init__(destination, "documents", ACCORD_REQUIS)


class PieceLue(str):
    """Le texte et son origine, marqués ensemble uniquement après une lecture réussie."""

    nom: str

    def __new__(cls, texte: str, nom: str) -> PieceLue:
        rendu = super().__new__(cls, texte)
        rendu.nom = nom
        return rendu


async def lister(provider: EmailProvider, message_id: str) -> list[EmailAttachmentDTO]:
    """La même liste dans le volet Mail et dans la conversation."""
    if provider.provider_name == "microsoft":
        from app.services.email.microsoft_provider import MicrosoftEmailProvider

        return await cast(MicrosoftEmailProvider, provider).list_attachments(message_id)
    if provider.provider_name == "gmail":
        return (await provider.get_message(message_id, include_attachments=True)).attachments
    return (await provider.get_message(message_id)).attachments


def _extraire(extension: str, contenu: bytes) -> str | None:
    # Le nom contrôlé par l'expéditeur n'est jamais un chemin, même dans le répertoire privé.
    # Le même travailleur possède le dossier jusqu'à la fin, y compris si le fil est arrêté.
    with TemporaryDirectory(prefix="therese-piece-") as dossier:
        fichier = Path(dossier) / ("piece" + extension)
        fichier.write_bytes(contenu)
        if extension in _OFFICE:
            with ZipFile(fichier) as archive:
                if sum(entree.file_size for entree in archive.infolist()) > file_parser.MAX_FILE_SIZE_BYTES:
                    raise file_parser.ErreurTailleFichier
        return file_parser.extract_text(fichier)


def _donnees(texte: str) -> str:
    return str(get_prompt_security().sanitize_for_context(texte, source="fichier"))


async def lire(
    provider: EmailProvider, message_id: str | None, arguments: dict[str, Any], config: Any,
) -> str:
    """Ni identifiant de message ni identifiant de pièce ne viennent du modèle."""
    query = arguments.get("query", "")
    nom = arguments.get("nom", "")
    debut = arguments.get("debut", 0)
    if not isinstance(query, str) or not isinstance(nom, str) or type(debut) is not int or debut < 0:
        return "Précise le mail, le nom de la pièce ou la position de lecture."
    if query.strip():
        messages, suite = await provider.list_messages(query=query.strip(), max_results=2)
        if not messages:
            return "Aucun mail trouvé pour cette recherche. " + CHOISIR_MAIL
        if len(messages) != 1 or suite:
            return "Plusieurs mails possibles. " + CHOISIR_MAIL
        message_id = messages[0].id
    if not message_id:
        return CHOISIR_MAIL

    pieces = await lister(provider, message_id)
    if not pieces:
        return "Aucune pièce jointe disponible dans ce mail."
    noms = [nom_piece_a_enregistrer(p.filename) for p in pieces]
    choix = [p for p, n in zip(pieces, noms, strict=True) if not nom.strip() or n.casefold() == nom.strip().casefold()]
    if len(choix) != 1:
        return ("Aucune pièce lue. Demande à la personne de préciser le nom ou de vérifier les doublons dans Mail.\n"
                + _donnees("Pièces jointes : " + ", ".join(noms)[:1500]))
    piece = choix[0]
    nom = nom_piece_a_enregistrer(piece.filename)
    extension = Path(nom).suffix.lower()
    if extension not in _FORMATS or piece.attachment_id is None:
        return "Je ne peux pas extraire le texte de cette pièce. Dans Mail, choisis « Enregistrer » pour l’ouvrir."
    if (piece.size or 0) > file_parser.MAX_FILE_SIZE_BYTES:
        return file_parser.ERREUR_TAILLE_FICHIER
    if not documents_autorises(config, None):
        return ACCORD_REQUIS
    recu = await provider.get_attachment(message_id, piece.attachment_id)
    contenu = recu.content
    if (contenu is None or recu.filename != piece.filename or recu.attachment_id != piece.attachment_id
            or any(taille is not None and len(contenu) != taille for taille in (piece.size, recu.size))):
        return ECHEC
    if len(contenu) > file_parser.MAX_FILE_SIZE_BYTES:
        return file_parser.ERREUR_TAILLE_FICHIER

    texte = await asyncio.to_thread(_extraire, extension, contenu)
    if not documents_autorises(config, None):
        return ACCORD_REQUIS
    if not texte or not texte.strip():
        return str(file_parser.avis_sans_texte(Path("pièce jointe" + extension)))
    if debut >= len(texte):
        return "La position demandée dépasse la fin de la pièce jointe."
    extrait = couper_document(texte, taille_partie_lecture(config), debut=debut)
    rendu = _donnees(f"Pièce jointe reçue : {nom}\n{extrait.contenu}")
    if extrait.reste:
        rendu += f"\nExtrait incomplet. Pour la suite, rappelle {OUTIL} avec les mêmes arguments et debut={extrait.fin}."
    if extrait.pages_au_dela:
        rendu += "\nLes pages au-delà de la centième n’ont pas été lues. Signale cette limite."
    return PieceLue(rendu, nom)
