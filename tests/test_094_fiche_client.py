"""j-courrier-031. Une fiche client donne une place dans la clientèle."""

import pytest
from app.services.civilite_contact import CLIENT, noter_l_etape

from tests import test_094_mail_a_tous as groupe
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_pdf_au_mail import accord

boite = groupe.boite
DEMANDE = "fé une fiche cliant pour chakun dé 3 ki son dan se fichié"


@pytest.mark.parametrize("demande", [DEMANDE, "fais une fiche client pour chacun", "Une fiche client pour chaque nom."])
def test_le_type_de_fiche_est_explicite(demande):
    assert noter_l_etape({"last_name": "Brun"}, demande) == {"last_name": "Brun", "etape": CLIENT}


async def test_trois_cartes_et_le_mail_collectif(client, monkeypatch, boite):
    noms = ["Brun", "Vidal", "Lenoir"]
    fiches = [{"last_name": nom, "email": f"{nom.lower()}@exemple.test"} for nom in noms]
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils(*[("create_contact", fiche) for fiche in fiches]), flux_texte("Vérifie les fiches.")])
    fil = cartes["create_contact"]["conversation_id"]
    trois = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert len(trois) == 3
    for carte in trois:
        assert carte["arguments"]["etape"] == CLIENT
        assert (await accord(client, fil, carte)).status_code == 200
    relues = (await client.get("/api/memory/contacts")).json()
    assert {c["last_name"]: c["stage"] for c in relues} == dict.fromkeys(noms, "active")
    _, fil, carte = await groupe.proposer(client, monkeypatch)
    boite.send_message.assert_not_called()
    await accord(client, fil, carte)
    boite.send_message.assert_awaited_once()
    mail = boite.send_message.await_args.args[0]
    assert set(mail.bcc) == {c["email"] for c in fiches} and not mail.to and not mail.cc


@pytest.mark.parametrize("demande", [
    "Ouvre-moi leurs fiches clientes, je les appellerai demain.",
    "Il me faut une fiche-client par artisan.",
    "Tu peux remplir les fiches clien de toute la liste ?",
])
def test_une_fiche_meme_sans_verbe_de_creation(demande):
    assert noter_l_etape({}, demande) == {"etape": CLIENT}


@pytest.mark.parametrize("demande", [
    "Pas de fiche client, seulement un contact.",
    "Une fiche client potentiel pour le salon.",
    "Ouvre une fiche cliant, c’est un prospect.",
    "Sans fiche cliente, juste son nom.",
])
def test_la_reserve_de_la_personne_prime_sur_le_modele(demande):
    assert noter_l_etape({"deja_client": True}, demande) == {}


def test_le_nom_du_fichier_ne_suffit_pas():
    assert noter_l_etape({}, "[Fichiers joints: fiche client.csv] Garde ce numéro.") == {}
