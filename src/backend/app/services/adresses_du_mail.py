"""À qui part un mail : les adresses telles qu'on les colle, et celle à laquelle un message reçu demande de répondre."""

from __future__ import annotations

import re
from contextvars import ContextVar
from typing import Any

from app.models.schemas import adresse_unique_valide

#: Ce que le modèle écrit à la place d'une adresse, et que le moteur lit dans le carnet.
DESIGNES = ("client", "tous_mes_clients")
DE_LA_PIECE = ("piece_facturation", "joindre_pdf", "relance_facture", "attachments", "attachment", "piece_jointe")
#: Les boîtes de la personne, posées quand le courrier s'ouvre.
MIENNES: ContextVar[frozenset[str]] = ContextVar("mes_adresses", default=frozenset())
#: L'apostrophe est permise dans une adresse : la couper enverrait « o'connor@… » à « connor@… ».
_ADRESSE = re.compile(r"[^\s<>,;:\"()\[\]«»]+@[^\s<>,;:\"()\[\]«»]+")
_ENTRE_CHEVRONS = re.compile(r"<([^<>]*@[^<>]*)>")


def lire(valeur: Any) -> tuple[list[str], str | None]:
    """Les adresses d'un champ À ou Cc, et le premier morceau qui n'en porte pas.

    « Karim Benali <karim@…> », « Benali, Karim <karim@…> », une liste, une virgule ou un point-virgule :
    ce que copie un logiciel de courrier. Un nom sans adresse n'est pas deviné, il se dit."""
    adresses: dict[str, str] = {}
    for ligne in valeur if isinstance(valeur, (list, tuple)) else [valeur]:
        if ligne in (None, ""):
            continue
        if not isinstance(ligne, str) or re.search(r"[\r\n]", ligne):
            return [], str(ligne)
        nom_en_tete: str | None = None
        for morceau in re.split(r"[,;]|\s+et\s+(?=\S+@)", ligne):
            morceau = morceau.strip()
            if not morceau:
                continue
            lues = _ENTRE_CHEVRONS.findall(morceau) or _ADRESSE.findall(morceau)
            if not lues:
                nom_en_tete = nom_en_tete or morceau
                continue
            if nom_en_tete and "<" not in morceau:
                # « Paul, karim@… » : Paul n'a pas d'adresse. « Benali, Karim <karim@…> » est une seule personne.
                return list(adresses.values()), nom_en_tete
            nom_en_tete = None
            for lue in lues:
                adresse = lue.strip().removeprefix("mailto:").strip("'’").rstrip(".")
                if not adresse_unique_valide(adresse):
                    return list(adresses.values()), morceau
                adresses.setdefault(adresse.casefold(), adresse)
        if nom_en_tete:
            return list(adresses.values()), nom_en_tete
    return list(adresses.values()), None


def ranger(mail: dict[str, Any]) -> str | None:
    """Pose sur la carte des adresses qui partiront telles quelles. Rend, sinon, ce que le modèle doit corriger."""
    # Un champ facultatif laissé vide n'est pas un champ reçu : « cc: null » perdait la carte d'un mail juste. Ceux d'une pièce, si :
    # même vide, il dit que le modèle pensait à un document, et le moteur le lui redemande.
    for champ in [c for c, v in mail.items() if c not in ("to", "subject", "body", *DE_LA_PIECE) and not c.startswith("_") and (v in (None, []) or (isinstance(v, str) and not v.strip()))]:
        del mail[champ]
    copies = lire(mail.get("cc"))[0]
    for champ, role in (("to", "destinataire"), ("cc", "copie")):
        vide = mail.get(champ) in (None, "", [])
        # « client » et « tous_mes_clients » désignent des fiches ; une pièce sans adresse part à son client.
        if (champ == "cc" and vide) or (champ == "to" and (mail.get(champ) in DESIGNES or (vide and mail.get("piece_facturation")))):
            continue
        adresses, inconnu = lire(mail.get(champ))
        if inconnu is not None:
            return (f"« {inconnu[:80]} » n’est pas une adresse e-mail ({role}). Aucune carte. Cherche-la dans la fiche de la personne "
                    "ou dans ses mails, sinon demande-la. N’en invente aucune.")
        if not adresses:
            return "Il manque l’adresse du destinataire. Aucune carte. Cherche-la dans sa fiche ou dans ses mails, sinon demande-la."
        if champ == "to" and copies:
            # La même personne n'est pas à la fois destinataire et en copie.
            en_copie = [a for a in copies if a.casefold() not in {x.casefold() for x in adresses}]
            if len(en_copie) < len(copies) and lire(mail.get("cc"))[1] is None:
                mail["cc"] = ", ".join(en_copie)
        mail[champ] = ", ".join(adresses)
    return None


def _personne_n_y_attend(adresse: str, message: Any) -> bool:
    """La boîte qui a reçu ce message (un formulaire qui renvoie vers l'artisan), une autre des siennes, ou celle d'un robot."""
    recu_par = {str(a).strip().casefold() for champ in ("to_emails", "cc_emails") for a in getattr(message, champ, None) or []}
    boite = re.sub(r"[._-]", "", adresse.casefold().split("@")[0])
    return adresse.casefold() in recu_par | MIENNES.get() or any(robot in boite for robot in ("noreply", "donotreply", "nepasrepondre"))


def pour_repondre(message: Any) -> list[str]:
    """Un formulaire de site écrit depuis sa propre adresse et demande de répondre à la cliente (« Reply-To »).

    Jamais à soi-même ni à un robot : « De : Clara, Répondre à : atelier@… » attend sa réponse chez Clara."""
    auteur = str(getattr(message, "from_email", None) or "").strip()
    voulues = [a.strip() for a in getattr(message, "reply_to_emails", None) or []
               if isinstance(a, str) and adresse_unique_valide(a) and not _personne_n_y_attend(a.strip(), message)]
    return voulues or ([auteur] if auteur else [])


def vient_de(message: Any, adresse: str) -> bool:
    """Ce message est-il de cette personne, par son adresse ou par celle où elle attend la réponse ?"""
    auteur = str(getattr(message, "from_email", None) or "").strip()
    return adresse.strip().casefold() in {a.casefold() for a in (auteur, *pour_repondre(message)) if a}
