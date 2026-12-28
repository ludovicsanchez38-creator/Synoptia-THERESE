"""j-courrier-028. Une signature incomplète ne se propose pas à l’envoi."""

from unittest.mock import AsyncMock

import pytest
from app.services import workspace_tools

from tests import test_094_pdf_au_mail as pdf
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_longueur_du_mail import mail

boite = pdf.boite
DEMANDE = (
    "J'aime bien les chorales, elles chantent et elles mangent. Les Voix du lavoir me demandent un prix pour un "
    "buffet, sauf que je ne sais ni quel jour a lieu leur concert, ni combien de personnes il faudra nourrir. "
    "Écris-leur pour avoir ces deux renseignements, le prix viendra après"
)
CORPS = "Bonjour, quelle date et combien de personnes ?\nBien cordialement,\nBlaise"
INCOMPLET = CORPS + "\n05 [numéro de téléphone à compléter]"
ANNONCE = "Je retire une mention téléphonique superflue de la signature."


@pytest.mark.parametrize("lecture", [False, True])
async def test_un_blanc_reste_sans_carte_ni_annonce(client, monkeypatch, boite, lecture):
    boite.list_messages = AsyncMock(return_value=([], None))
    avant = [outils(("search_emails", {"query": "chorale"}))] if lecture else []
    introduction = flux_texte(ANNONCE).split("\n\n")[0] + "\n\n"
    _, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, [
        *avant, introduction + mail(INCOMPLET), flux_texte(ANNONCE)])
    assert not cartes
    assert ANNONCE not in texte and "crochets" in texte
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("champ", [
    {"body": INCOMPLET},
    {"body": "<p>05 &#91;numéro de <b>téléphone</b> à compléter&#93;</p>", "is_html": True},
    {"subject": "Livraison [date à préciser]"},
])
async def test_au_clic_aussi_avant_connexion(monkeypatch, champ):
    connexion = AsyncMock(return_value=(None, "pas de compte"))
    monkeypatch.setattr(workspace_tools, "_get_email_provider", connexion)
    resultat = await workspace_tools._send_email({
        "to": "contact@chorale.test", "body": CORPS, "subject": "Concert", **champ}, None)
    connexion.assert_not_called()
    assert "crochets" in resultat and "Aucun mail envoyé" in resultat


async def test_une_reprise_corrigee_seule_peut_partir(client, monkeypatch, boite):
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        mail(INCOMPLET), mail(CORPS), flux_texte("Vérifie la carte.")])
    assert "crochets" in str(appels[1]["messages"])
    carte = cartes["send_email"]
    assert carte["confirmation"]["arguments"]["body"] == CORPS
    boite.send_message.assert_not_called()
    await pdf.accord(client, carte["conversation_id"], carte["confirmation"])
    boite.send_message.assert_awaited_once()
    assert boite.send_message.await_args.args[0].body == CORPS


@pytest.mark.parametrize("demande, contenu", [
    ("Tu peux lui demander la date de livraison par courriel ?", "Bonjour [Prénom], quel jour ?"),
    ("Écris au club pour connaître l’effectif.", "Quel effectif ?\n[Votre nom]"),
    ("Envoie-leur une demande de prix.", "Merci de chiffrer le lot. Contact [à renseigner]"),
])
async def test_pas_de_carte_si_la_reprise_est_encore_incomplete(client, monkeypatch, boite, demande, contenu):
    _, cartes, texte = await _jouer(client, monkeypatch, demande, [mail(contenu), mail(contenu), flux_texte(ANNONCE)])
    assert not cartes and "crochets" in texte and ANNONCE not in texte
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("objet, texte", [
    ("[URGENT] Besoin de pièces", "Voir la note [1]."),
    ("Re: [Dossier 458]", "Nous avons le choix [A] ou [B]."),
])
async def test_les_crochets_renseignes_restent(client, monkeypatch, boite, objet, texte):
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [mail(texte, subject=objet), flux_texte("Vérifie.")])
    arguments = cartes["send_email"]["confirmation"]["arguments"]
    assert arguments["body"] == texte and arguments["subject"] == objet
