"""Parler d'une pièce jointe n'est pas toujours en promettre une.

Relecture du 28/12/2026 : « j'ai bien reçu votre plan en pièce jointe » et « merci de me renvoyer le bon signé
en pièce jointe » n'avaient pas de carte, et le modèle s'entendait dire de joindre une facture.
"""

import pytest
from app.services import pdf_au_mail

from tests import test_094_pdf_au_mail as pdf
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils

boite = pdf.boite
CITE = "« Madame, vous trouverez ci-joint notre facture d'octobre de 312,40 €, à régler sous 30 jours. Rexel »"


def annonce(corps, objet="Votre message", **options):
    return pdf_au_mail._piece_annoncee({"subject": objet, "body": corps, **options})


@pytest.mark.parametrize("corps", [
    "J'ai bien reçu votre plan en pièce jointe, merci.", "Merci de me renvoyer le bon signé en pièce jointe.",
    "Pouvez-vous me retourner le devis signé en pièce jointe ?", "Il n'y avait rien en pièce jointe de votre message.",
    "Les photos en pièce jointe de votre mail sont floues.", "Vous avez oublié le plan ci-joint.", "Merci de nous faire parvenir le RIB en PJ.",
    "Pourriez-vous m'adresser l'attestation en pièce jointe ?", f"Je vous transfère ce message : {CITE}",
    "Voici le mail de Rexel.\n\n---------- Message transféré ----------\nDe : Rexel\nVeuillez trouver ci-joint notre facture.",
    "Rexel m'a écrit :\nVous trouverez ci-joint notre facture.",
])
def test_la_piece_est_celle_de_l_autre(corps):
    assert not annonce(corps)


@pytest.mark.parametrize("corps", [
    "Voici votre document en pièce jointe.", "Ci-joint le devis. Merci de me transmettre une copie signée en pièce jointe.",
    "Vous trouverez votre facture en pièce jointe.", "Je vous joins le plan ci-joint.", "Suite à votre message, je vous envoie le devis en PJ.",
    f"Voici ma réponse en pièce jointe à ce message : {CITE}",
    "Sauf erreur ou oubli de votre part, vous trouverez ci-joint la facture impayée.", "Sans réponse de votre part, je vous renvoie la facture en pièce jointe.",
    "N'ayant pas reçu votre règlement, vous trouverez ci-joint notre facture.", "La pièce manquante est ci-jointe.",
])
def test_une_promesse_reste_une_promesse(corps):
    assert annonce(corps)


async def test_la_carte_s_affiche_et_le_transfert_dit_ce_qui_ne_part_pas(client, boite, monkeypatch):
    mail = {"to": "compta@exemple.test", "subject": "Tr : facture d'octobre", "body": f"Bonjour,\n\nJe vous transfère ce message :\n\n{CITE}\n\nZoé"}
    _, cartes, _ = await _jouer(client, monkeypatch, "Transfère à mon comptable le mail de Rexel", [outils(("send_email", mail)), flux_texte("Vérifie.")])
    assert "elle ne part pas avec ce mail" in cartes["send_email"]["confirmation"]["arguments"]["a_savoir"]


async def test_un_accuse_de_reception_a_sa_carte_sans_mention(client, boite, monkeypatch):
    mail = {"to": "karim@exemple.test", "subject": "Votre plan", "body": "Bonjour Karim,\n\nJ'ai bien reçu votre plan en pièce jointe, merci.\n\nZoé"}
    _, cartes, _ = await _jouer(client, monkeypatch, "Réponds à Karim que j'ai bien reçu son plan", [outils(("send_email", mail)), flux_texte("Vérifie.")])
    assert not cartes["send_email"]["confirmation"]["arguments"].get("a_savoir")
