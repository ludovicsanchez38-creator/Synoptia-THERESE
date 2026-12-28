"""j-courrier-014. La carte suit la cible de l’outil et le carnet du fil."""

from types import SimpleNamespace

import pytest
from app.services import mail_aux_clients, workspace_tools
from app.services.tool_selection import domaines_demandes

from tests import test_094_mail_a_tous as envoi_groupe
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_mail_a_tous import (
    DEMANDE,
    DESTINATAIRES,
    MAIL,
    proposer,
)
from tests.test_094_pdf_au_mail import accord

boite, carnet = envoi_groupe.boite, envoi_groupe.carnet

DEMANDES = [
    "préviens mes clients de la fermeture de janvier (voir agenda)",
    "En janvier je m'offre enfin quelques jours et l'atelier restera fermé, j'ai marqué ça dans mon agenda. "
    "Il faudrait que chacun de mes clients reçoive un petit mail pour le savoir, tu t'en charges ?",
    "envoi un mail a tou lé clian pour dir ke je sui fermé en janvié, lé date son dan lajanda",
    "fermeture annuelle (dates à l'agenda) : un mot à chacun de mes clients",
    "Tous les hivers je ferme quelques semaines pour réviser le parc, c'est marqué dans mon agenda. "
    "L'an dernier un couple est venu pour rien, j'en étais malade. Cette fois, que toute ma clientèle le sache par mail",
    "on ferme bientot, lé date son dan lajenda, il fo ke tou mé clian soi prévenu par mail",
]


@pytest.mark.parametrize("demande", DEMANDES)
async def test_carte_sans_question_avant_l_accord(client, carnet, monkeypatch, demande):
    _, fil, carte = await proposer(client, monkeypatch, demande)
    vue = carte["arguments"]
    assert vue["_cci_ecran"]["nombre"] == 3
    assert vue["_cci_ecran"]["adresses"] == DESTINATAIRES
    assert "portee_clients" not in vue
    carnet.send_message.assert_not_called()
    assert "3 destinataires en copie cachée" in (await accord(client, fil, carte)).json()["result"]
    carnet.send_message.assert_awaited_once()
    envoi = carnet.send_message.await_args.args[0]
    assert envoi.bcc == DESTINATAIRES and not envoi.cc and not envoi.to


@pytest.mark.parametrize("demande", DEMANDES)
def test_les_trois_outils_restent_ensemble_en_petite_fenetre(demande):
    assert {"courrier", "memoire", "agenda"} <= domaines_demandes([SimpleNamespace(role="user", content=demande)])


@pytest.mark.parametrize("portee", ["selection", "aucun", "?", False, ["tous"]])
async def test_jamais_tout_le_carnet_pour_une_cible_incompatible(client, carnet, monkeypatch, portee):
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils(("send_email", {**MAIL, "portee_clients": portee})), flux_texte("À préciser.")])
    assert not cartes
    carnet.send_message.assert_not_called()


async def test_une_adresse_ne_se_change_pas_en_un_groupe(client, carnet, monkeypatch):
    demande = "Retrouve le courrier. Préviens tous mes clients ? Non, réponds juste à Alix."
    _, fil, carte = await proposer(client, monkeypatch, demande, {**MAIL, "to": DESTINATAIRES[0], "portee_clients": "selection"})
    assert "_cci_ecran" not in carte["arguments"]
    assert carte["arguments"]["to"] == DESTINATAIRES[0]
    await accord(client, fil, carte)
    carnet.send_message.assert_awaited_once()
    assert carnet.send_message.await_args.args[0].to == [DESTINATAIRES[0]]


def test_la_portee_est_annoncee_au_modele():
    champs = workspace_tools.SEND_EMAIL_TOOL["function"]["parameters"]["properties"]
    assert set(champs["portee_clients"]["enum"]) == {"tous", "selection", "aucun"}


async def test_la_garde_ne_lit_pas_la_phrase(client, carnet, monkeypatch):
    lectures = []

    def lecture_interdite(texte):
        lectures.append(texte)
        return True

    monkeypatch.setattr(mail_aux_clients, "demande_collective", lecture_interdite)
    await proposer(client, monkeypatch, DEMANDE)
    assert not lectures


@pytest.mark.parametrize("demande", [
    "Écris seulement à Noé", "Écris à tous mes clients de Volx", "Préviens tous mes clients sauf Noé",
    "Quels sont tous mes clients ?", "N'écris pas à tous mes clients",
])
async def test_le_groupe_seul_sans_portee_ne_vaut_jamais_tous(client, carnet, monkeypatch, demande):
    incomplet = {k: v for k, v in MAIL.items() if k != "portee_clients"}
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("send_email", incomplet)), flux_texte("À préciser.")])
    assert not cartes
    carnet.send_message.assert_not_called()


@pytest.mark.parametrize("demande", [
    "Changement d’horaires. Il faudrait qu’aucun de ceux qui achètent chez moi ne passe à côté.",
    "Fais circuler l’info à la clientèle au grand complet, par courrier électronique.",
    "La boutique prend des vacances. Une annonce dans la boîte de chaque personne que j’ai facturée, merci !",
])
async def test_public_du_carnet_dit_autrement(client, carnet, monkeypatch, demande):
    _, fil, carte = await proposer(client, monkeypatch, demande)
    assert carte["arguments"]["_cci_ecran"]["adresses"] == DESTINATAIRES
    carnet.send_message.assert_not_called()
    await accord(client, fil, carte)
    carnet.send_message.assert_awaited_once()
    assert carnet.send_message.await_args.args[0].bcc == DESTINATAIRES


@pytest.mark.parametrize("adresses", [
    [", ".join(DESTINATAIRES)], DESTINATAIRES, [DESTINATAIRES], ["; ".join(a.upper() for a in DESTINATAIRES)],
])
async def test_le_carnet_recolle_sans_portee_ne_part_pas_en_clair(client, carnet, monkeypatch, adresses):
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDES[3], [
        outils(*[("send_email", {"to": a, "subject": MAIL["subject"], "body": MAIL["body"]}) for a in adresses]),
        outils(("send_email", MAIL)), flux_texte("Voici la carte.")])
    assert "to=tous_mes_clients" in str(appels[1])
    fil = cartes["send_email"]["conversation_id"]
    assert len((await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]) == 1
    assert cartes["send_email"]["confirmation"]["arguments"]["_cci_ecran"]["nombre"] == 3
    carnet.send_message.assert_not_called()
