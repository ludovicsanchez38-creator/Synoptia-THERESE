"""j-courrier-027. La longueur se mesure dans l’unité demandée."""

import pytest

from tests import test_094_longueur_du_mail as precedent
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_094_longueur_du_mail import DICTÉE, OBJET, PRESSÉE, mail, proposer

boite = precedent.boite
OUI = "Oui pour le 12 mars. Le vin est compris. Des allergies ?"
BREF = "Oui pour le 12 mars, vin compris. Des allergies ?"


@pytest.mark.parametrize("demande, premier, second, limite", [
    ("deux phrases, pas plus. et les allergies, il y en a ? demande-lui", OUI, BREF, "2 phrases"),
    ("oh là non trois lignes maximum et euh demande-lui si y a des allergies dans l'équipe",
     "Bonjour,\nOui.\nDes allergies ?\nJo", "Bonjour,\nOui, des allergies ?\nJo", "3 lignes"),
    (PRESSÉE[1], "Oui pour le jeudi 11 mars au matin. Des allergies aux plumes ?", BREF, "56 caractères"),
])
async def test_la_limite_commande_la_reprise(client, monkeypatch, demande, premier, second, limite, boite):
    await proposer(client, monkeypatch, PRESSÉE)
    appels, cartes, texte = await _jouer(client, monkeypatch, demande, [
        mail(premier, raccourcir=True), mail(second), flux_texte("Déjà fait.")])
    assert len(appels) == 2 and limite in str(appels[1]["messages"])
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == second
    assert "pas réussi" not in texte
    boite.send_message.assert_not_called()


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


@pytest.mark.parametrize("demande, premier, second, limite", [
    ("Pour l’écran du comptoir il me faut 1 ligne.", "D’accord.\nÀ mardi.", "D’accord, à mardi.", "1 ligne"),
    ("Tiens-toi à quatre mots au maximum.", "La réunion est bien maintenue.", "La réunion est maintenue.", "4 mots"),
    ("Sur son téléphone, 20 signes suffisent.", "Rendez-vous jeudi matin.", "À jeudi matin.", "20 caractères"),
])
async def test_autres_limites(client, monkeypatch, demande, premier, second, limite, boite):
    await proposer(client, monkeypatch, DICTÉE)
    appels, cartes, texte = await _jouer(client, monkeypatch, demande, [mail(premier, raccourcir=True), mail(second)])
    assert limite in str(appels[1]["messages"]) and "pas réussi" not in texte
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == second
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("prefixe", ["RE : ", "Re\u202f: ", "re:"])
def test_prefixe_de_reponse(prefixe):
    from app.services.mail_revu import comparer

    ancien = {"subject": OBJET, "to": precedent.DESTINATAIRE, "body": OUI, "_confirmation_destination": {"account_id": "un"}}
    actuel = dict(ancien, subject=prefixe + OBJET.removeprefix("Re: "), body=BREF)
    assert comparer(ancien, actuel) is not None
    assert comparer(ancien, dict(actuel, subject="Tr: " + OBJET)) is None
    assert comparer(ancien, dict(actuel, subject=OBJET + " bis")) is None


async def test_ne_pas_accepter_une_reprise_qui_depasse_encore(client, monkeypatch, boite):
    await proposer(client, monkeypatch, PRESSÉE)
    _, cartes, texte = await _jouer(client, monkeypatch, "Une phrase seulement.", [mail(OUI, raccourcir=True), mail(BREF)])
    assert "pas réussi" in texte and "3 phrases" in texte
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == OUI
