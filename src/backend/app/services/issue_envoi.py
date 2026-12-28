"""Un envoi qui casse : le mail est-il parti ou non ?

La réponse se lit dans ce que le serveur a répondu, jamais dans les mots de l'erreur. « Connection reset by peer », reçu après la remise,
s'annonçait « Impossible de se connecter au serveur d'envoi » : le mail était chez le client, la personne le renvoyait, il arrivait deux fois.
À l'inverse, un refus net de Google se disait « peut-être parti » (relecture des pannes, 28/12/2026).
"""
from __future__ import annotations

from typing import Any

import aiosmtplib
import httpx
from fastapi import HTTPException

RIEN = "Rien n'a été envoyé."
SANS_CONNEXION = ("Le mail n'est pas parti : ton serveur d'envoi ne répond pas. Vérifie ta connexion internet, "
                  f"puis réessaie. {RIEN}")
#: Le compte ne s'ouvre pas : l'envoi n'a pas commencé.
COMPTE_FERME = f"Le mail n'est pas parti : ton compte de messagerie ne s'ouvre pas. Reconnecte-le dans Mail, puis redemande le mail. {RIEN}"
AVANT_L_ENVOI = f"Le mail n'est pas parti : il n'a pas pu être préparé. Redemande-le. {RIEN}"

_JAMAIS_ARRIVE = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol)
_REFUS = {
    400: "Google a refusé le message. Vérifie l'adresse du destinataire",
    401: "Google demande de reconnecter ton compte. Fais-le dans Mail, puis redemande le mail",
    403: "Google refuse cet envoi à ton compte. Reconnecte-le dans Mail en acceptant l'envoi de mails, puis redemande le mail",
    413: "il est trop lourd pour ta messagerie. Retire une pièce ou allège-la",
    429: "Google limite tes envois pour le moment. Réessaie dans quelques minutes",
}


def _chaine(erreur: BaseException) -> list[BaseException]:
    """L'erreur, puis ce qui l'a fait naître. `raise … from None` cache la cause à l'écran, elle reste lisible ici."""
    suite: list[BaseException] = []
    actuelle: BaseException | None = erreur
    while actuelle is not None and actuelle not in suite:
        suite.append(actuelle)
        actuelle = actuelle.__cause__ or actuelle.__context__
    return suite


def code_rendu(erreur: BaseException) -> int | None:
    """Le code HTTP que le service distant a rendu, s'il en a rendu un."""
    for cause in _chaine(erreur):
        if isinstance(cause, HTTPException):
            return int(cause.status_code)
        if isinstance(cause, httpx.HTTPStatusError):
            return int(cause.response.status_code)
    return None


def _refus_smtp(cause: aiosmtplib.SMTPException) -> str | None:
    if isinstance(cause, aiosmtplib.SMTPRecipientsRefused):
        adresses = ", ".join(str(r.recipient) for r in cause.recipients)
        if cause.recipients and all(400 <= r.code < 500 for r in cause.recipients):
            # Une liste grise ou une boîte pleine : l'adresse est bonne, le serveur veut qu'on repasse.
            return (f"Le mail n'est pas parti : le serveur ne prend pas encore de mail pour {adresses}. L'adresse n'est pas en cause, "
                    f"réessaie dans quelques minutes. {RIEN}")
        return (f"Le mail n'est pas parti : le serveur d'envoi refuse l'adresse {adresses}. "
                f"Vérifie-la avec la personne. {RIEN}")
    if isinstance(cause, aiosmtplib.SMTPAuthenticationError):
        return ("Le mail n'est pas parti : ta messagerie refuse ton mot de passe. S'il a changé, reconnecte ton compte dans Mail "
                f"avec le nouveau. {RIEN}")
    if type(cause) is aiosmtplib.SMTPException or isinstance(cause, aiosmtplib.SMTPNotSupported):
        # La bibliothèque refuse d'elle-même, à la connexion : aucun message n'a été confié.
        return ("Le mail n'est pas parti : ton serveur d'envoi n'accepte pas cette connexion. Vérifie la sécurité et le port de ton compte "
                f"dans Mail. {RIEN}")
    if isinstance(cause, (aiosmtplib.SMTPConnectError, aiosmtplib.SMTPConnectTimeoutError)):
        return SANS_CONNEXION
    if not isinstance(cause, aiosmtplib.SMTPResponseException):
        return None
    motif = " ".join(str(cause.message).split())[:160]
    suite = ("Le serveur demande de réessayer plus tard." if 400 <= cause.code < 500
             else "Son contenu ou ton compte d'envoi est refusé : réessaie, ou vois avec ton fournisseur de messagerie.")
    return f"Le mail n'est pas parti : le serveur d'envoi l'a refusé ({cause.code} {motif}). {suite} {RIEN}"


def refus_certain(erreur: BaseException, fournisseur: str = "") -> str | None:
    """La phrase quand il est sûr que rien n'est parti ; None quand le doute demeure."""
    from app.services.microsoft_graph import ENVOI_INCONNU

    suite = _chaine(erreur)
    if any(isinstance(cause, _JAMAIS_ARRIVE) for cause in suite):
        return SANS_CONNEXION
    for cause in suite:
        if isinstance(cause, aiosmtplib.SMTPException):
            return _refus_smtp(cause)
        if not isinstance(cause, HTTPException):
            continue
        detail = str(cause.detail)
        if fournisseur == "microsoft":
            # Ses phrases sont les nôtres. Sans « statut inconnu », c'est le brouillon qui n'a pas pu s'écrire, avant tout envoi.
            return None if detail == ENVOI_INCONNU else f"Le mail n'est pas parti. {detail} {RIEN}"
        if cause.status_code < 500:
            return f"Le mail n'est pas parti : {_REFUS.get(cause.status_code, 'ta messagerie a refusé le message')}. {RIEN}"
        return None
    return None


def rendez_vous_refuse(erreur: BaseException) -> str | None:
    """Pourquoi un agenda distant n'a sûrement rien créé ; None quand il a pu créer sans le confirmer."""
    if any(isinstance(cause, _JAMAIS_ARRIVE) for cause in _chaine(erreur)):
        return "ton agenda ne répond pas. Vérifie ta connexion internet, puis redemande-le-moi."
    code = code_rendu(erreur) or 500
    if code in (401, 403):
        return "ton compte d’agenda demande d’être reconnecté. Fais-le dans Agenda, puis redemande-le-moi."
    if 400 <= code < 500 and code != 408:
        return "ton agenda a refusé ce rendez-vous. Vérifie la date et les invités, puis redemande-le-moi."
    return None


def compte_ferme(erreur: BaseException) -> str:
    """Le compte n'a pas pu s'ouvrir, avant tout envoi : pas d'internet, un service en panne, un mot de passe illisible."""
    suite = _chaine(erreur)
    if any(isinstance(cause, httpx.TransportError) for cause in suite):
        return SANS_CONNEXION
    panne = next((c for c in suite if isinstance(c, HTTPException) and c.status_code >= 500), None)
    return f"Le mail n'est pas parti. {panne.detail} {RIEN}" if panne else COMPTE_FERME


def doute(a_qui: str, fournisseur: Any = "") -> str:
    """Peut-être parti : où regarder avant de le renvoyer. Un serveur SMTP ne range rien : c'est THÉRÈSE qui dépose la copie, après l'accusé."""
    debut = f"Le serveur n’a pas confirmé l’envoi à {a_qui}. Le mail est peut-être parti"
    if fournisseur == "imap":
        return debut + (", sans forcément laisser de copie dans tes messages envoyés. "
                        "Vérifie avec la personne si elle l’a reçu avant de me le redemander.")
    return debut + " : vérifie dans tes messages envoyés avant de me le redemander."
