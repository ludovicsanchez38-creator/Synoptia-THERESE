"""Comparer le corps de deux cartes successives du même fil, avant tout envoi."""

import re
from dataclasses import dataclass
from typing import Any

from . import adresses_du_mail, reglements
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
    texte: str = mail["body"]
    return len((texte_du_mail(texte) if mail.get("is_html") else texte).strip())


@dataclass(frozen=True)
class Mesure:
    """Plus court, c'est moins de caractères qu'avant. La longueur voulue, la personne la dit au modèle et la voit sur la carte :
    compter ses « deux phrases » prenait la signature pour une phrase, et « ajoute une phrase » pour une limite."""

    avant: int
    apres: int

    @property
    def raccourci(self) -> bool:
        return self.apres < self.avant

    def bilan(self) -> str:
        return f"Le message compte {self.apres} caractères, contre {self.avant} avant."

    def consigne(self) -> str:
        return (f"{self.bilan()} Il n’est pas plus court. Réécris uniquement le corps du mail, plus court que {self.avant} caractères, "
                "à la longueur que la personne vient de demander. Conserve les informations demandées, les montants, l’objet et les adresses. "
                "Propose une seule fois send_email.")


def _objet(mail: dict[str, Any]) -> str:
    return re.sub(r"^re\s*:\s*", "Re: ", mail["subject"].strip(), flags=re.IGNORECASE)


def comparer(ancien: dict[str, Any] | None, mail: dict[str, Any]) -> Mesure | None:
    if ancien is None or not simple(mail):
        return None
    if any(ancien.get(k) != mail.get(k) for k in ("to", "cc", "reply_to", "_confirmation_destination")):
        return None
    avant, apres = longueur(ancien), longueur(mail)
    return Mesure(avant, apres) if avant and apres and _objet(ancien) == _objet(mail) else None


def _montants(texte: str) -> list[tuple[str, str]]:
    return [(m[1], m[2]) for m in reglements.MONTANTS.finditer(" ".join(texte.casefold().split()))]


def correction(mail: dict[str, Any], proposition: dict[str, Any], mesure: Mesure) -> str | None:
    """La reprise n’a le droit de remplacer que le texte brut de la proposition."""
    if proposition.get("is_html") or set(proposition) - {"to", "cc", "subject", "body", "is_html", "raccourcir"}:
        return None
    if proposition.get("subject") != mail.get("subject") or any(
            adresses_du_mail.lire(proposition.get(k)) != adresses_du_mail.lire(mail.get(k)) for k in ("to", "cc")):
        return None
    contenu = proposition.get("body")
    if not isinstance(contenu, str):
        return None
    texte = texte_de_courriel(contenu)
    if not 0 < len(texte.strip()) < mesure.avant or _montants(texte) != _montants(mail["body"]):
        return None
    return texte
