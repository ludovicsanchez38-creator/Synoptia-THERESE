"""Le devis ou la facture d'un client qui n'a pas encore de fiche (0.93, Plateau).

« Fais un devis pour Mme Rolland » : la fiche d'abord, puis rien. Le modèle
annonçait « après confirmation, je préparerai le devis », et la conversation
s'arrêtait à « Contact créé ». Le brouillon demandé au même tour attend
maintenant avec la fiche : son accord la crée et présente la carte du devis,
rattachée au client, sans nouvel appel au modèle.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.services import brouillon_facture, origines_documentaires
from app.services.tool_confirmations import joindre_a_la_fiche_en_attente, register_pending

#: Sur la carte de la fiche : le brouillon à proposer après le oui.
CLE = "_devis_apres_contact"
_CHAMPS = {"document_type", "tva_applicable", "currency", "due_date", "_echeance_du_delai", "notes", "lines", "client_address", "service_date",
           "purchase_order"}

_DEMANDE_RE = re.compile(
    r"\b(?:fais|faire|faites|prépare[rz]?|établi[srt]?\w*|crée[rz]?|rédige[rz]?|génère[rz]?|monte[rz]?|édite[rz]?|sors|lance[rz]?|"
    r"il (?:me|nous) faut|besoin d|je veux|je voudrais|j'aimerais)\b[^.!?\n]{0,60}?\b(?:devis|factures?)\b"
    r"|^\W*(?:un |une |le |la )?(?:devis|facture)\b[^.!?\n]{0,12}\b(?:pour|à|de|au)\b|\bfacture[rz]?[- ](?:lui|leur|à|M\b|Mme\b|la\b|le\b)",
    re.IGNORECASE,
)
_FICHIER_DEMANDE_RE = re.compile(r"\b(?:word|docx|excel|xlsx|pdf|tableur|tableau)\b", re.IGNORECASE)

CONSIGNE = (
    " Aucun devis ni facture n’a été préparé : la demande de l’utilisateur n’a pas encore sa carte. "
    "Appelle maintenant create_invoice avec lier_au_contact_en_attente=true, sans contact_id, avec les lignes, "
    "les prix et le taux de TVA qu’il a donnés. N’appelle aucun autre outil. Si un prix manque, demande-le."
)
RESULTAT = "Le brouillon sera proposé juste après l’accord sur la fiche. Il n’est pas encore créé."
UN_SEUL = ("Un seul brouillon peut attendre la fiche. Celui-ci n’est pas préparé : dis à la personne de te le "
           "redemander une fois la fiche créée.")
PHRASE_UN_SEUL = "L’autre brouillon n’est pas préparé. Redemande-le-moi une fois la fiche créée."
SANS_FICHE = (
    "Aucune carte préparée : ce brouillon n’a pas de client. Cherche sa fiche avec read_contact et donne contact_id ; "
    "s’il n’a pas de fiche, appelle create_contact puis create_invoice avec lier_au_contact_en_attente=true."
)


def phrase(arguments: dict[str, Any]) -> str:
    from app.services import mail_apres_brouillon

    suite = ", puis le mail à envoyer." if mail_apres_brouillon.CLE in arguments else "."
    return ("La facture" if arguments.get("document_type") == "facture" else "Le devis") + (
        " te sera proposé" + ("e" if arguments.get("document_type") == "facture" else "") + " juste après ton accord sur la fiche" + suite)


PHRASE_NON_PREPARE = "Le devis ou la facture n’est pas encore préparé. Confirme la fiche, puis redemande-le-moi avec les prix."


def est_demande(message: Any) -> bool:
    """La personne demande un devis ou une facture, dans le module et pas en fichier."""
    if not isinstance(message, str):
        return False
    texte = message.replace("’", "'")
    return bool(_DEMANDE_RE.search(texte)) and not _FICHIER_DEMANDE_RE.search(texte)


def brouillon(arguments: dict[str, Any]) -> dict[str, Any] | None:
    """Les lignes et réglages d'un brouillon sans client, s'ils sont valides."""
    if arguments.get("contact_id") and arguments.get("lier_au_contact_en_attente") is not True:
        return None
    if arguments.get("document_type") not in ("devis", "facture") or not arguments.get("lines"):
        return None
    prets, refus = brouillon_facture.preparer(arguments)
    if refus is not None:
        return None
    return {cle: valeur for cle, valeur in prets.items() if cle in _CHAMPS and valeur is not None}


def joindre(conversation_id: str | None, arguments: dict[str, Any]) -> bool:
    """Le brouillon rejoint la seule fiche encore en attente dans ce fil."""
    jointe: bool = joindre_a_la_fiche_en_attente(conversation_id, CLE, arguments)
    return jointe


def avec_le_contact(arguments: dict[str, Any], resultat: str, origine: str) -> dict[str, Any] | None:
    """Le brouillon ou la tâche, rattachés à la fiche que dit ce reçu (créée ou déjà là)."""
    try:
        recu = json.loads(resultat)
    except (ValueError, TypeError):
        return None
    if not isinstance(recu, dict) or recu.get("error") or not isinstance(contact_id := recu.get("contact_id"), str):
        return None
    return {**arguments, "contact_id": contact_id, "_contact_ecran": recu.get("display_name") or "",
            "_provenance_documents": origine}


def carte_apres_la_fiche(
    arguments: dict[str, Any], resultat: str, conversation_id: str | None, origine: str, documents: list[str] | None,
) -> dict[str, Any] | None:
    """La carte du brouillon, une fois la fiche créée ou retrouvée."""
    from app.services import mail_apres_brouillon

    carte = avec_le_contact(arguments, resultat, origine)
    if carte is None:
        return None
    mail_apres_brouillon.dire_la_suite(carte)
    origines_documentaires.poser_les_champs("create_invoice", carte, documents or [])
    return {"confirmation_id": register_pending("create_invoice", carte, conversation_id), "tool_name": "create_invoice",
            "arguments": {cle: valeur for cle, valeur in carte.items() if cle != mail_apres_brouillon.CLE}}
