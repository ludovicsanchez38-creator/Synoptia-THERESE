"""Le mail demandé avec la pièce attend sa création puis son propre accord."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from app.services import origines_documentaires, pdf_au_mail
from app.services.changements import OUTIL, Refus
from app.services.changements_factures import CorrectionsDuTour
from app.services.tool_confirmations import (
    _arguments_de_la_carte,
    register_pending,
    tour_du_fil,
)
from app.services.user_profile import ProfilIllisible, get_cached_profile, get_user_profile
from sqlalchemy.ext.asyncio import AsyncSession

CLE = "_mail_apres_brouillon"
SUITE = ("Le mail avec le PDF sera proposé après confirmation du brouillon. "
         "Il faudra un autre accord pour émettre la pièce et l’envoyer.")


@dataclass
class Envoi:
    """Uniquement dans la carte en mémoire. Aucun argument du modèle ne crée cet objet."""

    mail: dict[str, Any]
    demande: str
    tour: int
    automatique: bool = False


def etat_du_profil() -> str:
    """Renseigner le modèle dès le premier appel quand le profil est déjà chargé."""
    profil = get_cached_profile()
    if not profil:
        return ""
    logo = "Logo présent" if profil.logo_png else "Logo absent"
    iban = "IBAN présent" if profil.iban else "IBAN absent"
    return f"\nProfil de facturation actuel. {logo}. {iban}.\n"


async def mentions_du_pdf(session: AsyncSession, carte: dict[str, Any]) -> str:
    """Lire les seuls indicateurs utiles à la pièce, sans transmettre les valeurs au modèle."""
    genre = carte.get("document_type")
    if genre not in ("devis", "facture"):
        return ""
    try:
        profil = await get_user_profile(session, erreur_si_illisible=True)
    except ProfilIllisible:
        return "Profil illisible. Impossible de vérifier les mentions du PDF."
    logo = bool(profil and profil.logo_png)
    iban = bool(genre == "facture" and profil and profil.iban)
    if logo or iban:
        elements = "ton logo et ton IBAN" if logo and iban else ("ton logo" if logo else "ton IBAN")
        carte["a_savoir"] = f"Avec ton profil actuel, le PDF portera {elements}."
    mentions = "Logo imprimé sur le PDF." if logo else "Aucun logo dans le profil."
    if genre == "devis":
        return mentions + " Aucun IBAN sur un devis."
    return mentions + (" IBAN imprimé sur la facture." if iban else " Aucun IBAN dans le profil.")


async def prevoir(
    carte: dict[str, Any], session: AsyncSession, fil: str, demande: str, provenance: dict[str, str],
) -> None:
    """Proposition simple pour le client de la pièce. Aucun numéro ni montant anticipé."""
    from app.services.workspace_tools import get_email_confirmation_destination

    try:
        destination = await get_email_confirmation_destination(session)
    except Exception:
        # Le brouillon reste possible. Le contrôle du PDF indiquera le compte à choisir.
        destination = {}
    genre = "facture" if carte["document_type"] == "facture" else "devis"
    titre = "Votre " + genre
    mail = {
        "subject": titre, "body": f"Bonjour,\n\nVous trouverez votre {genre} en pièce jointe.",
        "to": "client", pdf_au_mail.CHAMP: "ce_brouillon", "_confirmation_destination": destination,
        "_compte_ecran": destination.get("account_id"), "_provenance_documents": carte["_provenance_documents"],
        "_ai_provenance": provenance,
    }
    carte[CLE] = Envoi(mail, demande, tour_du_fil(fil), automatique=True)


@dataclass
class BrouillonsDuTour:
    """Finir les appels du même tour avant de rendre le brouillon cliquable."""

    cartes: list[tuple[dict[str, Any], list[str]]] = field(default_factory=list)
    creation_demandee: bool = False

    def rattacher(self, mail: dict[str, Any], fil: str, demande: str) -> bool:
        if mail.get(pdf_au_mail.CHAMP) != "ce_brouillon" or not self.creation_demandee:
            return False
        if not self.cartes:
            raise Refus("La pièce demandée n’est pas encore prête. Aucun mail préparé.")
        carte, _ = self.cartes[0]
        if len(self.cartes) != 1 or carte.get("document_type") not in ("devis", "facture"):
            raise Refus("Plusieurs pièces ou un avoir. Précise la pièce à envoyer après sa création.")
        carte.pop(CLE, None)
        acceptes = {"to", "subject", "body", "is_html", "cc", pdf_au_mail.CHAMP, pdf_au_mail.GENRE,
                    pdf_au_mail.ECRAN, pdf_au_mail.PRIVE,
                    "_confirmation_destination", "_compte_ecran", "_ai_provenance", "_provenance_documents"}
        if mail.keys() - acceptes or mail.get("cc") or mail.get("to") == "tous_mes_clients":
            raise Refus("Un seul destinataire pour ce PDF. Vérifie le mail après création du brouillon.")
        carte[CLE] = Envoi(dict(mail), demande, tour_du_fil(fil))
        return True

    def a_montrer(self, corrections: CorrectionsDuTour) -> list[tuple[str, dict[str, Any], list[str]]]:
        """Chaque carte gardée, une seule fois : son outil, ses arguments, ses documents d'origine."""
        for carte, _ in self.cartes:
            if isinstance(carte.get(CLE), Envoi):
                carte["a_savoir"] = (carte.get("a_savoir", "") + " " + SUITE).strip()
        restantes = [("create_invoice", carte, documents) for carte, documents in self.cartes]
        restantes += [(OUTIL, carte, []) for carte in corrections.cartes.values()]
        self.cartes, corrections.cartes = [], {}
        return restantes


async def apres_creation(
    carte: dict[str, Any], resultat: str, fil: str, session: AsyncSession,
) -> tuple[dict[str, Any] | None, str]:
    """La pièce est celle du reçu de cette carte, même si deux brouillons se croisent."""
    envoi = carte.get(CLE)
    if not isinstance(envoi, Envoi):
        return None, ""
    try:
        recu = json.loads(resultat)
        if not isinstance(recu, dict) or recu.get("success") is not True or not isinstance(recu.get("invoice_id"), str):
            return None, " Aucun mail préparé."
        if envoi.tour != tour_du_fil(fil):
            raise Refus("La conversation a continué. Redemande le mail pour ce brouillon.")
        mail = envoi.mail
        # Le reçu désigne une pièce neuve. Son premier envoi ne peut pas réclamer
        # une dette antérieure du même client, même si le mail explique comment régler.
        await pdf_au_mail.preparer(
            mail, session, fil, envoi.demande, brouillon_id=recu["invoice_id"], signer=envoi.automatique,
        )
        if envoi.tour != tour_du_fil(fil):
            raise Refus("La conversation a continué. Redemande le mail pour ce brouillon.")
        origines_documentaires.poser_les_champs("send_email", mail, carte.get(origines_documentaires.DOCUMENTS, []))
        arguments = _arguments_de_la_carte("send_email", mail)
        identifiant = register_pending("send_email", mail, fil, tour=envoi.tour)
    except Exception as erreur:
        return None, " Aucun mail préparé. " + pdf_au_mail.explication(erreur)
    return {"confirmation_id": identifiant, "tool_name": "send_email", "arguments": arguments}, (
        " Vérifie le destinataire, le mail et le PDF avant de confirmer l’envoi.")
