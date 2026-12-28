"""
THERESE v2 - IMAP/SMTP Provider

Generic IMAP/SMTP implementation of EmailProvider.
Supports any standard IMAP/SMTP server (Gmail, Outlook, Fastmail, etc.)

BUG-095: Robust timeout and error handling matching test_connection's approach.
"""

import asyncio
import contextlib
import logging
import re
import ssl
from collections import Counter
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid, parsedate_to_datetime
from functools import cached_property
from imaplib import IMAP4
from typing import Any

import aiosmtplib
from app.services.civil_time import date_civile_paris
from app.services.email.base_provider import (
    EmailAttachmentDTO,
    EmailFolderDTO,
    EmailMessageDTO,
    EmailProvider,
    LimiteTailleCourriel,
    SendEmailRequest,
)
from app.services.error_handler import DossierArchivesAbsent, ErreurPourEcran
from app.services.html_sanitizer import sanitize_html
from imap_tools import AND, OR, H, MailAttachment, MailBox, MailMessage, MailMessageFlags
from imap_tools.errors import MailboxLoginError, MailboxUidsError
from imap_tools.folder import FolderInfo

from .base_provider import EnvoiPartiel

logger = logging.getLogger(__name__)

# Timeout for IMAP operations (seconds).
# test_connection uses 15s; data operations get more time because
# fetching many messages legitimately takes longer than a handshake.
IMAP_CONNECT_TIMEOUT = 15
IMAP_OPERATION_TIMEOUT = 30
#: Le mail est déjà remis : ranger sa copie n'a pas à retarder la réponse, ni à la faire passer pour un échec.
DELAI_DU_RANGEMENT_S = 15
PREFIXE_DOSSIER_IMAP = "imap:"
# Valeur renvoyée par imap-tools quand la date du message est inconnue.
DATE_IMAP_INCONNUE = datetime(1900, 1, 1)
_DATE_INTERNE = re.compile(
    rb'(?:^|[ (])INTERNALDATE "([ 0-9]?[0-9]-[a-z]{3}-[0-9]{4} '
    rb'[0-9]{2}:[0-9]{2}:[0-9]{2} [+-][0-9]{4})"',
    re.IGNORECASE,
)


class _CourrielAvecDateInterne(MailMessage):
    @cached_property
    def date(self) -> datetime:
        if not self.date_str.strip():
            # imap-tools conserve les attributs FETCH avant et après le littéral BODY.
            for attributs in self._raw_flag_data:
                correspondance = _DATE_INTERNE.search(attributs)
                if correspondance:
                    try:
                        date = parsedate_to_datetime(correspondance[1].decode("ascii"))
                    except ValueError:
                        continue
                    return date if date.tzinfo is not None else date.replace(tzinfo=UTC)
        return super().date


class _BoiteAvecDateInterne(MailBox):
    email_message_class = _CourrielAvecDateInterne

    # imap-tools fixe les attributs dans fetch(). On complète la requête au
    # point où la bibliothèque l'envoie, en gardant sa pagination et BODY.PEEK.
    def _fetch_by_one(
        self, uid_list: Sequence[str], message_parts: str,
    ) -> Iterator[list[bytes | tuple[bytes, bytes]]]:
        return super()._fetch_by_one(uid_list, message_parts.removesuffix(")") + " INTERNALDATE)")

    def _fetch_in_bulk(
        self, uid_list: Sequence[str], message_parts: str, reverse: bool, bulk: int,
    ) -> Iterator[list[bytes | tuple[bytes, bytes]]]:
        return super()._fetch_in_bulk(uid_list, message_parts.removesuffix(")") + " INTERNALDATE)", reverse, bulk)


def _pieces_du_courriel(msg: MailMessage) -> Iterator[MailAttachment]:
    # Les identifiants IMAP sont des positions. Les invitations sans nom ni
    # Content-ID viennent après les pièces que la bibliothèque indexe déjà.
    yield from msg.attachments
    courriel = getattr(msg, "obj", None)
    if courriel is not None:
        for part in courriel.walk():
            if part.get_content_type() == "text/calendar" and not part.get_filename() and part.get("Content-ID") is None:
                yield MailAttachment(part)


def _nom_piece_imap(piece: MailAttachment) -> str:
    if not piece.filename and piece.content_type == "text/calendar":
        return "invitation.ics"
    return piece.filename


def _smtp_security_hint(port: int, use_starttls: bool) -> str | None:
    """Détecte une combinaison port/mode de sécurité incohérente.

    Les deux conventions dominantes : 465 = SSL/TLS direct (implicite),
    587 = STARTTLS. Une inversion ne produit AUCUNE erreur explicite côté
    serveur (chacun attend l'autre) - juste un timeout muet, illisible pour
    un non-technicien (retour Dr_logic-3D, 05/07/2026).
    """
    if port == 465 and use_starttls:
        return (
            "Le port 465 attend une connexion SSL/TLS directe : "
            "décoche « Utiliser TLS/STARTTLS » (ou passe au port 587 en gardant STARTTLS)."
        )
    if port == 587 and not use_starttls:
        return (
            "Le port 587 attend du STARTTLS : "
            "coche « Utiliser TLS/STARTTLS » (ou passe au port 465 en SSL direct)."
        )
    return None


def _humanize_smtp_error(e: Exception, port: int, use_starttls: bool) -> str:
    """Traduit une erreur SMTP brute en message français actionnable."""
    text = str(e)
    lower = text.lower()
    if isinstance(e, aiosmtplib.SMTPAuthenticationError) or "535" in text or "authentication" in lower:
        return (
            "SMTP : identifiants refusés par le serveur. Vérifie l'adresse email et le "
            "mot de passe - pour Gmail, Outlook ou Yahoo, il faut un « mot de passe "
            "d'application », pas le mot de passe du compte."
        )
    if isinstance(e, (ConnectionRefusedError, aiosmtplib.SMTPConnectError)) or "refused" in lower:
        hint = _smtp_security_hint(port, use_starttls)
        return f"SMTP : connexion refusée par le serveur (port {port}). " + (
            hint or "Vérifie l'adresse du serveur et le port."
        )
    if "getaddrinfo" in lower or "name or service" in lower or "nodename" in lower:
        return "SMTP : serveur introuvable. Vérifie l'adresse du serveur SMTP (ex. smtp.monfournisseur.fr)."
    if isinstance(e, ssl.SSLError) or "ssl" in lower or "tls" in lower:
        hint = _smtp_security_hint(port, use_starttls)
        return "SMTP : échec de la négociation SSL/TLS. " + (
            hint or "Vérifie le mode de sécurité choisi et le port."
        )
    return f"SMTP : {text}"


def _humanize_imap_error(e: Exception) -> str:
    """Traduit une erreur IMAP brute en message français actionnable."""
    text = str(e)
    lower = text.lower()
    if "authenticationfailed" in lower.replace(" ", "") or "login failed" in lower or "invalid credentials" in lower:
        return (
            "IMAP : identifiants refusés par le serveur. Vérifie l'adresse email et le "
            "mot de passe - pour Gmail, Outlook ou Yahoo, il faut un « mot de passe "
            "d'application », pas le mot de passe du compte."
        )
    if "getaddrinfo" in lower or "name or service" in lower or "nodename" in lower:
        return "IMAP : serveur introuvable. Vérifie l'adresse du serveur IMAP (ex. imap.monfournisseur.fr)."
    if isinstance(e, ConnectionRefusedError) or "refused" in lower:
        return "IMAP : connexion refusée par le serveur. Vérifie l'adresse du serveur et le port (993 en SSL)."
    if isinstance(e, ssl.SSLError) or "ssl" in lower:
        return "IMAP : échec de la négociation SSL. Vérifie le port (993 = SSL, 143 = sans SSL) et l'option SSL."
    return f"IMAP : {text}"


def _nom_de_l_expediteur(msg: MailMessage) -> str | None:
    """« Mme Rolland », pas c.rolland@… : la liste, le point du matin et les cartes parlent de personnes."""
    from email.header import decode_header, make_header
    from email.utils import parseaddr

    # imap-tools s'arrête au premier mot encodé : « Négoce Sanitaire » devenait « Négoce ».
    brut = msg.obj.get("From") if getattr(msg, "obj", None) is not None else None
    try:
        nom = str(make_header(decode_header(parseaddr(str(brut))[0]))) if brut else ""
    except (LookupError, UnicodeError, ValueError):
        nom = str(getattr(getattr(msg, "from_values", None), "name", "") or "")
    return " ".join(nom.split()) or None


_PERSONNE_CHERCHEE_RE = re.compile(r'(?<!\S)(?P<sens>from|de|to|à)\s*:\s*(?P<nom>"[^"]+"|\S+)', re.IGNORECASE)


def _personnes_cherchees(query: str) -> tuple[list[tuple[str, str]], str]:
    """« from:comptable facture » : ([("from", "comptable")], "facture")."""
    trouvees = [("from" if m["sens"].casefold() in ("from", "de") else "to", m["nom"].strip('"').strip())
                for m in _PERSONNE_CHERCHEE_RE.finditer(query)]
    return [(sens, nom) for sens, nom in trouvees if nom], " ".join(_PERSONNE_CHERCHEE_RE.sub(" ", query).split())


_FILTRE_RE = re.compile(
    r'(?<!\S)(?P<cle>is|in|label|category|has|after|since|depuis|newer|before|avant|older|on|date|newer_than|older_than)'
    r'\s*:\s*(?P<valeur>"[^"]*"|\S+)', re.IGNORECASE)
_SUJET_CHERCHE_RE = re.compile(r'(?<!\S)(?:subject|sujet|objet)\s*:\s*("[^"]+"|\S+)', re.IGNORECASE)
_DUREE_RE = re.compile(r"(\d{1,4})\s*([dwmyj])", re.IGNORECASE)
_JOURS_PAR_UNITE = {"d": 1, "j": 1, "w": 7, "m": 30, "y": 365}
#: Une recherche faite de ces seuls mots demande une période ou un tri, pas un texte.
_MOTS_DE_TRI = frozenset({
    "mail", "mails", "email", "emails", "message", "messages", "important", "importants", "importante", "importantes", "urgent",
    "urgents", "récent", "récents", "reçu", "reçus", "du", "de", "d", "les", "mes", "jour", "inbox"})


def _jour_cherche(valeur: str, aujourdhui: date) -> date | None:
    valeur = valeur.strip('"').casefold().replace("’", "'")
    if valeur in ("today", "aujourd'hui"):
        return aujourdhui
    if valeur in ("yesterday", "hier"):
        return aujourdhui - timedelta(days=1)
    if trouve := re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:t.*)?", valeur):
        annee, mois, jour = map(int, trouve.groups())
    elif trouve := re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", valeur):
        jour, mois, annee = map(int, trouve.groups())
    else:
        return None
    try:
        return date(annee, mois, jour)
    except ValueError:
        return None


def _filtres_de_recherche(query: str, aujourdhui: date | None = None) -> tuple[dict[str, Any], str]:
    """0.93 : « mes mails d'aujourd'hui sans réponse ? » répondait « aucun e-mail » sur une boîte pleine.

    Les filtres que le modèle écrit (« is:unread », « after:2026/12/22 », « newer_than:2d ») se
    cherchaient comme des mots du message. Rend les conditions IMAP et ce qui reste à chercher ;
    un filtre que ce serveur n'a pas (« is:important ») se retire au lieu de vider la réponse."""
    present = aujourdhui or date_civile_paris()
    conditions: dict[str, Any] = {}
    for trouve in _FILTRE_RE.finditer(query):
        cle, valeur = trouve["cle"].casefold(), trouve["valeur"].strip('"').casefold()
        if cle == "is":
            if valeur in ("unread", "read"):
                conditions["seen"] = valeur == "read"
            elif valeur in ("starred", "flagged"):
                conditions["flagged"] = True
        elif cle in ("newer_than", "older_than"):
            if duree := _DUREE_RE.fullmatch(valeur):
                jour = present - timedelta(days=int(duree[1]) * _JOURS_PAR_UNITE[duree[2].casefold()])
                conditions["date_gte" if cle == "newer_than" else "date_lt"] = jour
        elif (jour_dit := _jour_cherche(valeur, present)) is not None:
            if cle in ("on", "date"):
                conditions["date_gte"], conditions["date_lt"] = jour_dit, jour_dit + timedelta(days=1)
            elif cle in ("before", "avant", "older"):
                conditions["date_lt"] = jour_dit
            else:
                conditions["date_gte"] = jour_dit
    reste = " ".join(_FILTRE_RE.sub(" ", query).split())
    mots = reste.casefold().replace("’", "'").replace("d'aujourd'hui", "aujourd'hui").replace("non lus", "unread").replace("non lu", "unread").split()
    if mots and all(m in _MOTS_DE_TRI or m in ("aujourd'hui", "today", "hier", "yesterday", "unread") for m in mots) and (
            conditions or {"aujourd'hui", "today", "hier", "yesterday", "unread"} & set(mots)):
        if (jour_dit := next((j for m in mots if (j := _jour_cherche(m, present))), None)) is not None:
            conditions["date_gte"] = jour_dit
            if jour_dit < present:
                conditions["date_lt"] = present
        if "unread" in mots:
            conditions["seen"] = False
        reste = ""
    return conditions, reste


def _objet_du_message(msg: MailMessage) -> str:
    """L'objet, déplié avant d'être décodé : imap-tools perdait l'espace au
    repli (« pièces à » puis « fournir » donnait « pièces àfournir »)."""
    from email.header import decode_header, make_header

    brut = msg.obj.get("Subject") if getattr(msg, "obj", None) is not None else None
    if isinstance(brut, str) and re.search(r"[\r\n]", brut):
        with contextlib.suppress(LookupError, UnicodeError, ValueError):
            return str(make_header(decode_header(re.sub(r"\r?\n(?=[ \t])", "", brut)))).strip()
    return str(msg.subject or "")


def _refus_d_identifiants(e: Exception) -> bool:
    """Le serveur a répondu et n'a pas reconnu la personne : ni réseau, ni port, ni certificat."""
    return isinstance(e, (MailboxLoginError, aiosmtplib.SMTPAuthenticationError))


#: Ce qui bloque le plus souvent après un refus, chez une messagerie donnée.
_AIDE_APRES_UN_REFUS = {
    "orange.fr": (
        "Chez Orange, si tu as déjà créé un mot de passe dédié aux logiciels de messagerie, c'est le seul accepté. "
        "Vérifie aussi que les accès sont actifs dans ta messagerie sur orange.fr : « Tous les paramètres », "
        "« Sécurité », « Protocoles POP ou IMAP »."
    ),
}


def _make_ssl_context() -> ssl.SSLContext:
    """
    Create a permissive SSL context for private/self-signed IMAP servers.

    Some corporate or small-provider IMAP servers use certificates that
    fail strict verification (self-signed, expired intermediate, wrong CN).
    We try the system default first; the caller falls back to this only
    when the default context raises an SSL error.
    """
    ctx = ssl.create_default_context()
    # Private providers may have certificate issues - be lenient
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


class ImapSmtpProvider(EmailProvider):
    """
    IMAP/SMTP implementation of EmailProvider.

    Supports any standard IMAP/SMTP server.
    """

    def __init__(
        self,
        email_address: str,
        password: str,
        imap_host: str,
        imap_port: int = 993,
        smtp_host: str = "",
        smtp_port: int = 587,
        use_ssl: bool = True,
        smtp_use_tls: bool = True,
        allow_insecure_tls: bool = False,
        identifiant: str | None = None,
    ):
        """
        Initialize IMAP/SMTP provider.

        Args:
            email_address: Email address for login
            password: Password or app-specific password
            imap_host: IMAP server hostname
            imap_port: IMAP server port (default 993 for SSL)
            smtp_host: SMTP server hostname (defaults to imap_host if empty)
            smtp_port: SMTP server port (default 587 for TLS)
            use_ssl: Use SSL for IMAP connection
            smtp_use_tls: Use STARTTLS for SMTP
            identifiant: Nom de connexion, quand ce n'est pas l'adresse entière
        """
        self._email = email_address
        self.identifiant = identifiant or email_address
        self._password = password
        self._imap_host = imap_host
        self._imap_port = imap_port
        self._smtp_host = smtp_host or imap_host
        self._smtp_port = smtp_port
        self._use_ssl = use_ssl
        self._smtp_use_tls = smtp_use_tls
        # 31/08/2026 : toute erreur TLS declenchait un second essai SANS
        # verification, qui rejouait l'adresse et le mot de passe. Un
        # intermediaire presentant un certificat quelconque provoquait
        # l'erreur et recevait les identifiants. La souplesse necessaire aux
        # serveurs d'entreprise auto-signes reste possible, mais elle devient
        # un choix explicite de l'utilisateur, jamais un repli automatique.
        self._allow_insecure_tls = allow_insecure_tls

    @property
    def provider_name(self) -> str:
        return "imap"

    @property
    def supports_labels(self) -> bool:
        return False  # IMAP uses folders, not labels

    @property
    def supports_threads(self) -> bool:
        return False  # Standard IMAP doesn't have thread grouping

    @property
    def supports_search(self) -> bool:
        return True

    # ============================================================
    # Connection Helpers
    # ============================================================

    def _create_mailbox(self, timeout: int = IMAP_CONNECT_TIMEOUT) -> MailBox:
        """
        Create a MailBox instance with socket-level timeout.

        Uses the system SSL context first; falls back to a permissive
        context for private providers with certificate issues.
        """
        return _BoiteAvecDateInterne(
            self._imap_host,
            self._imap_port,
            timeout=timeout,
        )

    def _create_mailbox_permissive(self, timeout: int = IMAP_CONNECT_TIMEOUT) -> MailBox:
        """
        Create a MailBox with permissive SSL for servers with cert issues.
        """
        return _BoiteAvecDateInterne(
            self._imap_host,
            self._imap_port,
            timeout=timeout,
            ssl_context=_make_ssl_context(),
        )

    # Cycle 6 (P1) : un UID IMAP n'a de sens que dans SON dossier. L'identifiant
    # d'un message hors INBOX porte donc son dossier (« Sent::12 ») ; un
    # identifiant nu reste un message de la boîte de réception (compatibilité
    # des identifiants déjà enregistrés). Avant : lire, marquer, supprimer ou
    # déplacer un message des Envoyés agissait sur l'UID homonyme de l'INBOX.
    _SEPARATEUR_DOSSIER = "::"

    @classmethod
    def _identifiant(cls, folder: str, uid: str) -> str:
        if not folder or folder.upper() == "INBOX":
            return str(uid)
        return f"{folder}{cls._SEPARATEUR_DOSSIER}{uid}"

    @classmethod
    def _dossier_et_uid(cls, message_id: str) -> tuple[str, str]:
        dossier, sep, uid = str(message_id).rpartition(cls._SEPARATEUR_DOSSIER)
        if not sep:
            return "INBOX", str(message_id)
        return dossier or "INBOX", uid

    @staticmethod
    def _criteres(unread_only: bool, query: str | None, flagged_only: bool) -> Any:
        """Cycle 6 : « non lus », « mot-clé » et « suivis » se COMBINENT ; avant,
        la recherche par mot-clé remplaçait le filtre des non-lus."""
        conditions: dict[str, Any] = {}
        if unread_only:
            conditions["seen"] = False
        if flagged_only:
            conditions["flagged"] = True
        if query:
            lues, query = _filtres_de_recherche(query)
            conditions = {**lues, **conditions}
        if query:
            champ, _, valeur = query.strip().partition(":")
            if champ.casefold() == "subject":
                sujet = valeur.strip()
                if len(sujet) >= 2 and sujet[0] == sujet[-1] == '"':
                    sujet = sujet[1:-1].strip()
                if sujet:
                    return AND(subject=sujet, **conditions)
            # « sujet formation » est un exemple donné au modèle.
            if (nomme := re.fullmatch(r"(?:sujet|objet|subject)\s+(\S.*)", query.strip(), re.IGNORECASE)):
                return AND(subject=nomme[1].strip('"'), **conditions)
            personnes, reste = _personnes_cherchees(query)
            sujets = [m[1].strip('"') for m in _SUJET_CHERCHE_RE.finditer(reste)]
            reste = " ".join(_SUJET_CHERCHE_RE.sub(" ", reste).split())
            if sujets:
                de_qui = [AND(from_=nom) if sens == "from" else AND(to=nom) for sens, nom in personnes]
                return AND(*de_qui, *(AND(subject=sujet) for sujet in sujets), *([OR(subject=reste, body=reste)] if reste else []), **conditions)
            if personnes:
                # « from:comptable » est annoncé au modèle : en IMAP, il cherchait ces mots dans le corps.
                par_personne = [AND(from_=nom) if sens == "from" else AND(to=nom) for sens, nom in personnes]
                return AND(*par_personne, *([OR(subject=reste, body=reste)] if reste else []), **conditions)
            return AND(OR(subject=query, body=query), **conditions)
        return AND(**conditions) if conditions else "ALL"

    @classmethod
    def _criteres_elargis(cls, unread_only: bool, query: str | None, flagged_only: bool) -> Any | None:
        """Rien dans l'objet ni dans le corps : la même demande, chez l'expéditeur et mot à mot."""
        lues, query = _filtres_de_recherche(query or "")
        if not query or ":" in query:
            return None
        mots = [mot for mot in re.findall(r"[\w@.-]+", query) if len(mot) > 2][:6]
        if not mots:
            return None
        conditions: dict[str, Any] = {**lues, **({"seen": False} if unread_only else {}), **({"flagged": True} if flagged_only else {})}
        return AND(*(OR(subject=mot, body=mot, from_=mot, to=mot) for mot in mots), **conditions)

    def _connect_mailbox(
        self,
        initial_folder: str | None = "INBOX",
        timeout: int = IMAP_CONNECT_TIMEOUT,
    ) -> MailBox:
        """
        Connect and login to IMAP, with automatic SSL fallback.

        Tries standard SSL first, then falls back to permissive SSL
        if the server has certificate issues.

        Returns a logged-in MailBox context manager (use with `with`).
        """
        try:
            mb = self._create_mailbox(timeout=timeout)
            return mb.login(self.identifiant, self._password, initial_folder=initial_folder)
        except ssl.SSLError as e:
            if not self._allow_insecure_tls:
                logger.error(
                    "IMAP : certificat refuse pour %s. Le mot de passe n'a PAS "
                    "ete renvoye. Si ce serveur utilise un certificat "
                    "auto-signe connu de toi, active explicitement la "
                    "connexion sans verification pour ce compte. Detail : %s",
                    self._imap_host, e,
                )
                raise
            logger.warning(
                f"IMAP SSL error for {self._imap_host}, retrying with permissive SSL "
                f"(consenti explicitement pour ce compte) : {e}"
            )
            mb = self._create_mailbox_permissive(timeout=timeout)
            return mb.login(self.identifiant, self._password, initial_folder=initial_folder)

    async def _run_imap_operation(
        self,
        sync_fn,
        timeout: float = IMAP_OPERATION_TIMEOUT,
        operation_name: str = "IMAP",
    ):
        """
        Run a synchronous IMAP function in an executor with async timeout.

        This is the central pattern used by all IMAP operations to ensure
        consistent timeout handling matching test_connection's approach.

        Args:
            sync_fn: Synchronous callable to execute
            timeout: Maximum seconds to wait
            operation_name: Name for error messages

        Raises:
            TimeoutError: If operation exceeds timeout
            Exception: Re-raised from the sync function
        """
        loop = asyncio.get_running_loop()
        try:
            return await asyncio.wait_for(
                loop.run_in_executor(None, sync_fn),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            logger.error(
                f"{operation_name} timeout ({timeout}s) for {self._imap_host}"
            )
            raise TimeoutError(
                f"{operation_name} : delai depasse ({timeout}s) "
                f"pour {self._imap_host}"
            )

    # ============================================================
    # Message Operations
    # ============================================================

    async def lire_en_tetes_suivi(
        self, limite: int, depuis: datetime,
    ) -> tuple[list[EmailMessageDTO], list[EmailMessageDTO], bool]:
        def lire() -> tuple[list[EmailMessageDTO], list[EmailMessageDTO], bool]:
            with self._connect_mailbox(initial_folder=None) as boite:
                dossiers = self._dossiers_selectionnables(boite)
                dossier_envoyes = self._selection_dossier_special(dossiers, "SENT")
                dossier_archives = self._selection_dossier_special(dossiers, "ARCHIVE")
                recus: list[EmailMessageDTO] = []
                envoyes: list[EmailMessageDTO] = []
                incomplet = dossier_envoyes is None
                for nom, destination in (("INBOX", recus), (dossier_archives, recus), (dossier_envoyes, envoyes)):
                    if nom is None:
                        continue
                    boite.folder.set(nom, readonly=True)
                    messages = list(boite.fetch(
                        AND(date_gte=depuis.date()), reverse=True, limit=limite + 1,
                        mark_seen=False, headers_only=True, bulk=True,
                    ))
                    incomplet = incomplet or len(messages) > limite
                    for message in messages[:limite]:
                        dto = self._imap_to_dto(message, folder=nom)
                        dto.ajouter_entetes_de_suivi(message.headers)
                        destination.append(dto)
                return recus, envoyes, incomplet

        resultat: tuple[list[EmailMessageDTO], list[EmailMessageDTO], bool] = await self._run_imap_operation(
            lire, operation_name="IMAP lire le courrier en attente",
        )
        return resultat

    async def entetes_du_message(self, message_id: str) -> EmailMessageDTO:
        dossier, uid = self._dossier_et_uid(message_id)

        def lire() -> EmailMessageDTO:
            with self._connect_mailbox(initial_folder=None) as boite:
                boite.folder.set(dossier, readonly=True)
                for message in boite.fetch(AND(uid=uid), mark_seen=False, headers_only=True):
                    dto = self._imap_to_dto(message, folder=dossier)
                    dto.ajouter_entetes_de_suivi(message.headers)
                    return dto
                raise ValueError(f"Message {message_id} not found")

        resultat: EmailMessageDTO = await self._run_imap_operation(lire, operation_name="IMAP lire les en-têtes")
        return resultat

    async def messages_apres_envoi(
        self, *, message_rfc: str | None, fil: str | None, correspondants: list[str], depuis: datetime,
    ) -> list[EmailMessageDTO]:
        identifiant = message_rfc.strip() if message_rfc else None

        def lire() -> list[EmailMessageDTO]:
            trouves: dict[str, EmailMessageDTO] = {}
            with self._connect_mailbox(initial_folder=None) as boite:
                dossiers = self._dossiers_selectionnables(boite)
                sorties = {self._selection_dossier_special(dossiers, rubrique) for rubrique in ("SENT", "DRAFT")}
                archives = self._selection_dossier_special(dossiers, "ARCHIVE")
                # La réception d'abord ; une règle peut avoir rangé la réponse ailleurs,
                # les indésirables compris. Vingt-cinq dossiers bornent la lecture.
                ordre = sorted(
                    (nom for nom in dossiers if nom not in sorties),
                    key=lambda nom: (nom != "INBOX", nom != archives, nom),
                )[:25]
                for nom in ordre:
                    recherches: list[Any] = []
                    if identifiant:
                        recherches.append(AND(
                            OR(header=[H("In-Reply-To", identifiant), H("References", identifiant)]),
                            date_gte=depuis.date(),
                        ))
                    if nom in ("INBOX", archives):
                        if identifiant:
                            # Un serveur qui refuse un mail cite l'original dans le corps de son avis.
                            recherches.append(AND(from_="mailer-daemon", text=identifiant, date_gte=depuis.date()))
                        if correspondants:
                            emetteurs = correspondants[:10]
                            de = OR(from_=emetteurs) if len(emetteurs) > 1 else AND(from_=emetteurs[0])
                            recherches.append(AND(de, date_gte=depuis.date()))
                    if not recherches:
                        continue
                    boite.folder.set(nom, readonly=True)
                    for rang, critere in enumerate(recherches):
                        for message in boite.fetch(
                            critere, reverse=True, limit=20, mark_seen=False, headers_only=True, bulk=True,
                        ):
                            dto = self._imap_to_dto(message, folder=nom)
                            if dto.id in trouves:
                                continue
                            dto.ajouter_entetes_de_suivi(message.headers)
                            if identifiant and rang == 1 and nom in ("INBOX", archives):
                                # Trouvé par le corps : l'avis parle bien de ce mail, même sans en-tête de réponse.
                                dto.references = f"{dto.references or ''} {identifiant}".strip()
                            trouves[dto.id] = dto
            return list(trouves.values())

        resultat: list[EmailMessageDTO] = await self._run_imap_operation(
            lire, operation_name="IMAP chercher une réponse",
        )
        return resultat

    async def list_messages(
        self,
        folder: str | None = None,
        max_results: int = 50,
        page_token: str | None = None,
        query: str | None = None,
        unread_only: bool = False,
        flagged_only: bool = False,
    ) -> tuple[list[EmailMessageDTO], str | None]:
        """List messages from IMAP folder with timeout and error handling.

        BUG-122 rouvert : `flagged_only` filtre par le flag \\Flagged
        (« Favoris » n'est pas un dossier IMAP - la résolution de dossier
        échouait et retombait silencieusement sur l'INBOX non filtrée).
        """
        folder_name = folder or "INBOX"

        # Calculate offset from page token
        offset = int(page_token) if page_token else 0
        if offset < 0 or max_results < 1:
            raise ValueError("Page IMAP invalide : utilise une taille positive et un décalage positif.")
        max_results = min(max_results, 250)
        charset = "UTF-8" if query and not query.isascii() else "US-ASCII"

        def _sync_fetch():
            with self._connect_mailbox(
                initial_folder=folder_name,
                timeout=IMAP_CONNECT_TIMEOUT,
            ) as mailbox:
                # Build search criteria (cycle 6 : filtres combinés)
                criteria = self._criteres(unread_only, query, flagged_only)

                # imap_tools fait UID SEARCH puis inverse les UID côté client.
                # La tranche est appliquée AVANT FETCH : aucune relecture des
                # pages précédentes. Un seul FETCH groupé, uniquement les
                # en-têtes, UID, FLAGS, RFC822.SIZE et INTERNALDATE (jamais corps/pièces).
                try:
                    all_msgs = list(mailbox.fetch(
                        criteria, charset=charset, reverse=True,
                        limit=slice(offset, offset + max_results + 1),
                        mark_seen=False, headers_only=True, bulk=True,
                    ))
                except (MailboxUidsError, IMAP4.error) as exc:
                    if charset == "US-ASCII" or isinstance(exc, IMAP4.abort):
                        raise
                    raise ErreurPourEcran(
                        "La recherche avec des accents a échoué sur ce serveur IMAP. "
                        "Essaie un terme sans accent ou affiche les messages récents."
                    ) from None
                if not all_msgs and not offset and (elargis := self._criteres_elargis(unread_only, query, flagged_only)) is not None:
                    # « Relance la mairie » : son nom n'est ni dans l'objet ni dans le texte.
                    with contextlib.suppress(MailboxUidsError, IMAP4.error):
                        all_msgs = list(mailbox.fetch(
                            elargis, charset=charset, reverse=True, limit=slice(0, max_results + 1),
                            mark_seen=False, headers_only=True, bulk=True,
                        ))
                paginated = all_msgs[:max_results]

                result = []
                for msg in paginated:
                    result.append(self._imap_to_dto(msg, folder=folder_name))

                # Calculate next page token
                next_token = None
                if len(all_msgs) > max_results:
                    next_token = str(offset + max_results)

                return result, next_token

        return await self._run_imap_operation(
            _sync_fetch,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP list_messages",
        )

    # BUG-122 : les rubriques utilisent le LIST IMAP, comme les écritures.
    _ARCHIVES = (r"\archive", ("archive", "archives", "archivados", "archiv", "archivio"))
    _DOSSIERS_SPECIAUX = {
        "SENT": (r"\sent", (
            "sent", "sent items", "sent mail", "sent messages", "envoyés",
            "éléments envoyés", "messages envoyés", "gesendet", "gesendete elemente",
            "enviados", "elementos enviados", "itens enviados", "mensagens enviadas",
        )),
        "DRAFT": (r"\drafts", ("draft", "drafts", "brouillon", "brouillons")),
        "TRASH": (r"\trash", ("trash", "deleted items", "deleted messages", "corbeille")),
        "SPAM": (r"\junk", ("junk", "junk email", "junk e-mail", "spam", "pourriel", "indésirable", "indésirables")),
    }

    @staticmethod
    def _segments_dossier(info: FolderInfo) -> list[str]:
        delim = getattr(info, "delim", None)
        return info.name.split(delim) if delim and delim.upper() != "NIL" else [info.name]

    @staticmethod
    def _dossiers_selectionnables(mailbox: MailBox) -> dict[str, FolderInfo]:
        dossiers: dict[str, FolderInfo] = {}
        for info in mailbox.folder.list():
            flags = {flag.casefold() for flag in getattr(info, "flags", ()) or ()}
            if not flags.intersection({r"\noselect", r"\nonexistent"}):
                cle = "INBOX" if info.name.upper() == "INBOX" else info.name
                dossiers.setdefault(cle, info)
        return dossiers

    @classmethod
    def _selection_dossier_special(cls, infos: dict[str, FolderInfo], rubrique: str) -> str | None:
        flag, noms = cls._ARCHIVES if rubrique == "ARCHIVE" else cls._DOSSIERS_SPECIAUX[rubrique]
        for info in infos.values():
            if any(f.casefold() == flag for f in getattr(info, "flags", ()) or ()):
                return info.name
        # Sans attribut du serveur, les noms usuels valent à la racine ou
        # sous les espaces INBOX d'OVH. Un homonyme chez un client reste personnel.
        for info in infos.values():
            *parents, nom = (segment.casefold() for segment in cls._segments_dossier(info))
            if nom in noms and (
                all(parent == "inbox" for parent in parents) or parents in (["[gmail]"], ["[google mail]"])
            ):
                return info.name
        return None

    async def resolve_folder_for_label(self, label: str) -> str | None:
        """Résoudre une rubrique ou vérifier un chemin personnel issu du LIST IMAP."""
        label = label or ""
        chemin = label.removeprefix(PREFIXE_DOSSIER_IMAP)
        rubrique = label.upper()
        if rubrique == "DRAFTS":
            rubrique = "DRAFT"
        personnel = chemin != label
        if not personnel and rubrique not in self._DOSSIERS_SPECIAUX:
            return None

        def _sync() -> str | None:
            with self._connect_mailbox(timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                infos = self._dossiers_selectionnables(mailbox)
                if personnel:
                    info = infos.get(chemin)
                    return info.name if info is not None else None
                return self._selection_dossier_special(infos, rubrique)

        folder_name: str | None = await self._run_imap_operation(
            _sync,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP resolve_folder",
        )
        return folder_name

    async def get_message(
        self,
        message_id: str,
        include_body: bool = True,
        include_attachments: bool = False,
    ) -> EmailMessageDTO:
        """Get a single message from IMAP with timeout."""

        dossier, uid = self._dossier_et_uid(message_id)

        def _sync_fetch():
            with self._connect_mailbox(initial_folder=dossier, timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                # Search by UID, dans le dossier du message
                for msg in mailbox.fetch(AND(uid=uid), mark_seen=False):
                    return self._imap_to_dto(msg, include_attachments=include_attachments, folder=dossier)
                raise ValueError(f"Message {message_id} not found")

        return await self._run_imap_operation(
            _sync_fetch,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP get_message",
        )

    async def lire_des_messages(self, identifiants: Sequence[str]) -> dict[str, EmailMessageDTO]:
        """Le contenu de quelques messages déjà listés : une connexion, aucune nouvelle recherche."""
        par_dossier: dict[str, list[str]] = {}
        for identifiant in identifiants:
            dossier, uid = self._dossier_et_uid(identifiant)
            par_dossier.setdefault(dossier, []).append(uid)

        def lire() -> dict[str, EmailMessageDTO]:
            lus: dict[str, EmailMessageDTO] = {}
            for dossier, uids in par_dossier.items():
                with self._connect_mailbox(initial_folder=dossier, timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                    for brut in mailbox._fetch_by_one(uids, "(BODY.PEEK[] UID FLAGS RFC822.SIZE)"):
                        dto = self._imap_to_dto(mailbox.email_message_class(brut), folder=dossier)
                        lus[dto.id] = dto
            return lus

        lus: dict[str, EmailMessageDTO] = await self._run_imap_operation(
            lire, timeout=IMAP_OPERATION_TIMEOUT, operation_name="IMAP lire_des_messages")
        return lus

    async def send_message(self, request: SendEmailRequest) -> str:
        """Send an email via SMTP."""
        # Create message
        if request.is_html and request.attachments:
            msg = MIMEMultipart("mixed")
            contenu = MIMEMultipart("alternative")
            contenu.attach(MIMEText(request.body, "html", "utf-8"))
            msg.attach(contenu)
        elif request.is_html:
            msg = MIMEMultipart("alternative")
            msg.attach(MIMEText(request.body, "html", "utf-8"))
        else:
            msg = MIMEMultipart()
            msg.attach(MIMEText(request.body, "plain", "utf-8"))

        msg["From"] = self._email
        msg["To"] = ", ".join(request.to)
        msg["Subject"] = request.subject
        msg["Date"] = formatdate(localtime=True)
        # Un domaine explicite évite la résolution DNS et la divulgation du
        # nom du poste par le domaine par défaut de make_msgid().
        domain = self._email.rpartition("@")[2].strip().lower()
        try:
            domain = domain.encode("idna").decode("ascii")
        except UnicodeError:
            domain = ""
        if not re.fullmatch(r"[a-z0-9]+(?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9]+(?:[a-z0-9-]*[a-z0-9])?)*", domain):
            domain = "localhost"
        msg["Message-ID"] = make_msgid(domain=domain)
        from app.services.marquage_ia import entete_ia
        marquage = entete_ia(request.ai_provenance)
        if marquage:
            msg['X-Therese-IA'] = marquage

        if request.cc:
            msg["Cc"] = ", ".join(request.cc)

        if request.in_reply_to:
            msg["In-Reply-To"] = request.in_reply_to
        if request.references:
            msg["References"] = request.references

        # Add attachments
        for filename, content, content_type in request.attachments:
            part = MIMEBase(*content_type.split("/", 1))
            part.set_payload(content)
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", "attachment", filename=filename)
            msg.attach(part)

        # Send via SMTP
        all_recipients = request.to + request.cc + request.bcc

        # Mêmes options de sécurité que test_connection : sans `use_tls`
        # explicite, un compte configuré en SSL direct (port 465, STARTTLS
        # décoché) passait le TEST mais l'ENVOI partait en clair et expirait
        # (retour Dr_logic-3D, 05/07/2026).
        try:
            reponse_smtp = await aiosmtplib.send(
                msg,
                hostname=self._smtp_host,
                port=self._smtp_port,
                username=self.identifiant,
                password=self._password,
                use_tls=not self._smtp_use_tls,
                start_tls=self._smtp_use_tls,
                timeout=IMAP_OPERATION_TIMEOUT,
                recipients=all_recipients,
            )
        except asyncio.TimeoutError:
            hint = _smtp_security_hint(self._smtp_port, self._smtp_use_tls)
            raise RuntimeError(
                f"SMTP : délai dépassé ({IMAP_OPERATION_TIMEOUT}s) pendant l'envoi. "
                + (hint or "Vérifie la connexion et la configuration du serveur SMTP.")
            ) from None
        except aiosmtplib.errors.SMTPException as e:
            if request.attachments and isinstance(e, aiosmtplib.errors.SMTPResponseException) and (
                (e.code == 552 and "5.2.2" not in e.message)
                or e.message.startswith(("5.2.3", "5.3.4"))
            ):
                raise LimiteTailleCourriel from e
            raise RuntimeError(
                _humanize_smtp_error(e, self._smtp_port, self._smtp_use_tls)
            ) from e

        # B-525 (05/09/2026) : SMTP n'archive rien. Sans append dans le dossier
        # Envoyés, le message n'existait nulle part côté serveur : l'onglet
        # Envoyé de THÉRÈSE et le téléphone ne le voyaient jamais. L'UID du
        # serveur (UIDPLUS) remplace l'identifiant de synthèse quand il existe.
        identifiant: str | None = None

        async def ranger() -> str | None:
            dossier = await self.resolve_folder_for_label("SENT")
            if not dossier:
                logger.warning("Dossier Envoyés introuvable : message envoyé mais non archivé")
                return None

            def _sync_append() -> Any:
                with self._connect_mailbox(timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                    return mailbox.append(
                        msg.as_bytes(), dossier, dt=datetime.now(UTC), flag_set=[MailMessageFlags.SEEN]
                    )

            resultat = await self._run_imap_operation(
                _sync_append, timeout=IMAP_OPERATION_TIMEOUT, operation_name="IMAP append Envoyés"
            )
            uid = self._uid_appendu(resultat)
            return self._identifiant(dossier, uid) if uid is not None else None

        try:
            identifiant = await asyncio.wait_for(ranger(), timeout=DELAI_DU_RANGEMENT_S)
        except Exception as e:
            logger.warning("Copie dans Envoyés impossible (message envoyé) : %s", e)

        recu = identifiant or f"sent_{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
        # Si au moins une adresse est acceptée, SMTP ne lève pas d'exception.
        # La copie dans Envoyés est due même en cas de refus partiel.
        refus = reponse_smtp[0] if isinstance(reponse_smtp, tuple) else None
        if isinstance(refus, dict) and (refusees := tuple(a for a in all_recipients if a in refus)):
            partiel = EnvoiPartiel(recu)
            partiel.refusees = refusees
            return partiel
        return recu

    def _message_du_brouillon(self, request: SendEmailRequest) -> MIMEMultipart:
        """MIME d'un brouillon, identique qu'on le crée ou qu'on le remplace."""
        if request.is_html and request.attachments:
            msg = MIMEMultipart("mixed")
            contenu = MIMEMultipart("alternative")
            contenu.attach(MIMEText(request.body, "html", "utf-8"))
            msg.attach(contenu)
        elif request.is_html:
            msg = MIMEMultipart("alternative")
            msg.attach(MIMEText(request.body, "html", "utf-8"))
        else:
            msg = MIMEMultipart()
            msg.attach(MIMEText(request.body, "plain", "utf-8"))

        msg["From"] = self._email
        msg["To"] = ", ".join(request.to)
        msg["Subject"] = request.subject
        from app.services.marquage_ia import entete_ia
        marquage = entete_ia(request.ai_provenance)
        if marquage:
            msg['X-Therese-IA'] = marquage

        if request.cc:
            msg["Cc"] = ", ".join(request.cc)

        if request.bcc:
            msg["Bcc"] = ", ".join(request.bcc)
        if request.in_reply_to:
            msg["In-Reply-To"] = request.in_reply_to
        if request.references:
            msg["References"] = request.references
        for filename, content, content_type in request.attachments:
            part = MIMEBase(*content_type.split("/", 1))
            part.set_payload(content)
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", "attachment", filename=filename)
            msg.attach(part)

        return msg

    @staticmethod
    def _dossier_brouillons(mailbox: MailBox) -> str:
        """Nom du dossier Brouillons du serveur, « Drafts » à défaut."""
        return ImapSmtpProvider._dossier_special(mailbox, "DRAFT", "Drafts")

    @staticmethod
    def _dossier_corbeille(mailbox: MailBox) -> str:
        """Nom du dossier Corbeille du serveur, « Trash » à défaut."""
        return ImapSmtpProvider._dossier_special(mailbox, "TRASH", "Trash")

    @classmethod
    def _dossier_special(cls, mailbox: MailBox, label: str, defaut: str) -> str:
        """B-502 : employer la même résolution que les rubriques en lecture."""
        return cls._selection_dossier_special(cls._dossiers_selectionnables(mailbox), label) or defaut

    @staticmethod
    def _uid_appendu(resultat: object) -> str | None:
        """UID rendu par un serveur UIDPLUS (RFC 4315), sinon None.

        B-060 : sans cet identifiant, un brouillon appendu ne peut plus être
        retrouvé pour être remplacé, et chaque correction en laisserait un de
        plus. L'ancien identifiant de synthèse (`draft_<horodatage>`) ne
        désignait rien sur le serveur.
        """
        try:
            donnees = resultat[1]  # type: ignore[index]
        except (IndexError, KeyError, TypeError):
            return None
        for element in donnees or []:
            texte = (
                element.decode("utf-8", "replace")
                if isinstance(element, bytes)
                else str(element)
            )
            trouve = re.search(r"APPENDUID\s+\d+\s+(\d+)", texte, re.IGNORECASE)
            if trouve:
                return trouve.group(1)
        return None

    async def create_draft(self, request: SendEmailRequest) -> str:
        """Create a draft in IMAP Drafts folder with timeout."""
        msg = self._message_du_brouillon(request)

        def _sync_create():
            with self._connect_mailbox(timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                resultat = mailbox.append(
                    msg.as_bytes(), self._dossier_brouillons(mailbox), dt=datetime.now(UTC)
                )

            # L'UID du serveur quand il le donne : c'est lui qui permettra de
            # REMPLACER ce brouillon plus tard plutôt que d'en empiler un autre.
            return self._uid_appendu(resultat) or (
                f"draft_{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
            )

        return await self._run_imap_operation(
            _sync_create,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP create_draft",
        )

    async def update_draft(self, draft_id: str, request: SendEmailRequest) -> str:
        """Replace an already saved IMAP draft (B-060).

        Un message IMAP ne se modifie pas sur place : on dépose la version
        corrigée PUIS on efface l'ancienne. Cet ordre est délibéré - si
        l'effacement échoue, il reste un doublon (le défaut d'avant), jamais
        un brouillon perdu.
        """
        if not draft_id.isdigit():
            # Identifiant de synthèse d'un serveur sans UIDPLUS : il ne
            # désigne aucun message. Le dire, plutôt que créer en silence un
            # second brouillon en laissant croire au remplacement.
            # `NotImplementedError` et non `RuntimeError` : la route la traduit
            # en 501, comme le refus de renommer un dossier IMAP (B-172). Un
            # 502 « Erreur IMAP » accuserait le serveur d'une panne qu'il n'a
            # pas - c'est une limite de ce qu'il sait faire, pas un incident.
            raise NotImplementedError(
                "Ton serveur IMAP n'a pas donné d'identifiant pour le brouillon "
                "précédent : THÉRÈSE ne peut pas le remplacer. Supprime-le "
                "depuis ta messagerie après avoir enregistré la correction."
            )

        msg = self._message_du_brouillon(request)

        def _sync_update() -> str:
            with self._connect_mailbox(timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                dossier = self._dossier_brouillons(mailbox)
                resultat = mailbox.append(msg.as_bytes(), dossier, dt=datetime.now(UTC))
                mailbox.folder.set(dossier)
                mailbox.delete([draft_id])

            return self._uid_appendu(resultat) or (
                f"draft_{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
            )

        identifiant: str = await self._run_imap_operation(
            _sync_update,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP update_draft",
        )
        return identifiant

    async def modify_message(
        self,
        message_id: str,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
        mark_read: bool | None = None,
        mark_starred: bool | None = None,
    ) -> EmailMessageDTO:
        """Modify message flags in IMAP with timeout."""

        dossier, uid = self._dossier_et_uid(message_id)

        def _sync_modify():
            with self._connect_mailbox(initial_folder=dossier, timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                if mark_read is True:
                    mailbox.flag([uid], {r"\Seen"}, True)
                elif mark_read is False:
                    mailbox.flag([uid], {r"\Seen"}, False)

                if mark_starred is True:
                    mailbox.flag([uid], {r"\Flagged"}, True)
                elif mark_starred is False:
                    mailbox.flag([uid], {r"\Flagged"}, False)

                # Fetch updated message
                for msg in mailbox.fetch(AND(uid=uid), mark_seen=False):
                    return self._imap_to_dto(msg, folder=dossier)

                raise ValueError(f"Message {message_id} not found")

        return await self._run_imap_operation(
            _sync_modify,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP modify_message",
        )

    async def delete_message(self, message_id: str, permanent: bool = False) -> None:
        """Delete a message from IMAP with timeout."""

        dossier, uid = self._dossier_et_uid(message_id)

        def _sync_delete():
            with self._connect_mailbox(initial_folder=dossier, timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                if permanent:
                    mailbox.delete([uid])
                else:
                    # Move to Trash
                    trash_folder = self._dossier_corbeille(mailbox)  # B-502
                    mailbox.move([uid], trash_folder)

        await self._run_imap_operation(
            _sync_delete,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP delete_message",
        )

    async def archive_message(self, message_id: str) -> str:
        """0.90, lot 4 : Archiver. Le message part dans le dossier d'archives
        du serveur ; rend le nom de ce dossier. Sans dossier d'archives,
        `DossierArchivesAbsent` : rien n'est déplacé."""

        dossier, uid = self._dossier_et_uid(message_id)

        def _sync_archive() -> str:
            with self._connect_mailbox(initial_folder=dossier, timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                archives = self._selection_dossier_special(self._dossiers_selectionnables(mailbox), "ARCHIVE")
                if archives is None:
                    raise DossierArchivesAbsent(
                        "Ce compte n'a pas de dossier d'archives. Crée un dossier « Archives » "
                        "dans ta messagerie, puis réessaie : le message reste dans la boîte de réception."
                    )
                if archives != dossier:
                    mailbox.move([uid], archives)
                return archives

        resultat: str = await self._run_imap_operation(
            _sync_archive,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP archive_message",
        )
        return resultat

    @staticmethod
    def _uid_apres_copie(resultat: Any) -> str | None:
        """Le nouvel UID annoncé par `[COPYUID validité source destination]`,
        ou None si la réponse ne le porte pas (ou porte plusieurs UID)."""
        try:
            reponse_copie = resultat[0]
            lignes = reponse_copie[1] if isinstance(reponse_copie, tuple) else reponse_copie
        except (TypeError, IndexError, KeyError):
            return None
        for ligne in lignes or []:
            texte = ligne.decode("utf-8", "replace") if isinstance(ligne, bytes) else str(ligne)
            m = re.search(r"COPYUID\s+\d+\s+[\d:,]+\s+(\d+)(?![\d:,])", texte)
            if m:
                return m.group(1)
        return None

    async def move_message(self, message_id: str, destination_folder: str) -> EmailMessageDTO:
        """Move a message to another folder in IMAP with timeout."""

        dossier, uid = self._dossier_et_uid(message_id)

        def _sync_move() -> EmailMessageDTO:
            with self._connect_mailbox(initial_folder=dossier, timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                # Cycle 6 : l'UID est réattribué dans la destination ; on lit le
                # message dans son dossier d'origine, puis on le déplace.
                dto = None
                for msg in mailbox.fetch(AND(uid=uid), mark_seen=False):
                    dto = self._imap_to_dto(msg, folder=destination_folder)
                    break
                if dto is None:
                    raise ValueError(f"Message {message_id} not found")
                resultat = mailbox.move([uid], destination_folder)
                # Revue Grok 0.70.0 : l'UID est réattribué dans la destination ;
                # le serveur le dit dans COPYUID (RFC 4315). Sans cette réponse,
                # l'ancien UID reste le seul repère connu.
                dto.id = self._identifiant(destination_folder, self._uid_apres_copie(resultat) or uid)
                dto.labels = [destination_folder]
                return dto

        return await self._run_imap_operation(
            _sync_move,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP move_message",
        )

    # ============================================================
    # Folder Operations
    # ============================================================

    async def list_folders(self) -> list[EmailFolderDTO]:
        """List all IMAP folders with timeout."""

        def _sync_list() -> list[EmailFolderDTO]:
            folders = []
            with self._connect_mailbox(timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                infos = self._dossiers_selectionnables(mailbox)
                systeme: dict[str, list[str]] = {}
                if reception := infos.get("INBOX"):
                    systeme[reception.name] = ["INBOX"]
                for rubrique in self._DOSSIERS_SPECIAUX:
                    if dossier := self._selection_dossier_special(infos, rubrique):
                        systeme.setdefault(dossier, []).append(rubrique)
                feuilles = {info.name: self._segments_dossier(info)[-1] for info in infos.values()}
                frequences = Counter(nom.casefold() for nom in feuilles.values())
                for info in infos.values():
                    rubriques = systeme.get(info.name, [])
                    nom = feuilles[info.name]
                    if not rubriques and frequences[nom.casefold()] > 1:
                        nom = info.name
                    try:
                        status = mailbox.folder.status(info.name)
                    except Exception as e:
                        logger.debug("Compteurs du dossier IMAP indisponibles : %s", e)
                        status = {}
                    folders.append(EmailFolderDTO(
                        id=info.name,
                        name=nom,
                        type="system" if rubriques else "user",
                        message_count=status.get("MESSAGES", 0),
                        unread_count=status.get("UNSEEN", 0),
                        path=info.name,
                        delimiter=info.delim,
                        system_labels=tuple(rubriques),
                    ))
            return folders

        return await self._run_imap_operation(
            _sync_list,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP list_folders",
        )

    async def create_folder(self, name: str, parent: str | None = None) -> EmailFolderDTO:
        """Create a new IMAP folder with timeout."""

        def _sync_create():
            with self._connect_mailbox(timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                folder_name = f"{parent}/{name}" if parent else name
                mailbox.folder.create(folder_name)

                return EmailFolderDTO(
                    id=folder_name,
                    name=name,
                    type="user",
                    path=folder_name,
                )

        return await self._run_imap_operation(
            _sync_create,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP create_folder",
        )

    async def delete_folder(self, folder_id: str) -> None:
        """Delete an IMAP folder with timeout."""

        def _sync_delete():
            with self._connect_mailbox(timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                mailbox.folder.delete(folder_id)

        await self._run_imap_operation(
            _sync_delete,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP delete_folder",
        )

    # ============================================================
    # Attachment Operations
    # ============================================================

    async def get_attachment(
        self,
        message_id: str,
        attachment_id: str,
    ) -> EmailAttachmentDTO:
        """Get attachment content from IMAP message with timeout."""

        dossier, uid = self._dossier_et_uid(message_id)

        def _sync_fetch():
            with self._connect_mailbox(initial_folder=dossier, timeout=IMAP_CONNECT_TIMEOUT) as mailbox:
                for msg in mailbox.fetch(AND(uid=uid), mark_seen=False):
                    for idx, att in enumerate(_pieces_du_courriel(msg)):
                        if str(idx) == attachment_id:
                            return EmailAttachmentDTO(
                                filename=_nom_piece_imap(att),
                                content_type=att.content_type,
                                size=len(att.payload),
                                content=att.payload,
                                attachment_id=str(idx),
                            )
                raise ValueError(f"Attachment {attachment_id} not found")

        return await self._run_imap_operation(
            _sync_fetch,
            timeout=IMAP_OPERATION_TIMEOUT,
            operation_name="IMAP get_attachment",
        )

    # ============================================================
    # Account Operations
    # ============================================================

    async def get_profile(self) -> dict[str, str]:
        """Get account profile (email address)."""
        return {
            "email": self._email,
            "provider": "imap",
            "imap_host": self._imap_host,
            "smtp_host": self._smtp_host,
        }

    async def test_connection(self) -> bool:
        """Respecte le contrat commun des fournisseurs de messagerie."""
        return bool((await self.test_connection_details())["success"])

    def _autre_identifiant(self) -> str | None:
        """La Poste : l'aide officielle donne « prenom.nom » pour identifiant sur
        une page, l'adresse sur une autre. On essaie l'adresse, puis le nom seul."""
        nom, _, domaine = self._email.partition("@")
        return nom if domaine.lower() == "laposte.net" and self.identifiant == self._email else None

    async def test_connection_details(self) -> dict:
        """Essaie l'envoi et la réception, avec délai ; garde l'identifiant qui passe."""
        verdict = await self._essayer_la_connexion()
        if verdict["refus"] and (autre := self._autre_identifiant()):
            self.identifiant = autre
            second = await self._essayer_la_connexion()
            if second["success"]:
                verdict = second
            else:
                self.identifiant = self._email
        if verdict.pop("refus") and (
            aide := next((a for domaine, a in _AIDE_APRES_UN_REFUS.items() if self._imap_host.endswith(domaine)), None)
        ):
            verdict["message"] += " " + aide
        return verdict

    async def _essayer_la_connexion(self) -> dict[str, Any]:
        """Test IMAP and SMTP connections with timeout."""

        # Test IMAP - uses the same _connect_mailbox as all other operations
        def _sync_test_imap():
            try:
                with self._connect_mailbox(timeout=IMAP_CONNECT_TIMEOUT) as _mailbox:
                    return {"ok": True, "message": "IMAP OK"}
            except Exception as e:
                logger.error(f"IMAP connection test failed: {e}")
                return {"ok": False, "message": _humanize_imap_error(e), "refus": _refus_d_identifiants(e)}

        loop = asyncio.get_running_loop()
        try:
            imap_result = await asyncio.wait_for(
                loop.run_in_executor(None, _sync_test_imap),
                timeout=IMAP_CONNECT_TIMEOUT + 5,
            )
        except asyncio.TimeoutError:
            imap_result = {
                "ok": False,
                "message": f"IMAP : delai de connexion depasse ({IMAP_CONNECT_TIMEOUT}s)",
            }

        # Test SMTP
        try:
            smtp = aiosmtplib.SMTP(
                hostname=self._smtp_host,
                port=self._smtp_port,
                use_tls=not self._smtp_use_tls,
                start_tls=self._smtp_use_tls,
                timeout=IMAP_CONNECT_TIMEOUT,
            )
            await asyncio.wait_for(smtp.connect(), timeout=IMAP_CONNECT_TIMEOUT)
            await smtp.login(self.identifiant, self._password)
            await smtp.quit()
            smtp_result = {"ok": True, "message": "SMTP OK"}
        except asyncio.TimeoutError:
            # Un timeout muet cache le plus souvent une inversion port/mode
            # de sécurité (465 = SSL direct, 587 = STARTTLS) : le dire.
            hint = _smtp_security_hint(self._smtp_port, self._smtp_use_tls)
            smtp_result = {
                "ok": False,
                "message": (
                    f"SMTP : délai de connexion dépassé ({IMAP_CONNECT_TIMEOUT}s). "
                    + (hint or "Vérifie l'adresse du serveur, le port et le mode de sécurité.")
                ),
            }
        except Exception as e:
            logger.error(f"SMTP connection test failed: {e}")
            smtp_result = {
                "ok": False,
                "message": _humanize_smtp_error(e, self._smtp_port, self._smtp_use_tls),
                "refus": _refus_d_identifiants(e),
            }

        success = imap_result["ok"] and smtp_result["ok"]
        if success:
            message = "Connexion IMAP et SMTP réussie"
        else:
            parts = []
            if not imap_result["ok"]:
                parts.append(imap_result["message"])
            if not smtp_result["ok"]:
                parts.append(smtp_result["message"])
            message = " | ".join(parts)

        return {
            "success": success,
            "imap_ok": imap_result["ok"],
            "smtp_ok": smtp_result["ok"],
            "message": message,
            "refus": bool(imap_result.get("refus") or smtp_result.get("refus")),
        }

    # ============================================================
    # Private Helpers
    # ============================================================

    def _imap_to_dto(self, msg: MailMessage, include_attachments: bool = False, folder: str = "INBOX") -> EmailMessageDTO:
        """Convert imap-tools MailMessage to EmailMessageDTO."""
        from email.utils import getaddresses

        # Parseur RFC : noms contenant une virgule et Reply-To multiples.
        valeurs = getattr(msg, "headers", {}).get("reply-to", ())
        if isinstance(valeurs, str):
            valeurs = [valeurs]
        reply_to = [adresse for _, adresse in getaddresses(valeurs) if adresse]
        attachments = [
            EmailAttachmentDTO(
                filename=_nom_piece_imap(att),
                content_type=att.content_type,
                size=len(att.payload),
                content=att.payload if include_attachments else None,
                attachment_id=str(idx),
            )
            for idx, att in enumerate(_pieces_du_courriel(msg))
        ]

        return EmailMessageDTO(
            id=self._identifiant(folder, msg.uid or ""),
            subject=_objet_du_message(msg),
            snippet=msg.text[:200] if msg.text else None,
            from_email=msg.from_,
            reply_to_emails=reply_to,
            from_name=_nom_de_l_expediteur(msg),
            to_emails=list(msg.to),
            cc_emails=list(msg.cc),
            date=msg.date,
            is_read=r"\Seen" in msg.flags,
            is_starred=r"\Flagged" in msg.flags,
            body_plain=msg.text,
            # Défense en profondeur : sanitisé aussi ici (cf gmail_service.py
            # format_message_for_storage, même politique nh3).
            body_html=sanitize_html(msg.html) if msg.html else msg.html,
            has_attachments=bool(attachments),
            attachment_count=len(attachments),
            attachments=attachments,
            labels=[],  # IMAP uses folders, not labels
            size_bytes=0,  # Not easily available in imap-tools
        )
