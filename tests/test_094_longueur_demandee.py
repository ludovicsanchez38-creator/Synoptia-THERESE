"""j-courrier-027. Une version plus courte se mesure, la longueur voulue ne se recompte pas."""

import pytest

from tests import test_094_longueur_du_mail as precedent
from tests.test_092_relance_annoncee_sans_outil import _jouer
from tests.test_094_longueur_du_mail import BREVE, DICTÉE, OBJET, PRESSÉE, mail, proposer

boite = precedent.boite
OUI = "Oui pour le 12 mars. Le vin est compris. Des allergies ?"
BREF = "Oui pour le 12 mars, vin compris. Des allergies ?"


@pytest.mark.parametrize("demande", [
    "deux phrases, pas plus. et les allergies, il y en a ? demande-lui",
    "oh là non trois lignes maximum et euh demande-lui si y a des allergies dans l'équipe",
    PRESSÉE[1], "Tiens-toi à quatre mots au maximum.", "Pour l’écran du comptoir il me faut 1 ligne.",
])
async def test_plus_court_suffit(client, monkeypatch, demande, boite):
    """La personne a dit sa longueur au modèle. Le moteur vérifie que le mail est plus court, il ne le recompte pas."""
    await proposer(client, monkeypatch, PRESSÉE)
    appels, cartes, texte = await _jouer(client, monkeypatch, demande, [mail(OUI, raccourcir=True), mail(BREF)])
    vue = cartes["send_email"]["confirmation"]["arguments"]
    assert len(appels) == 1 and vue["body"] == OUI
    assert "pas réussi" not in texte and "caractères" in vue["a_savoir"]
    boite.send_message.assert_not_called()


SIGNE = "Salut Côme,\n\nOui, le 11 mars, 62 € par personne. {}\n\nAdèle"


@pytest.mark.parametrize("demande, corps", [
    ("Plus court, deux phrases", SIGNE.format("Des allergies ?")),
    ("En une phrase, s'il te plaît", SIGNE.format("").replace(" \n", "\n")),
    ("Trois lignes, pas plus", SIGNE.format("Des allergies ?")),
    ("Plus court, et ajoute une phrase pour dire que je serai avec mon apprenti", SIGNE.format("Je viens avec mon apprenti.")),
    ("Raccourcis, avec un mot sur les plumes", SIGNE.format("Et les plumes ?")),
    ("Enlève deux lignes, c'est trop long", SIGNE.format("Des allergies ?")),
])
async def test_un_ajout_n_est_pas_une_limite_et_la_signature_n_est_pas_une_phrase(client, monkeypatch, boite, demande, corps):
    """« Ajoute une phrase » faisait réécrire le mail en une phrase, sans l'ajout demandé, et « deux phrases »
    tenues avec une signature s'annonçaient manquées."""
    await proposer(client, monkeypatch, PRESSÉE)
    appels, cartes, texte = await _jouer(client, monkeypatch, demande, [mail(corps, raccourcir=True), mail(BREF)])
    vue = cartes["send_email"]["confirmation"]["arguments"]
    assert len(appels) == 1 and vue["body"] == corps
    assert "pas réussi" not in texte + vue["a_savoir"]


async def test_un_mail_qui_ne_raccourcit_pas_est_redemande_une_fois(client, monkeypatch, boite):
    await proposer(client, monkeypatch, PRESSÉE)
    appels, cartes, texte = await _jouer(client, monkeypatch, "Une phrase seulement.", [mail(PRESSÉE[3], raccourcir=True), mail(BREVE)])
    assert len(appels) == 2 and "pas plus court" in str(appels[1]["messages"])
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == BREVE and "pas réussi" not in texte


async def test_meme_objet_avec_espace_avant_deux_points(client, monkeypatch, boite):
    await proposer(client, monkeypatch, DICTÉE)
    _, cartes, texte = await _jouer(client, monkeypatch, "deux phrases, pas plus.", [
        mail(BREF, subject=OBJET.replace("Re:", "Re :"), raccourcir=True)])
    assert "156" in texte and "comparable" not in texte
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == BREF


async def test_une_reduction_sans_taux_impose(client, monkeypatch, boite):
    await proposer(client, monkeypatch, DICTÉE)
    corps = DICTÉE[2].replace("OK ", "")
    appels, cartes, texte = await _jouer(client, monkeypatch, "Fais court.", [
        mail(corps, raccourcir=True), mail(BREF)])
    assert len(appels) == 1 and "pas réussi" not in texte
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == corps


@pytest.mark.parametrize("prefixe", ["RE : ", "Re\u202f: ", "re:"])
def test_prefixe_de_reponse(prefixe):
    from app.services.mail_revu import comparer

    ancien = {"subject": OBJET, "to": precedent.DESTINATAIRE, "body": OUI, "_confirmation_destination": {"account_id": "un"}}
    actuel = dict(ancien, subject=prefixe + OBJET.removeprefix("Re: "), body=BREF)
    assert comparer(ancien, actuel) is not None
    assert comparer(ancien, dict(actuel, subject="Tr: " + OBJET)) is None
    assert comparer(ancien, dict(actuel, subject=OBJET + " bis")) is None


async def test_la_reprise_vaut_aussi_avec_le_nom_devant_l_adresse(client, monkeypatch, boite):
    await proposer(client, monkeypatch, PRESSÉE)
    qui = f"Côme Sangouard <{precedent.DESTINATAIRE}>"
    appels, cartes, _ = await _jouer(client, monkeypatch, "Plus court.", [mail(PRESSÉE[3], raccourcir=True, to=qui), mail(BREVE, to=qui)])
    vue = cartes["send_email"]["confirmation"]["arguments"]
    assert len(appels) == 2 and vue["body"] == BREVE and vue["to"] == precedent.DESTINATAIRE


async def test_une_reprise_toujours_plus_longue_se_dit(client, monkeypatch, boite):
    await proposer(client, monkeypatch, PRESSÉE)
    _, cartes, texte = await _jouer(client, monkeypatch, "Une phrase seulement.", [
        mail(PRESSÉE[3], raccourcir=True), mail("Trop long. " + PRESSÉE[3])])
    assert "pas réussi" in texte and "134" in texte
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == PRESSÉE[3]
