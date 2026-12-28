"""j-courrier-020. Une nouvelle version de mail se mesure avant de dire qu’elle est plus courte."""

import pytest

from tests import test_094_pdf_au_mail as pdf
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_mail_apres_brouillon import reprendre

boite = pdf.boite
DESTINATAIRE = "c.sangouard@agence-pervenche.test"
OBJET = "Re: Une matinée dans ton atelier ?"
BREVE = "OK le 11 mars, 62 € par personne. Allergies aux plumes ?"
PRESSÉE = (
    "dis à côme : ok pour le 11 mars, 62 € par personne",
    "moitié moins long, et ajoute : des allergiques aux plumes ?",
    "Salut Côme,\n\nOui, c’est ok pour le jeudi 11 mars, à partir de 9 h 30. Ce sera 62 € par personne.\n\nÀ jeudi,\nAdèle",
    "Salut Côme,\n\nOui, c’est ok pour le jeudi 11 mars à partir de 9 h 30, à 62 € par personne. Y a-t-il des allergiques aux plumes ?\n\nAdèle",
    "C’est raccourci, avec la question sur les allergies aux plumes.",
)
DICTÉE = (
    "repon a come sangouard ke sé ok le 11 mars, 62 euro par persone",
    "plu cour, é demande lui si ya dé alerjik o plume",
    "Salut Côme,\n\nOui, c’est OK pour le jeudi 11 mars 2027, à partir de 9 h 30, pour les 9 personnes. Je te confirme 62 € par personne.\n\nÀ jeudi 11 mars !\n\nAdèle",
    "Salut Côme,\n\nC’est ok pour le jeudi 11 mars à partir de 9 h 30, pour les 9 personnes, à 62 € par personne.\n\nY a-t-il des personnes allergiques aux plumes ?\n\nAdèle",
    "J’ai préparé une version plus courte.",
)
DEMANDES = [PRESSÉE, DICTÉE]


def mail(texte, **options):
    return outils(("send_email", {"to": DESTINATAIRE, "subject": OBJET, "body": texte, **options}))


async def proposer(client, monkeypatch, cas):
    _, cartes, _ = await _jouer(client, monkeypatch, cas[0], [mail(cas[2]), flux_texte("Vérifie le mail.")])
    premier = cartes["send_email"]
    fil = premier["conversation_id"]
    assert premier["confirmation"]["arguments"]["body"] == cas[2]
    reprendre(client, monkeypatch, fil)
    return fil, premier["confirmation"]


@pytest.mark.parametrize("cas", DEMANDES, ids=["P03", "F03"])
async def test_la_longueur_se_lit_meme_sans_indication_du_modele(client, boite, monkeypatch, cas):
    fil, _ = await proposer(client, monkeypatch, cas)
    _, cartes, texte = await _jouer(client, monkeypatch, cas[1], [mail(cas[3]), flux_texte(cas[4])])
    assert cas[4] not in texte
    vue = cartes["send_email"]["confirmation"]["arguments"]
    assert vue["body"] == cas[3]
    for nombre in (len(cas[2]), len(cas[3])):
        assert str(nombre) in texte and str(nombre) in vue["a_savoir"]
    assert (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"] == [
        cartes["send_email"]["confirmation"]]
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("cas", DEMANDES, ids=["P03", "F03"])
async def test_la_version_corrigee_est_seule_a_pouvoir_partir(client, boite, monkeypatch, cas):
    fil, premier = await proposer(client, monkeypatch, cas)
    appels, cartes, texte = await _jouer(client, monkeypatch, cas[1], [
        mail(cas[3], raccourcir=True), mail(BREVE, raccourcir=True), flux_texte("Vérifie la nouvelle version.")])
    assert list(cartes) == ["send_email"]
    carte = cartes["send_email"]["confirmation"]
    assert carte["arguments"]["body"] == BREVE and carte["arguments"]["to"] == DESTINATAIRE
    assert "raccourcir" not in carte["arguments"]
    assert str(len(cas[2])) in texte and str(len(BREVE)) in texte
    assert any(o["function"]["name"] == "send_email" and "raccourcir" in o["function"]["parameters"]["properties"]
               for o in appels[0]["tools"])
    assert str(len(cas[2])) in str(appels[1]["messages"]) and str(len(cas[3])) in str(appels[1]["messages"])
    assert (await pdf.accord(client, fil, premier)).status_code == 409
    boite.send_message.assert_not_called()
    assert "envoyé" in (await pdf.accord(client, fil, carte)).json()["result"]
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.body == BREVE and envoi.to == [DESTINATAIRE]


@pytest.mark.parametrize("demande", [
    "Une ligne, Côme lit sur son téléphone. Pense aux plumes.",
    "Réponse télégraphique s’il te plaît. Il faut savoir si les plumes posent problème.",
    "sa déborde de mon écran, garde le 11, le tarif et la kestion dé plume",
])
async def test_trois_autres_formulations(client, boite, monkeypatch, demande):
    fil, _ = await proposer(client, monkeypatch, PRESSÉE)
    appels, cartes, texte = await _jouer(client, monkeypatch, demande, [
        mail(PRESSÉE[3], raccourcir=True), mail(BREVE)])
    carte = cartes["send_email"]["confirmation"]
    assert len(appels) == 2 and carte["arguments"]["body"] == BREVE
    assert {o["function"]["name"] for o in appels[1]["tools"]} == {"send_email"}
    assert "112" in str(appels[0]["messages"]) and PRESSÉE[2] not in str(appels[0]["messages"])
    assert "112" in texte and str(len(BREVE)) in texte and "62 €" in carte["arguments"]["body"]
    assert len((await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]) == 1
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("reprise", [
    mail("Trop long. " + PRESSÉE[3]),
    mail(BREVE, to="autre@exemple.test"),
    mail(BREVE, subject="Nouvel objet"),
    mail(BREVE, cc="tiers@exemple.test"),
    mail(BREVE, piece_facturation="ce_brouillon"),
    mail(BREVE.replace("62 €", "26 €")),
    mail(BREVE.replace("62 €", "62 USD")),
    mail("Oui le 11."),
    mail("<p>62 €</p>", is_html=True),
    flux_texte("C’est raccourci."),
    outils(("create_task", {"title": "Appeler Côme"})),
    outils(*[("send_email", {"to": DESTINATAIRE, "subject": OBJET, "body": BREVE})] * 2),
])
async def test_une_reprise_inutilisable_ne_change_pas_la_carte(client, boite, monkeypatch, reprise):
    await proposer(client, monkeypatch, PRESSÉE)
    appels, cartes, texte = await _jouer(client, monkeypatch, PRESSÉE[1], [
        mail(PRESSÉE[3], raccourcir=True), reprise, mail(BREVE)])
    assert len(appels) == 2 and list(cartes) == ["send_email"]
    carte = cartes["send_email"]["confirmation"]["arguments"]
    assert carte["to"] == DESTINATAIRE and carte["body"] == PRESSÉE[3] and carte["subject"] == OBJET
    assert "cc" not in carte and "raccourcir" not in carte and "piece_facturation" not in carte
    assert "134" in texte and "112" in texte and "pas réussi" in texte and "C’est raccourci" not in texte
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("options", [
    {"to": "diane@exemple.test"}, {"cc": "copie@exemple.test"}, {"subject": "Autre échange"},
])
async def test_ne_pas_comparer_avec_un_autre_mail(client, boite, monkeypatch, options):
    await proposer(client, monkeypatch, PRESSÉE)
    appels, cartes, texte = await _jouer(client, monkeypatch, PRESSÉE[1], [
        mail(PRESSÉE[3], raccourcir=True, **options), mail(BREVE)])
    assert len(appels) == 1 and "112" not in texte and "comparable" in texte
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == PRESSÉE[3]
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("oui", [False, True])
async def test_une_carte_traitee_ne_sert_pas_de_reference(client, boite, monkeypatch, oui):
    fil, carte = await proposer(client, monkeypatch, PRESSÉE)
    assert (await pdf.accord(client, fil, carte, oui)).status_code == 200
    appels, cartes, texte = await _jouer(client, monkeypatch, PRESSÉE[1], [
        mail(PRESSÉE[3], raccourcir=True), mail(BREVE)])
    assert "112" not in texte and "comparable" in texte and len(appels) == 1
    assert "raccourcir" not in cartes["send_email"]["confirmation"]["arguments"]
    assert boite.send_message.await_count == int(oui)


@pytest.mark.parametrize("corps,html", [
    (BREVE.replace("62 €", "**62 €**"), False), ("<p>" + BREVE.replace("62 €", "<b>62 €</b>") + "</p>", True),
])
async def test_la_mesure_exclut_le_balisage(client, boite, monkeypatch, corps, html):
    await proposer(client, monkeypatch, PRESSÉE)
    appels, cartes, texte = await _jouer(client, monkeypatch, PRESSÉE[1], [
        mail(corps, is_html=html, raccourcir=True), flux_texte("C’est raccourci.")])
    assert len(appels) == 1 and str(len(BREVE)) in texte and "112" in texte
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == (corps if html else BREVE)
    boite.send_message.assert_not_called()


def avec_annonce(flux):
    return flux_texte(PRESSÉE[4]).split("\n\n")[0] + "\n\n" + flux


@pytest.mark.parametrize("lecture", [True, False])
async def test_ne_pas_diffuser_une_annonce_avant_la_carte(client, boite, monkeypatch, lecture):
    from unittest.mock import AsyncMock

    fil, _ = await proposer(client, monkeypatch, PRESSÉE)
    boite.list_messages = AsyncMock(return_value=([], None))
    avant = [outils(("search_emails", {"query": "Côme"}))] if lecture else []
    _, cartes, texte = await _jouer(client, monkeypatch, PRESSÉE[1], [
        *avant, avec_annonce(mail(PRESSÉE[3])), flux_texte(PRESSÉE[4])])
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == PRESSÉE[3]
    assert "134" in texte and "112" in texte and PRESSÉE[4] not in texte
    messages = (await client.get(f"/api/chat/conversations/{fil}/messages")).json()
    assert PRESSÉE[4] not in str(messages) and "134" in str(messages)
    boite.send_message.assert_not_called()


async def test_une_reponse_ordinaire_reste_lisible_apres_une_carte(client, boite, monkeypatch):
    await proposer(client, monkeypatch, PRESSÉE)
    attendu = "La plume peut être remplacée par du crin végétal."
    _, cartes, texte = await _jouer(client, monkeypatch, "Et le crin ?", [flux_texte(attendu)])
    assert texte == attendu and cartes == {}
    boite.send_message.assert_not_called()


def test_ne_comparer_que_le_meme_compte():
    from app.services import mail_revu

    ancien = {"subject": OBJET, "to": DESTINATAIRE, "body": "Oui", "_confirmation_destination": {"account_id": "un"}}
    assert mail_revu.comparer(ancien, {**ancien, "_confirmation_destination": {"account_id": "deux"}}) is None


async def test_le_mail_bref_part_dans_le_fil_du_client(client, boite, monkeypatch):
    from tests.test_093_texte_d_un_mail import _dto

    recu = _dto("invitation", OBJET.removeprefix("Re: "), DESTINATAIRE, a=pdf.MOI, heures=24 * 45)
    boite.lire_en_tetes_suivi.return_value = ([recu], [], None)
    fil, _ = await proposer(client, monkeypatch, DICTÉE)
    _, cartes, _ = await _jouer(client, monkeypatch, DICTÉE[1], [mail(DICTÉE[3], raccourcir=True), mail(BREVE)])
    carte = cartes["send_email"]["confirmation"]
    boite.send_message.assert_not_called()
    assert "envoyé" in (await pdf.accord(client, fil, carte)).json()["result"]
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.in_reply_to == recu.message_id and envoi.reply_to_message_id == recu.id
    assert envoi.body == BREVE and envoi.subject == OBJET


async def test_un_ajout_demande_peut_allonger_la_reponse(client, boite, monkeypatch):
    await proposer(client, monkeypatch, PRESSÉE)
    appels, cartes, texte = await _jouer(client, monkeypatch, "rajoute une phrase sur les allergies", [
        mail(PRESSÉE[3], a_savoir="Il est plus court."), mail(BREVE)])
    assert len(appels) == 1 and "112" in texte and "134" in texte and "pas réussi" not in texte
    carte = cartes["send_email"]["confirmation"]["arguments"]
    assert carte["body"] == PRESSÉE[3] and carte["a_savoir"] == texte.strip()
    boite.send_message.assert_not_called()
