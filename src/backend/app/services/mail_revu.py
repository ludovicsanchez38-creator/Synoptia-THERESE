"""Comparer le corps de deux cartes successives du même fil, avant tout envoi."""

import re
from dataclasses import dataclass
from typing import Any

from . import reglements
from .email_response_generator import texte_de_courriel
from .html_sanitizer import texte_du_mail
from .memory_cards import normaliser
from .tarifs import _en_lettres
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


def _corps(mail: dict[str, Any]) -> str:
    texte: str = mail["body"]
    return (texte_du_mail(texte) if mail.get("is_html") else texte).strip()


def longueur(mail: dict[str, Any]) -> int:
    return len(_corps(mail))


_NOMBRES = {_en_lettres(n): n for n in range(1, 100)} | {"une": 1, "cent": 100}
_QUANTITE = re.compile(
    rf"\b(\d{{1,6}}|{'|'.join(_NOMBRES)})\s+(phrase|ligne|mot|caractere|signe)s?\b"
)


@dataclass(frozen=True)
class Limite:
    maximum: int
    unite: str = "caractère"

    def compter(self, texte: str) -> int:
        if self.unite == "ligne":
            return len(texte.splitlines())
        if self.unite == "mot":
            return len(texte.split())
        if self.unite == "phrase":
            # Un prix décimal, une adresse ou « Mme. Martin » ne coupent pas la phrase.
            sans_titres = re.sub(r"\b(M|Mme|Dr)\.(?=\s)", r"\1", texte)
            return sum(bool(re.search(r"\w", p)) for p in re.split(r"[.!?…]+(?=\s|$)", sans_titres))
        return len(texte)

    def libelle(self, nombre: int) -> str:
        return f"{nombre} {self.unite}{'s' if nombre > 1 else ''}"


def _limite(demande: str, avant: int) -> Limite:
    texte = " ".join(normaliser(demande).replace("-", " ").split())
    if quantite := _QUANTITE.search(texte):
        nombre, unite = quantite.groups()
        maximum = int(nombre) if nombre.isdigit() else _NOMBRES[nombre]
        if maximum:
            return Limite(maximum, "caractère" if unite in ("caractere", "signe") else unite)
    if re.search(r"\bmoitie\b", texte):
        return Limite(avant // 2)
    # Sans quantité demandée, « plus court » se vérifie par une baisse stricte.
    return Limite(avant - 1)


@dataclass(frozen=True)
class Mesure:
    avant: int
    apres: int
    limite: Limite
    compte: int

    @property
    def depasse(self) -> bool:
        return self.compte > self.limite.maximum

    def bilan(self) -> str:
        bilan = f"Le message compte {self.apres} caractères, contre {self.avant} avant."
        if self.limite.unite != "caractère":
            bilan += f" Il tient en {self.limite.libelle(self.compte)}."
        return bilan

    def consigne(self) -> str:
        cible = self.limite.libelle(self.limite.maximum)
        return (f"{self.bilan()} Réécris uniquement le corps du mail en {cible} au maximum. "
                "Conserve les informations demandées, les montants, l’objet et les adresses. "
                "Propose une seule fois send_email.")


def _objet(mail: dict[str, Any]) -> str:
    return re.sub(r"^re\s*:\s*", "Re: ", mail["subject"].strip(), flags=re.IGNORECASE)


def comparer(ancien: dict[str, Any] | None, mail: dict[str, Any], demande: str = "") -> Mesure | None:
    if ancien is None or not simple(mail):
        return None
    if any(ancien.get(k) != mail.get(k) for k in ("to", "cc", "reply_to", "_confirmation_destination")):
        return None
    avant, corps = longueur(ancien), _corps(mail)
    if not avant or not corps or _objet(ancien) != _objet(mail):
        return None
    limite = _limite(demande, avant)
    return Mesure(avant, len(corps), limite, limite.compter(corps))


def _montants(texte: str) -> list[tuple[str, str]]:
    return [(m[1], m[2]) for m in reglements.MONTANTS.finditer(" ".join(texte.casefold().split()))]


def correction(mail: dict[str, Any], proposition: dict[str, Any], limite: Limite) -> str | None:
    """La reprise n’a le droit de remplacer que le texte brut de la proposition."""
    if proposition.get("is_html") or set(proposition) - {"to", "cc", "subject", "body", "is_html", "raccourcir"}:
        return None
    if any(proposition.get(k) != mail.get(k) for k in ("to", "cc", "subject")):
        return None
    contenu = proposition.get("body")
    if not isinstance(contenu, str):
        return None
    texte = texte_de_courriel(contenu)
    if not 0 < limite.compter(texte.strip()) <= limite.maximum or _montants(texte) != _montants(mail["body"]):
        return None
    return texte
