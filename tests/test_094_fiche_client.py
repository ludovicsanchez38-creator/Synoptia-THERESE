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


REXEL = {"last_name": "Rexel", "company": "Rexel"}
DURAND = {"last_name": "Durand"}


@pytest.mark.parametrize("demande", [
    "Crée une fiche fournisseur pour Rexel et une fiche client pour Mme Durand",
    "crée une fiche fournisseur pour rexel et une fiche client pour mme durand",
    "crée une fiche fournisseur pour rexel et une fiche client pour durand",
    "J'ai un nouveau client, Mme Durand, et un nouveau fournisseur, Rexel. Range-les",
    "Mets Mme Durand dans mes clients et note Rexel, le grossiste",
    "Note Rexel, le grossiste. Mme Durand, elle, va dans mes clients",
])
def test_un_fournisseur_a_cote_d_une_cliente(demande):
    """Le mail « à tous mes clients » partait au fournisseur nommé dans la même phrase."""
    assert noter_l_etape(REXEL, demande, [DURAND]) == REXEL
    assert noter_l_etape(DURAND, demande, [REXEL]) == {**DURAND, "etape": CLIENT}


@pytest.mark.parametrize("demande", [
    "Ajoute Rexel, mon fournisseur. Et vérifie la fiche client de Mme Durand",
    "Crée la fiche de Rexel, c'est mon fournisseur, avec les mêmes rubriques que ma fiche client",
    "Ajoute Rexel, mon fournisseur, pas besoin de fiche client",
    "Ajoute Rexel, mon fournisseur, pas besoin d'une fiche client",
])
def test_la_fiche_client_d_une_autre_personne(demande):
    assert noter_l_etape(REXEL, demande) == REXEL


@pytest.mark.parametrize("demande", [
    "Fais la fiche client de Mme Durand", "Fiche client : Mme Durand", "Mme Durand, mets-la dans mes clients",
    "Ajoute Mme Durand et Paul Roy dans mes clients", "Une fiche client pour Paul Roy, Mme Durand et Léa Blanc",
    "Mme Durand, tu peux me la mettre dans mes clients ?", "Mes nouveaux clients : Roy, Blanc et Durand", "Enregistre la cliente Anne Durand", "ajoute durand à mon fichier clients",
])
def test_la_cliente_nommee_le_reste(demande):
    assert noter_l_etape(DURAND, demande) == {**DURAND, "etape": CLIENT}


async def test_le_fournisseur_ne_recoit_pas_le_mail_a_tous(client, monkeypatch, boite):
    fiches = [{**REXEL, "email": "commandes@rexel.test"}, {**DURAND, "email": "durand@exemple.test"}]
    _, cartes, _ = await _jouer(client, monkeypatch, "Crée une fiche fournisseur pour Rexel et une fiche client pour Mme Durand", [
        outils(*[("create_contact", fiche) for fiche in fiches]), flux_texte("Vérifie les fiches.")])
    fil = cartes["create_contact"]["conversation_id"]
    for carte in (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]:
        assert (await accord(client, fil, carte)).status_code == 200
    _, _, carte = await groupe.proposer(client, monkeypatch)
    assert carte["arguments"]["_cci_ecran"]["adresses"] == ["durand@exemple.test"]


TOURNURES = [
    "Ajoute {A}, mon {r}, et mets {B} dans mes clients", "Fiche client pour {B}, et {A} en simple contact", "{B} est une nouvelle cliente, {A} c'est mon {r}",
    "Crée {A} ({r}) et la fiche client de {B}", "note {A} mon {r} et {B} nouveau client", "J'ai rencontré {A} et {B}. {B} est ma nouvelle cliente, {A} un {r}",
    "Ajoute {B} à mes clients et {A} à mes contacts", "Ajoute {A} à mes contacts et {B} à mes clients", "Range {B} parmi mes clients. {A}, lui, est {r}",
    "Deux fiches : {A}, {r}, puis une fiche client pour {B}", "Une fiche client pour {B} et une fiche {r} pour {A}", "{A} est mon {r}. Fais aussi une fiche client à {B}",
    "Nouveau client : {B}. Et ajoute {A}, mon {r}", "Enregistre la cliente {B}, ainsi que {A} qui est {r}",
]
PAIRES = [
    (("Rexel", {"company": "Rexel"}), ("Mme Durand", {"last_name": "Durand"})),
    (("Paul Roy", {"first_name": "Paul", "last_name": "Roy"}), ("Léa Blanc", {"first_name": "Léa", "last_name": "Blanc"})),
    (("karim benali", {"first_name": "Karim", "last_name": "Benali"}), ("mme durand", {"last_name": "Durand"})),
    (("M. Roy", {"last_name": "Roy"}), ("SCI du Verdon", {"company": "SCI du Verdon"})),
]


@pytest.mark.parametrize("tournure", TOURNURES)
@pytest.mark.parametrize("role", ["fournisseur", "comptable"])
def test_deux_personnes_une_seule_cliente(tournure, role):
    """Tournures écrites après le code, noms de toutes formes, avec ou sans majuscules."""
    for (a, autre), (b, cliente) in PAIRES:
        phrase = tournure.format(A=a, B=b, r=role)
        assert "etape" not in noter_l_etape(autre, phrase, [cliente]), phrase
        assert noter_l_etape(cliente, phrase, [autre]).get("etape") == CLIENT, phrase
