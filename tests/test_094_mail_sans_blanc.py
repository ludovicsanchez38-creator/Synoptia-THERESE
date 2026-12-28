"""j-courrier-028. Une signature incomplète ne se propose pas à l’envoi."""

from unittest.mock import AsyncMock

import pytest
from app.services import blancs, workspace_tools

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
async def test_un_blanc_reste_sans_carte_et_la_reponse_le_dit(client, monkeypatch, boite, lecture):
    """L'introduction s'écrit au fil de l'eau, comme toute réponse : la retenir privait de leur texte
    toutes les conversations d'une boîte branchée. La fin de la réponse dit ce qui est vrai."""
    boite.list_messages = AsyncMock(return_value=([], None))
    avant = [outils(("search_emails", {"query": "chorale"}))] if lecture else []
    introduction = flux_texte(ANNONCE).split("\n\n")[0] + "\n\n"
    _, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, [
        *avant, introduction + mail(INCOMPLET), flux_texte(ANNONCE)])
    assert not cartes
    assert texte.count(ANNONCE) == 1 and texte.endswith(blancs.REFUS)
    boite.send_message.assert_not_called()


async def test_la_question_du_modele_se_lit(client, monkeypatch, boite):
    question = "Quel numéro de téléphone veux-tu mettre dans la signature ?"
    _, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, [mail(INCOMPLET), flux_texte(question)])
    assert not cartes and question in texte and "Aucun mail" in texte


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


OBJET_RECU = "[Ville de Manosque] Demande de devis nettoyage"


@pytest.mark.parametrize("ecrit", ["Re: " + OBJET_RECU, "Demande de devis nettoyage", "Votre demande de devis"])
@pytest.mark.parametrize("recu", [OBJET_RECU, "[À confirmer] Réunion de chantier", "[Date à préciser] Livraison"])
async def test_repondre_a_un_objet_entre_crochets(client, monkeypatch, boite, ecrit, recu):
    """L'objet reçu revient dans la réponse : le refuser rendait ce mail sans réponse possible."""
    from tests.test_093_reponse_par_la_conversation import _recu

    boite.lire_en_tetes_suivi = AsyncMock(return_value=([_recu("m1", recu, de="achats@ville.test")], [], False))
    reponse = mail("Bonjour,\n\nC'est d'accord pour la visite.\n\nAda", to="achats@ville.test", subject=ecrit.replace(OBJET_RECU, recu))
    # La première proposition revient au modèle avec le message reçu, encore jamais lu.
    _, cartes, _ = await _jouer(client, monkeypatch, "Réponds à achats@ville.test que c'est d'accord", [
        reponse, reponse, flux_texte("Vérifie la carte.")])
    carte = cartes["send_email"]
    vue = carte["confirmation"]["arguments"]
    assert recu in vue["subject"] and blancs.REPRIS not in vue
    await pdf.accord(client, carte["conversation_id"], carte["confirmation"])
    boite.send_message.assert_awaited_once()
    assert boite.send_message.await_args.args[0].subject == vue["subject"]


@pytest.mark.parametrize("texte", [
    "Cochez votre choix :\n[ ] mardi 9 h\n[ ] mercredi 14 h", "Vous écriviez « le carrelage [...] est fendu », je passe le voir.",
    "Récapitulatif : [Prix du panneau : 45 €] et [Date de pose : 12 janvier].", "Option retenue [x], facture [42], voir [1].",
])
def test_ce_qui_n_attend_rien_n_est_pas_un_blanc(texte):
    assert not blancs.mail_incomplet({"subject": "Votre commande", "body": texte})


@pytest.mark.parametrize("texte", [
    "Je passe le [ ] à 9 h.", "Je passe le [...] à 9 h.", "Tél. [Téléphone :]", "[Votre prénom et nom]", "Rendez-vous le [date : à préciser]",
    "Coût : [montant à compléter, environ 300 €]",
])
def test_les_vrais_blancs_restent_refuses(texte):
    assert blancs.mail_incomplet({"subject": "Votre commande", "body": texte})


def test_un_modele_de_mail_reste_a_remplir():
    """« Envoie à Karim : Bonjour [Prénom], … » : le crochet est dans la demande, et c'est bien un blanc."""
    demande = "Envoie à Karim mon mail habituel : Bonjour [Prénom], je passe le [date]"
    assert blancs.mail_incomplet({"subject": "Passage", "body": "Bonjour [Prénom], je passe mardi"}, [demande])
    assert blancs.mail_incomplet({"subject": "Passage", "body": "Bonjour Karim, je passe le [date]", blancs.REPRIS: ["[date]"]}, [demande])


def test_un_blanc_neuf_reste_refuse_a_cote_d_un_crochet_recu():
    assert blancs.mail_incomplet({"subject": "Re: " + OBJET_RECU, "body": "Je viens le [date à préciser]"}, [OBJET_RECU])
    assert not blancs.mail_incomplet({"subject": "Re: " + OBJET_RECU, "body": "Je viens mardi"}, [OBJET_RECU])
