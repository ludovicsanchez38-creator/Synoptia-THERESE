"""Copie locale d’un courriel, indépendante de la boîte d’origine."""

import re
from asyncio import to_thread
from datetime import datetime, timezone
from html import escape
from io import BytesIO
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile

import nh3
from app.services.email.base_provider import EmailMessageDTO, EmailProvider
from app.services.html_sanitizer import ALLOWED_ATTRIBUTES, ALLOWED_TAGS

ATTRIBUTS_HORS_LIGNE = {
    **{balise: attributs for balise, attributs in ALLOWED_ATTRIBUTES.items() if balise not in {"a", "img"}},
    "img": {"alt"},
}


def nom_piece_recue(nom: str) -> str:
    fichier = re.split(r"[/\\]", nom)[-1]
    fichier = re.sub(r'[<>:"|?*\x00-\x1f\x7f]', "_", fichier).strip(" .")
    return fichier or "pièce jointe"


def nom_piece_a_enregistrer(nom: str) -> str:
    """Propose un nom de fichier utilisable aussi sous Windows."""
    fichier = nom_piece_recue(nom)
    radical = fichier.partition(".")[0].rstrip(" ").upper()
    if re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", radical):
        return f"_{fichier}"
    return fichier


async def preparer_archive(provider: EmailProvider, message_id: str) -> tuple[str, bytes]:
    message = await provider.get_message(message_id, include_attachments=True)
    if len(message.attachments) < max(message.attachment_count, int(message.has_attachments)):
        raise ValueError("Liste des pièces jointes incomplète.")

    fichiers: dict[str, bytes] = {}
    for rang, piece in enumerate(message.attachments, 1):
        contenu = piece.content
        taille = piece.size
        if contenu is None and piece.attachment_id is not None:
            fichier = await provider.get_attachment(message_id, piece.attachment_id)
            contenu = fichier.content
            if taille is None:
                taille = fichier.size
        if contenu is None or taille is None or len(contenu) != taille:
            raise ValueError("Impossible de vérifier le contenu complet de la pièce jointe.")
        # Un préfixe préserve chaque pièce, y compris les doublons et les noms
        # réservés sous Windows. La longueur est bornée en octets pour l’extraction.
        nom = nom_piece_recue(piece.filename).encode()[:180].decode(errors="ignore").rstrip(" .")
        fichiers[f"pieces-jointes/{rang:03d}-{nom}"] = contenu

    return await to_thread(_ecrire_archive, message, fichiers)


def _page_message(message: EmailMessageDTO, fichiers: dict[str, bytes]) -> str:
    sujet = escape(message.subject or "(Sans objet)")
    expediteur = message.from_email
    if message.from_name and message.from_name != message.from_email:
        expediteur = f"{message.from_name} <{message.from_email}>"
    champs = {
        "De": expediteur,
        "À": ", ".join(message.to_emails),
        "Cc": ", ".join(message.cc_emails),
        "Cci": ", ".join(message.bcc_emails),
        "Adresse de réponse": ", ".join(message.reply_to_emails),
        "Date": message.date.strftime("%d/%m/%Y à %H:%M %Z").strip() if message.date else "",
    }
    entete = "".join(f"<dt>{nom}</dt><dd>{escape(valeur)}</dd>" for nom, valeur in champs.items() if valeur)
    corps = nh3.clean(message.body_html or "", tags=ALLOWED_TAGS, attributes=ATTRIBUTS_HORS_LIGNE)
    if not corps.strip():
        corps = f"<pre>{escape(message.body_plain or '')}</pre>"
    liens = "".join(
        f'<li><a href="{quote(chemin)}">{escape(chemin.split("/", 1)[1])}</a> ({len(contenu)} octets)</li>'
        for chemin, contenu in fichiers.items()
    )
    pieces = f"<ul>{liens}</ul>" if liens else "<p>Aucune pièce jointe.</p>"
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{sujet}</title>
<style>
body {{ font: 1rem/1.5 system-ui, sans-serif; max-width: 52rem; margin: 2rem auto; padding: 0 1rem; overflow-wrap: anywhere; }}
dt {{ font-weight: bold; }}
pre {{ white-space: pre-wrap; font: inherit; }}
section {{ border-top: 1px solid; margin-top: 2rem; }}
</style>
</head>
<body>
<h1>{sujet}</h1>
<dl>{entete}</dl>
<section aria-label="Corps du message">{corps}</section>
<section><h2>Pièces jointes</h2>{pieces}</section>
</body>
</html>
"""


def _ecrire_archive(message: EmailMessageDTO, fichiers: dict[str, bytes]) -> tuple[str, bytes]:
    dossier = datetime.now(timezone.utc).strftime("Courriel-%Y-%m-%d_%H%M%SZ")
    contenu = {"message.html": _page_message(message, fichiers).encode(), **fichiers}
    flux = BytesIO()
    with ZipFile(flux, "w", compression=ZIP_DEFLATED, compresslevel=1) as archive:
        for chemin, octets in contenu.items():
            archive.writestr(f"{dossier}/{chemin}", octets)
    with ZipFile(flux) as archive:
        tailles = {info.filename: info.file_size for info in archive.infolist()}
        if tailles != {f"{dossier}/{chemin}": len(octets) for chemin, octets in contenu.items()} or archive.testzip():
            raise ValueError("Archive incomplète ou illisible.")
    return f"{dossier}.zip", flux.getvalue()
