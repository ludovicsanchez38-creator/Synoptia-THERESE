"""Un mail qui parle d'une pièce jointe et n'en porte aucune : le modèle est prévenu une fois, puis la carte le dit.

« Merci de nous retourner le devis ci-joint signé » partait sans le devis (relecture croisée du 28/12/2026) : la phrase
était prise pour « merci de me renvoyer le bon signé en pièce jointe ». Elle ne se devine plus.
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
    f"Je vous transfère ce message : {CITE}", "Rexel m'a écrit :\nVous trouverez ci-joint notre facture.",
    "Voici le mail de Rexel.\n\n---------- Message transféré ----------\nDe : Rexel\nVeuillez trouver ci-joint notre facture.",
    "Je vous rejoins à 9 h sur le chantier.", "Le carrelage est à joints fins.", "Peut-on se joindre mardi ?",
])
def test_ce_qui_n_annonce_aucune_piece(corps):
    assert not annonce(corps)


@pytest.mark.parametrize("corps", [
    "Voici votre document en pièce jointe.", "Suite à votre message, je vous envoie le devis en PJ.", "La pièce manquante est ci-jointe.",
    f"Voici ma réponse en pièce jointe à ce message : {CITE}", "Merci de nous retourner le devis ci-joint signé.",
    "Pouvez-vous me renvoyer signé le devis ci-joint ?", "N'ayant pas reçu votre règlement je vous remets la facture en pièce jointe.",
    "Merci de nous faire parvenir votre règlement de 220 € pour la facture ci-jointe.", "Merci de me renvoyer le bon signé en pièce\njointe.",
    "Les deux devis sont en pièces jointes.", "Je vous joins la facture d'octobre.", "Le devis joint à ce mail vaut jusqu'au 31 janvier.",
])
def test_la_phrase_ne_se_devine_pas(corps):
    assert annonce(corps)


@pytest.mark.parametrize(("demande", "corps"), [
    ("Envoie son devis à Mme Rolland, qu'elle me le retourne signé", "Bonjour Madame,\n\nMerci de nous retourner le devis ci-joint signé.\n\nZoé"),
    ("Réponds à Karim que j'ai bien reçu son plan", "Bonjour Karim,\n\nJ'ai bien reçu votre plan en pièce jointe, merci.\n\nZoé"),
])
async def test_une_fois_au_modele_puis_la_carte_le_dit(client, boite, monkeypatch, demande, corps):
    mail = {"to": "karim@exemple.test", "subject": "Votre message", "body": corps}
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [outils(("send_email", mail)), flux_texte("Je n'ai pas la pièce.")])
    assert not cartes and "piece_facturation" in str(appels[1]["messages"][-1])
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [outils(("send_email", mail)), outils(("send_email", mail)), flux_texte("Vérifie.")])
    assert cartes["send_email"]["confirmation"]["arguments"]["a_savoir"] == "Ce mail parle d’une pièce jointe, il n’en porte aucune."
    boite.send_message.assert_not_called()


async def test_la_carte_s_affiche_et_le_transfert_dit_ce_qui_ne_part_pas(client, boite, monkeypatch):
    mail = {"to": "compta@exemple.test", "subject": "Tr : facture d'octobre", "body": f"Bonjour,\n\nJe vous transfère ce message :\n\n{CITE}\n\nZoé"}
    _, cartes, _ = await _jouer(client, monkeypatch, "Transfère à mon comptable le mail de Rexel", [outils(("send_email", mail)), flux_texte("Vérifie.")])
    assert "elle ne part pas avec ce mail" in cartes["send_email"]["confirmation"]["arguments"]["a_savoir"]
