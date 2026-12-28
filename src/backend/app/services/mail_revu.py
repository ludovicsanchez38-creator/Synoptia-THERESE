"""Comparer le corps de deux cartes successives du même fil, avant tout envoi."""

from dataclasses import dataclass
from typing import Any

from . import reglements
from .email_response_generator import texte_de_courriel
from .html_sanitizer import texte_du_mail
from .tool_confirmations import cartes_soeurs, tour_du_fil


def precedent(fil: str) -> dict[str, Any] | None:
    cartes = cartes_soeurs(fil, tour_du_fil(fil) - 1)
    if len(cartes) != 1 or cartes[0][1] != "send_email":
        return None
    mail = cartes[0][2]
    return mail if simple(mail) else None


def simple(mail: dict[str, Any]) -> bool:
    adresse, compte = mail.get("to"), mail.get("_confirmation_destination")
    return (isinstance(adresse, str) and adresse.count("@") == 1
            and isinstance(compte, dict) and bool(compte.get("account_id"))
            and isinstance(mail.get("subject"), str) and bool(mail["subject"].strip())
            and isinstance(mail.get("body"), str) and bool(mail["body"].strip())
            and not any(mail.get(k) for k in ("piece_facturation", "joindre_pdf", "relance_facture", "portee_clients")))


def longueur(mail: dict[str, Any]) -> int:
    texte = mail["body"]
    return len((texte_du_mail(texte) if mail.get("is_html") else texte).strip())


@dataclass(frozen=True)
class Mesure:
    avant: int
    apres: int

    @property
    def cible(self) -> int:
        # Le banc du quotidien attend au moins 5 % de réduction.
        return self.avant * 95 // 100

    def bilan(self) -> str:
        return f"Le message compte {self.apres} caractères, contre {self.avant} avant."

    def consigne(self) -> str:
        return (f"{self.bilan()} Réécris uniquement le corps du mail en {self.cible} caractères au maximum, "
                "moins si demandé. Conserve les informations demandées, les montants, l’objet et les adresses. "
                "Propose une seule fois send_email.")


def comparer(ancien: dict[str, Any] | None, mail: dict[str, Any]) -> Mesure | None:
    if ancien is None or not simple(mail):
        return None
    if any(ancien.get(k) != mail.get(k) for k in ("to", "cc", "reply_to", "subject", "_confirmation_destination")):
        return None
    avant, apres = longueur(ancien), longueur(mail)
    return Mesure(avant, apres) if avant and apres else None


def _montants(texte: str) -> list[tuple[str, str]]:
    return [(m[1], m[2]) for m in reglements.MONTANTS.finditer(" ".join(texte.casefold().split()))]


def correction(mail: dict[str, Any], proposition: dict[str, Any], cible: int) -> str | None:
    """La reprise n’a le droit de remplacer que le texte brut de la proposition."""
    if proposition.get("is_html") or set(proposition) - {"to", "cc", "subject", "body", "is_html", "raccourcir"}:
        return None
    if any(proposition.get(k) != mail.get(k) for k in ("to", "cc", "subject")):
        return None
    contenu = proposition.get("body")
    if not isinstance(contenu, str):
        return None
    texte = texte_de_courriel(contenu)
    if not 0 < len(texte.strip()) <= cible or _montants(texte) != _montants(mail["body"]):
        return None
    return texte
