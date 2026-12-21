"""Courrier Outlook.com et Microsoft 365 via Microsoft Graph."""

import asyncio
import hmac
import re
import secrets
from base64 import b64encode
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any
from weakref import WeakValueDictionary

import httpx
from app.services.html_sanitizer import sanitize_html
from app.services.http_client import get_http_client
from app.services.marquage_ia import entete_ia
from app.services.microsoft_auth import lire_profil_microsoft
from app.services.microsoft_graph import MicrosoftGraph, segment_graph
from bs4 import BeautifulSoup
from fastapi import HTTPException

from .base_provider import (
    EmailAttachmentDTO,
    EmailFolderDTO,
    EmailMessageDTO,
    EmailProvider,
    SendEmailRequest,
)

_DOSSIERS = {"INBOX": "inbox", "SENT": "sentitems", "DRAFT": "drafts", "TRASH": "deleteditems", "SPAM": "junkemail"}
_CHAMPS_LISTE = (
    "id,conversationId,subject,bodyPreview,from,sender,replyTo,toRecipients,ccRecipients,bccRecipients,"
    "receivedDateTime,sentDateTime,lastModifiedDateTime,isRead,flag,importance,isDraft,hasAttachments,parentFolderId"
)
_CHAMPS_SUIVI = (
    "id,conversationId,subject,from,sender,replyTo,toRecipients,ccRecipients,"
    "receivedDateTime,sentDateTime,isDraft,internetMessageId,internetMessageHeaders"
)
_META_PIECE = {"$select": "id,name,size,contentType,isInline"}
_CLE_PAGE = secrets.token_bytes(32)
_MAX_PAGES_RECHERCHE_FILTREE = 5
_VERROUS_BROUILLON: WeakValueDictionary[tuple[str, str], asyncio.Lock] = WeakValueDictionary()
_LIMITE_POST = 3_000_000
_FRAGMENT = 2 * 1024 * 1024
_MIME_PIECE = {"#microsoft.graph.fileAttachment", "#microsoft.graph.itemAttachment"}


def _adresses(elements: list[dict[str, Any]] | None) -> list[str]:
    return [e["emailAddress"]["address"] for e in elements or [] if e.get("emailAddress", {}).get("address")]


def _destinataires(adresses: list[str]) -> list[dict[str, dict[str, str]]]:
    return [{"emailAddress": {"address": adresse}} for adresse in adresses]


def _message(distant: dict[str, Any], etiquette: str | None = None) -> EmailMessageDTO:
    corps = distant.get("body") or {}
    expediteur = (distant.get("from") or distant.get("sender") or {}).get("emailAddress", {})
    brouillon = bool(distant.get("isDraft"))
    date = (distant.get("lastModifiedDateTime") if brouillon else distant.get("receivedDateTime"))
    date = date or distant.get("sentDateTime")
    lu = bool(distant.get("isRead"))
    suivi = (distant.get("flag") or {}).get("flagStatus") == "flagged"
    dossier = etiquette or distant.get("parentFolderId")
    labels = [dossier] if isinstance(dossier, str) and dossier else []
    if not lu:
        labels.append("UNREAD")
    if suivi:
        labels.append("STARRED")
    if brouillon and "DRAFT" not in labels:
        labels.append("DRAFT")
    contenu = corps.get("content")
    est_html = corps.get("contentType", "").lower() == "html"
    html = sanitize_html(contenu) if contenu and est_html else None
    texte = contenu
    if est_html:
        texte = BeautifulSoup(html, "html.parser").get_text(" ", strip=True) if html else None
    return EmailMessageDTO(
        id=distant["id"], thread_id=distant.get("conversationId"), subject=distant.get("subject"),
        snippet=distant.get("bodyPreview"), from_email=expediteur.get("address", ""),
        from_name=expediteur.get("name"), reply_to_emails=_adresses(distant.get("replyTo")),
        to_emails=_adresses(distant.get("toRecipients")), cc_emails=_adresses(distant.get("ccRecipients")),
        bcc_emails=_adresses(distant.get("bccRecipients")),
        date=datetime.fromisoformat(date) if date else None, is_read=lu, is_starred=suivi,
        is_important=distant.get("importance") == "high", is_draft=brouillon,
        body_html=html, body_plain=texte, labels=labels,
        has_attachments=bool(distant.get("hasAttachments")),
    )


def _courriel(demande: SendEmailRequest) -> dict[str, Any]:
    return {
        "subject": demande.subject, "body": {"contentType": "HTML" if demande.is_html else "Text", "content": demande.body},
        "toRecipients": _destinataires(demande.to), "ccRecipients": _destinataires(demande.cc),
        "bccRecipients": _destinataires(demande.bcc),
    }


def _piece(donnees: dict[str, Any], contenu: bytes | None = None) -> EmailAttachmentDTO:
    return EmailAttachmentDTO(
        filename=donnees.get("name") or "pièce jointe",
        content_type=donnees.get("contentType") or (
            "message/rfc822" if donnees.get("@odata.type") == "#microsoft.graph.itemAttachment" else "application/octet-stream"
        ),
        size=donnees.get("size", 0), attachment_id=donnees["id"], content=contenu,
    )


def _dossier(donnees: dict[str, Any], systeme: str | None = None) -> EmailFolderDTO:
    return EmailFolderDTO(
        id=donnees["id"], name=donnees["displayName"], type="system" if systeme else "user",
        message_count=donnees.get("totalItemCount", 0), unread_count=donnees.get("unreadItemCount", 0),
        system_labels=(systeme,) if systeme else (),
    )


class MicrosoftEmailProvider(EmailProvider):
    def __init__(self, access_token: str, account_id: str) -> None:
        self._jeton = access_token
        self._graph = MicrosoftGraph(access_token)
        self._compte = account_id

    @property
    def provider_name(self) -> str:
        return "microsoft"

    def _signature_page(self, url: str, dossier: str | None, query: str | None, non_lus: bool) -> str:
        contexte = repr((self._compte, dossier, query, non_lus, url))
        return hmac.digest(_CLE_PAGE, contexte.encode(), "sha256").hex()

    async def lire_en_tetes_suivi(
        self, limite: int, depuis: datetime,
    ) -> tuple[list[EmailMessageDTO], list[EmailMessageDTO], bool]:
        async def lire(dossier: str, champ_date: str) -> list[EmailMessageDTO]:
            chemin = f"/me/mailFolders/{dossier}/messages"
            parametres = {
                "$select": _CHAMPS_SUIVI, "$top": str(limite + 1), "$orderby": f"{champ_date} desc",
                "$filter": f"{champ_date} ge {depuis.isoformat()}",
            }
            messages = []
            async for distant in self._graph.collection(chemin, parametres):
                dto = _message(distant)
                entetes = {h["name"].lower(): h["value"] for h in distant.get("internetMessageHeaders") or []}
                dto.ajouter_entetes_de_suivi(entetes)
                dto.message_id = distant.get("internetMessageId") or dto.message_id
                if distant.get(champ_date):
                    dto.date = datetime.fromisoformat(distant[champ_date])
                messages.append(dto)
                if len(messages) > limite:
                    break
            return messages

        reception = await lire("inbox", "receivedDateTime")
        envoyes = await lire("sentitems", "sentDateTime")
        try:
            archives = await lire("archive", "receivedDateTime")
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            archives = []
        partiel = any(len(dossier) > limite for dossier in (reception, envoyes, archives))
        return reception[:limite] + archives[:limite], envoyes[:limite], partiel

    async def messages_apres_envoi(
        self, *, message_rfc: str | None, fil: str | None, correspondants: list[str], depuis: datetime,
    ) -> list[EmailMessageDTO]:
        def citer(valeur: str) -> str:
            return valeur.replace("'", "''")

        trouves: dict[str, EmailMessageDTO] = {}
        filtres = []
        if fil:
            filtres.append(f"conversationId eq '{citer(fil)}'")
        filtres += [
            f"receivedDateTime ge {depuis.isoformat()} and from/emailAddress/address eq '{citer(adresse)}'"
            for adresse in correspondants[:10]
        ]
        for filtre in filtres:
            async for distant in self._graph.collection(
                "/me/messages", {"$select": _CHAMPS_SUIVI, "$top": "25", "$filter": filtre},
            ):
                dto = _message(distant)
                entetes = {h["name"].lower(): h["value"] for h in distant.get("internetMessageHeaders") or []}
                dto.ajouter_entetes_de_suivi(entetes)
                dto.message_id = distant.get("internetMessageId") or dto.message_id
                trouves[dto.id] = dto
                if len(trouves) >= 100:
                    return list(trouves.values())
        return list(trouves.values())

    async def list_messages(
        self, folder: str | None = None, max_results: int = 50, page_token: str | None = None,
        query: str | None = None, unread_only: bool = False,
    ) -> tuple[list[EmailMessageDTO], str | None]:
        if query:
            query, retraits = re.subn(r"(?<!\S)is:unread(?!\S)", "", query, flags=re.IGNORECASE)
            query = query.strip() or None
            unread_only = unread_only or bool(retraits)
        etiquette = folder or (None if query else "INBOX")
        favori = etiquette == "STARRED"
        chemin = "/me/messages"
        if etiquette and not favori:
            distant = _DOSSIERS.get(etiquette, etiquette)
            chemin = f"/me/mailFolders/{segment_graph(distant)}/messages"
        params = {"$top": str(max_results), "$select": _CHAMPS_LISTE}
        filtres: list[str] = []
        if query:
            # Graph ne combine pas $search et $filter. Les deux états sont filtrés sur les résultats.
            recherche = query.replace("\\", "\\\\").replace('"', '\\"')
            params["$search"] = f'"{recherche}"'
        else:
            if unread_only:
                filtres.append("isRead eq false")
            if favori:
                filtres.append("flag/flagStatus eq 'flagged'")
            # Pour Graph, les champs du tri doivent être en tête du filtre, s’il existe.
            if filtres:
                filtres.insert(0, "receivedDateTime ge 1900-01-01T00:00:00Z")
                params["$filter"] = " and ".join(filtres)
            params["$orderby"] = "receivedDateTime desc"

        page: str | None = None
        if page_token:
            signature, _, page = page_token.partition(":")
            if not signature.isascii() or not page or not hmac.compare_digest(
                signature, self._signature_page(page, folder, query, unread_only)
            ):
                raise HTTPException(422, "La page Microsoft demandée est invalide. Relance la recherche.")
        filtrer_la_recherche = bool(query and (unread_only or favori))
        pages_vues = {page} if page else set()
        for _ in range(_MAX_PAGES_RECHERCHE_FILTREE):
            donnees = await self._graph.objet("GET", chemin, params=None if page else params, page=page)
            messages = [
                _message(distant, etiquette if not favori else None) for distant in self._graph.elements(donnees)
            ]
            suite = donnees.get("@odata.nextLink")
            if not filtrer_la_recherche:
                break
            messages = [
                m for m in messages if (not unread_only or not m.is_read) and (not favori or m.is_starred)
            ]
            if messages or not suite:
                break
            # Ne saute aucune page qui contient des résultats. Après le plafond,
            # le jeton permet de continuer à partir de la prochaine page brute.
            if suite in pages_vues:
                raise HTTPException(502, "Microsoft Graph a renvoyé la même page plusieurs fois.")
            pages_vues.add(suite)
            page = suite
        if suite:
            self._graph.lien_de_page(suite)
            suite = f"{self._signature_page(suite, folder, query, unread_only)}:{suite}"
        return messages, suite

    async def get_message(
        self, message_id: str, include_body: bool = True, include_attachments: bool = False,
    ) -> EmailMessageDTO:
        chemin = f"/me/messages/{segment_graph(message_id)}"
        champs = f"{_CHAMPS_LISTE},body" if include_body else _CHAMPS_LISTE
        message = _message(await self._graph.objet("GET", chemin, params={"$select": champs}))
        if include_attachments:
            message.attachments = [
                await self._telecharger(chemin, piece) async for piece in self._pieces(chemin)
            ]
            message.attachment_count = len(message.attachments)
        return message

    async def _pieces(self, message: str) -> AsyncIterator[dict[str, Any]]:
        async for piece in self._graph.collection(f"{message}/attachments", _META_PIECE):
            if piece.get("@odata.type") in _MIME_PIECE:
                yield piece

    async def list_attachments(self, message_id: str) -> list[EmailAttachmentDTO]:
        message = f"/me/messages/{segment_graph(message_id)}"
        return [_piece(piece) async for piece in self._pieces(message)]

    async def _telecharger(self, message: str, piece: dict[str, Any]) -> EmailAttachmentDTO:
        identifiant = segment_graph(piece["id"])
        reponse = await self._graph.requete("GET", f"{message}/attachments/{identifiant}/$value")
        return _piece(piece, reponse.content)

    async def get_attachment(self, message_id: str, attachment_id: str) -> EmailAttachmentDTO:
        message = f"/me/messages/{segment_graph(message_id)}"
        piece = await self._graph.objet(
            "GET", f"{message}/attachments/{segment_graph(attachment_id)}", params=_META_PIECE,
        )
        if piece.get("@odata.type") not in _MIME_PIECE:
            raise HTTPException(422, "Cette pièce Microsoft est un lien et ne peut pas être téléchargée ici.")
        return await self._telecharger(message, piece)

    async def _ajouter_piece(self, chemin: str, nom: str, contenu: bytes, mime: str) -> str:
        if len(contenu) < _LIMITE_POST:
            piece = await self._graph.objet("POST", f"{chemin}/attachments", corps={
                "@odata.type": "#microsoft.graph.fileAttachment", "name": nom, "contentType": mime,
                "contentBytes": b64encode(contenu).decode("ascii"),
            })
            identifiant: str = piece["id"]
            return identifiant
        session = await self._graph.objet("POST", f"{chemin}/attachments/createUploadSession", corps={
            "AttachmentItem": {"attachmentType": "file", "name": nom, "size": len(contenu), "contentType": mime},
        })
        url = httpx.URL(session["uploadUrl"])
        if (
            url.scheme != "https" or url.netloc not in {b"outlook.office.com", b"outlook.office365.com", b"outlook.live.com"}
            or url.userinfo or url.fragment
        ):
            raise HTTPException(502, "Microsoft a fourni une adresse de dépôt de pièce jointe invalide.")
        client = await get_http_client()
        emplacement = ""
        for debut in range(0, len(contenu), _FRAGMENT):
            fin = min(debut + _FRAGMENT, len(contenu))
            try:
                resultat = await client.put(url, content=contenu[debut:fin], headers={
                    "Content-Type": "application/octet-stream", "Content-Length": str(fin - debut),
                    "Content-Range": f"bytes {debut}-{fin - 1}/{len(contenu)}",
                }, timeout=25, follow_redirects=False)
            except httpx.HTTPError:
                raise HTTPException(502, "Le dépôt de la pièce jointe Microsoft a été interrompu. Réessaie.") from None
            self._graph.verifier_reponse(resultat)
            if resultat.status_code != (201 if fin == len(contenu) else 200):
                raise HTTPException(502, "Microsoft n’a pas confirmé le dépôt de la pièce jointe.")
            emplacement = resultat.headers.get("Location", "")
        # La valeur vient de la dernière réponse PUT. Aucun appel n’est fait vers cette URL.
        correspondance = re.search(r"/Attachments\('([^']+)'\)\Z", httpx.URL(emplacement).path, flags=re.IGNORECASE)
        if correspondance is None:
            raise HTTPException(502, "Microsoft n’a pas renvoyé l’identifiant de la pièce jointe.")
        return correspondance[1]

    async def create_draft(self, request: SendEmailRequest) -> str:
        corps = _courriel(request)
        marquage = entete_ia(request.ai_provenance)
        if marquage:
            corps["internetMessageHeaders"] = [{"name": "X-Therese-IA", "value": marquage}]
        cree = await self._graph.objet("POST", "/me/messages", corps=corps)
        identifiant: str = cree["id"]
        chemin = f"/me/messages/{segment_graph(identifiant)}"
        try:
            for nom, contenu, mime in request.attachments:
                await self._ajouter_piece(chemin, nom, contenu, mime)
        except HTTPException as exc:
            # Le brouillon créé par cette requête est le seul à nettoyer.
            try:
                await self._graph.requete("DELETE", chemin)
            except HTTPException:
                raise HTTPException(502, "Le dépôt a échoué. Vérifie le brouillon Microsoft avant de réessayer.") from None
            raise exc
        return identifiant

    async def update_draft(self, draft_id: str, request: SendEmailRequest) -> str:
        verrou = _VERROUS_BROUILLON.setdefault((self._compte, draft_id), asyncio.Lock())
        async with verrou:
            await self._remplacer_brouillon(draft_id, request)
        return draft_id

    async def _remplacer_brouillon(self, draft_id: str, request: SendEmailRequest) -> None:
        chemin = f"/me/messages/{segment_graph(draft_id)}"
        original = await self._graph.objet("GET", chemin, params={"$select": "id,isDraft"})
        if not original.get("isDraft"):
            raise HTTPException(409, "Ce brouillon Microsoft a déjà été envoyé.")
        anciennes = [piece async for piece in self._pieces(chemin) if not piece.get("isInline")]
        ajoutees = []
        try:
            for nom, contenu, mime in request.attachments:
                ajoutees.append(await self._ajouter_piece(chemin, nom, contenu, mime))
            await self._graph.requete("PATCH", chemin, corps=_courriel(request))
        except HTTPException as exc:
            # Aucun ancien fichier n’a encore été retiré.
            try:
                for identifiant in ajoutees:
                    await self._graph.requete("DELETE", f"{chemin}/attachments/{segment_graph(identifiant)}")
            except HTTPException:
                raise HTTPException(502, "La modification a échoué. Rouvre le brouillon pour vérifier ses pièces jointes.") from None
            raise exc
        for piece in anciennes:
            try:
                await self._graph.requete("DELETE", f"{chemin}/attachments/{segment_graph(piece['id'])}")
            except HTTPException as exc:
                if exc.status_code != 404:
                    raise HTTPException(502, "Le brouillon a été modifié. Rouvre-le pour vérifier ses pièces jointes.") from None

    async def send_message(self, request: SendEmailRequest) -> str:
        brouillon = await self.create_draft(request)
        await self._graph.requete("POST", f"/me/messages/{segment_graph(brouillon)}/send", envoi=True)
        return brouillon

    async def modify_message(
        self, message_id: str, add_labels: list[str] | None = None, remove_labels: list[str] | None = None,
        mark_read: bool | None = None, mark_starred: bool | None = None,
    ) -> EmailMessageDTO:
        chemin = f"/me/messages/{segment_graph(message_id)}"
        ajouts, retraits = set(add_labels or []), set(remove_labels or [])
        corps: dict[str, Any] = {}
        if mark_read is not None or "UNREAD" in ajouts | retraits:
            corps["isRead"] = mark_read if mark_read is not None else "UNREAD" in retraits
        if mark_starred is not None or "STARRED" in ajouts | retraits:
            suivi = mark_starred if mark_starred is not None else "STARRED" not in retraits
            corps["flag"] = {"flagStatus": "flagged" if suivi else "notFlagged"}
        if corps:
            return _message(await self._graph.objet("PATCH", chemin, corps=corps))
        return await self.get_message(message_id, include_body=False)

    async def delete_message(self, message_id: str, permanent: bool = False) -> None:
        if permanent:
            await self._graph.requete("POST", f"/me/messages/{segment_graph(message_id)}/permanentDelete")
        else:
            await self.move_message(message_id, "TRASH")

    async def move_message(self, message_id: str, destination_folder: str) -> EmailMessageDTO:
        distant = _DOSSIERS.get(destination_folder, destination_folder)
        return _message(await self._graph.objet(
            "POST", f"/me/messages/{segment_graph(message_id)}/move", corps={"destinationId": distant},
        ), destination_folder)

    async def list_folders(self) -> list[EmailFolderDTO]:
        systeme = {}
        for label, alias in _DOSSIERS.items():
            try:
                objet = await self._graph.objet("GET", f"/me/mailFolders/{alias}", params={"$select": "id"})
            except HTTPException as exc:
                if label != "SPAM" or exc.status_code != 404:
                    raise
            else:
                systeme[objet["id"]] = label
        dossiers: list[EmailFolderDTO] = []
        chemins = [("/me/mailFolders", "")]
        vus: set[str] = set()
        while chemins:
            chemin, parent = chemins.pop()
            async for objet in self._graph.collection(chemin):
                identifiant = objet["id"]
                if identifiant in vus:
                    continue
                vus.add(identifiant)
                dossier = _dossier(objet, systeme.get(identifiant))
                dossier.name = f"{parent} / {dossier.name}" if parent else dossier.name
                dossiers.append(dossier)
                if objet.get("childFolderCount"):
                    chemins.append((f"/me/mailFolders/{segment_graph(identifiant)}/childFolders", dossier.name))
        return dossiers

    async def create_folder(self, name: str, parent: str | None = None) -> EmailFolderDTO:
        chemin = f"/me/mailFolders/{segment_graph(parent)}/childFolders" if parent else "/me/mailFolders"
        return _dossier(await self._graph.objet("POST", chemin, corps={"displayName": name}))

    async def rename_folder(self, folder_id: str, name: str) -> EmailFolderDTO:
        return _dossier(await self._graph.objet(
            "PATCH", f"/me/mailFolders/{segment_graph(folder_id)}", corps={"displayName": name},
        ))

    async def delete_folder(self, folder_id: str) -> None:
        await self._graph.requete("DELETE", f"/me/mailFolders/{segment_graph(folder_id)}")

    async def get_profile(self) -> dict[str, str]:
        identifiant, adresse = await lire_profil_microsoft(self._jeton)
        return {"id": identifiant, "email": adresse}
