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


LUCIE, KARIM = {"first_name": "Lucie", "last_name": "Faure"}, {"first_name": "Karim", "last_name": "Haddad"}
ISNARD, HADDAD, PINS = {"last_name": "Isnard"}, {"last_name": "Haddad"}, {"company": "SCI Les Pins"}


@pytest.mark.parametrize(("phrase", "fiches"), [
    ("Crée les fiches clients de Mme Isnard, 3 rue Haute à Manosque, et de M. Haddad, 5 chemin Bas à Volx.", [ISNARD, HADDAD]),
    ("Ajoute à mes clients Mme Isnard (06 11 22 33 44) et M. Haddad (06 55 66 77 88).", [ISNARD, HADDAD]),
    ("Ajoute à mes clients : Mme Isnard, M. Haddad et la SCI Les Pins.", [ISNARD, HADDAD, PINS]),
    ("J'ai deux nouveaux clients : Mme Isnard, qui refait sa cuisine, et M. Haddad, pour une terrasse.", [ISNARD, HADDAD]),
    ("Ajoute à mes clients :\nMme Isnard 06 11 22 33 44\nM. Haddad 06 55 66 77 88", [ISNARD, HADDAD]),
    ("Mme Durand, pharmacienne à Manosque, et Paul Roy, mon voisin, vont dans mes clients", [DURAND, {"first_name": "Paul", "last_name": "Roy"}]),
    ("Prépare un devis pour Lucie Faure, nouvelle cliente à Volx, 3 h de pose à 50 €.", [LUCIE]),
    ("Ajoute Karim Haddad à mes clients, c'est Mme Vidal qui me l'envoie.", [KARIM]),
    ("Ajoute Karim Haddad dans mes clients, de la part de Mme Vidal.", [KARIM]),
    ("Ajoute Karim Haddad comme client pour le chantier de Volx.", [KARIM]),
])
def test_toutes_les_personnes_nommees_sont_clientes(phrase, fiches):
    """Un téléphone, une adresse ou « et la » entre deux noms : seule la première devenait cliente, et le mail à tous oubliait l'autre."""
    for fiche in fiches:
        assert noter_l_etape(fiche, phrase, [f for f in fiches if f is not fiche]).get("etape") == CLIENT, fiche


@pytest.mark.parametrize(("phrase", "autre"), [
    ("Mme Isnard dans mes clients, Sanidis dans mes fournisseurs, stp", {"company": "Sanidis"}),
    ("Mets Mme Isnard dans mes clients et M. Haddad en prospect", HADDAD),
    ("Mets Mme Isnard dans mes clients. M. Haddad n'est pas encore client", HADDAD),
    ("Mme Isnard dans mes clients. Rexel et Sanidis, mes fournisseurs, à part", {"company": "Rexel"}),
    ("Range Mme Isnard avec mes clients : c'est une nouvelle cliente. Karim Haddad est mon apprenti", KARIM),
])
def test_celle_que_la_phrase_appelle_autrement_ne_l_est_pas(phrase, autre):
    assert "etape" not in noter_l_etape(autre, phrase, [ISNARD, {"company": "Sanidis"}] if autre != {"company": "Sanidis"} else [ISNARD])
    assert noter_l_etape(ISNARD, phrase, [autre]).get("etape") == CLIENT


def test_un_prospect_a_cote_ne_retient_que_lui():
    roux = {"last_name": "Roux"}
    phrase = "Ajoute à mes clients Mme Isnard (06 11 22 33 44) et M. Haddad (06 55 66 77 88), et M. Roux en prospect"
    assert [noter_l_etape(f, phrase, [a for a in (ISNARD, HADDAD, roux) if a is not f]).get("etape") for f in (ISNARD, HADDAD, roux)] == [CLIENT, CLIENT, None]


def test_le_modele_qui_les_distingue_garde_le_dernier_mot():
    phrase = "J'ai vu Rexel et Mme Durand au salon. Mme Durand est ma nouvelle cliente"
    assert "etape" not in noter_l_etape({**REXEL, "deja_client": False}, phrase, [{**DURAND, "deja_client": True}])
    assert noter_l_etape({**HADDAD, "deja_client": False}, "Ajoute à mes clients Mme Isnard (06 11 22 33 44) et M. Haddad", [{**ISNARD, "deja_client": False}])["etape"] == CLIENT
    assert noter_l_etape({**REXEL, "deja_client": True}, "Ajoute Rexel, mon fournisseur : il m'a acheté des palettes")["etape"] == CLIENT
