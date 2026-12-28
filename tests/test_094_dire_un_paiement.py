"""Relecture du 28/12/2026, A5. Les mots de la personne ne refusent pas un paiement que le modèle a bien compris.

Vingt-trois phrases ordinaires sur vingt-neuf étaient refusées : tout chiffre passait pour une somme, et une date dite autrement
qu'en chiffres était remplacée par celle du jour. Nous sommes le lundi 28 décembre 2026 ; facture de 1 008 € du 1er décembre."""
from datetime import date, timedelta

import pytest
from app.routers import chat
from app.services import changements_paiements
from app.services.sommes_dictees import chiffres_dans_les_sommes

from tests.argent_094 import horloge
from tests.argent_094.gestes import (
    carte,
    changements,
    client_fictif,
    creer,
    emettre,
    get_session_context,
    ligne,
    lire,
    oui,
    poste,
)
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_cartes_voisines import demander
from tests.test_094_choix_versement import choisir
from tests.test_094_paiements import emettre as facture_du_jour
from tests.test_094_paiements import paiement


@pytest.fixture
async def facture(client, monkeypatch, tmp_path):
    poste(monkeypatch, tmp_path, jour=(2026, 12, 1))
    piece = await emettre(client, await creer(client, await client_fictif(), lignes=[ligne(prix=840.0)]))
    horloge.regler(2026, 12, 28)
    return piece


async def proposer(facture, phrase, montant=None, jour="2026-12-28", **champs):
    arguments = {"quoi": "paiement", "geste": "modifier", "cible": facture["invoice_number"], "date": jour,
                 **({"reglement_integral": True} if montant is None else {"montant": montant}), **champs}
    async with get_session_context() as session:
        await changements_paiements.verifier_dans_le_fil(arguments, phrase, session, None, None)
    return await carte(**arguments)


@pytest.mark.parametrize("phrase,montant,jour", [
    # Des chiffres qui ne sont pas des sommes.
    ("La facture 1 de Zoé Vidal est payée", None, "2026-12-28"),
    ("La facture n° 1 est payée", None, "2026-12-28"),
    ("La facture 2026-001 est réglée, 1 008 € reçus aujourd’hui", 1008, "2026-12-28"),
    ("Zoé m’a payé 400 € pour les 2 chauffe-eau", 400, "2026-12-28"),
    ("La dame du 12 rue des Lilas m’a payé 400 €", 400, "2026-12-28"),
    ("VIR SEPA VIDAL ZOE 400,00 EUR REF 88213", 400, "2026-12-28"),
    ("Zoé m’a payé en 2 chèques, 1 008 € en tout", 1008, "2026-12-28"),
    ("Zoé m’a payé 400 € à 14 h", 400, "2026-12-28"),
    ("Pour les 3 jours de chantier, Zoé vient de me donner 400", 400, "2026-12-28"),
    ("Zoé a fini par payer 400 avec 10 jours de retard", 400, "2026-12-28"),
    ("Zoé m’a filé 400 balles pour le chauffe-eau", 400, "2026-12-28"),
    ("Zoé a payé 3 factures d’un coup, dont celle-ci", None, "2026-12-28"),
    ("Encaissé 400 euros de Zoé, chèque n° 1234567", 400, "2026-12-28"),
    # Des dates dites comme on les dit.
    ("Zoé a payé 1 008 € le 24/12/26", 1008, "2026-12-24"),
    ("Zoé m’a payé 400 € le 24 déc.", 400, "2026-12-24"),
    ("Zoé m’a payé 400 € le 1er", 400, "2026-12-01"),
    ("Zoé m’a payé 400 € il y a trois jours", 400, "2026-12-25"),
    ("Zoé m’a payé 400 € ce week-end", 400, "2026-12-26"),
    ("Zoé m’a payé 400 € la veille de Noël", 400, "2026-12-24"),
    ("Zoé a réglé 400 € dimanche 27", 400, "2026-12-27"),
    # La date de la facture, une échéance, une promesse : pas la date du paiement.
    ("Zoé a payé sa facture de 1 008 € du 1er décembre", 1008, "2026-12-28"),
    ("Zoé a payé aujourd’hui la facture du 1er décembre, 1 008 €", 1008, "2026-12-28"),
    ("Zoé a payé 1 008 €, elle devait payer avant le 31 décembre", 1008, "2026-12-28"),
    ("Zoé m’a payé 400 €, le reste le 15 janvier", 400, "2026-12-28"),
    ("Zoé a payé la moitié de sa facture", 504, "2026-12-28"),
    # Relecture croisée, X13 : dix phrases ordinaires sur cinquante restaient sans carte.
    ("Zoé m’a viré 1.008 €", 1008, "2026-12-28"),
    ("Zoé m’a viré 1.008,00 euros", 1008, "2026-12-28"),
    ("Zoé a payé en CB, 1 008 €, ticket 4587", 1008, "2026-12-28"),
    ("Zoé m’a payé 400 € par virement, réf. 88213", 400, "2026-12-28"),
    ("Zoé m’a payé 400 € par virement, réf. 213", 400, "2026-12-28"),
    ("Zoé m’a payé 400 € par virement, référence VIR 88213", 400, "2026-12-28"),
    ("Zoé m’a payé 400 € et Paul 4 500 €", 400, "2026-12-28"),
    ("Zoé m’a payé la moitié de sa facture de 1 008 €", 504, "2026-12-28"),
    ("Zoé m’a payé 400 € le 24 décembre, elle réglera 608 € le 15 janvier", 400, "2026-12-24"),
])
async def test_la_carte_montre_la_somme_et_le_jour_dits(client, facture, phrase, montant, jour):
    la_carte = await proposer(facture, phrase, montant, jour)
    dit = "1\u00a0008,00" if montant in (None, 1008) else f"{montant},00"
    assert f"Reçu le {date.fromisoformat(jour):%d/%m/%Y} : {dit}" in la_carte["apres"], la_carte
    assert (await oui(la_carte))["success"]
    assert (await lire(client, facture))["versements"] == [{"date": jour, "montant": float(montant or 1008)}]


async def test_une_date_que_la_phrase_ne_chiffre_pas_se_verifie_sur_la_carte(client, facture):
    assert "Vérifie la date : jeudi 24 décembre." in (await proposer(facture, "Zoé m’a payé 400 € la veille de Noël", 400, "2026-12-24"))["a_savoir"]
    assert "Vérifie la date" not in (await proposer(facture, "Zoé m’a payé 400 € jeudi", 400, "2026-12-24")).get("a_savoir", "")


@pytest.mark.parametrize("phrase,montant,jour", [
    ("Zoé m’a payé 400 €", 400, "2021-11-05"),  # avant la facture, et jamais dit
    ("Zoé m’a payé 400 € le 24/12/2026", 400, "2026-12-28"),
    ("Zoé m’a payé 400 € hier", 400, "2026-12-28"),
    ("Zoé m’a payé 400 €", 500, "2026-12-28"),
    ("Zoé m’a donné 400 sur les 1 008 €", 500, "2026-12-28"),
    ("Zoé a payé une partie de sa facture", 504, "2026-12-28"),
    ("Zoé a payé la moitié de sa facture", 500, "2026-12-28"),
    ("Reçu 400 € de Zoé et 250 € de Paul", 400, "2026-12-28"),
    ("Zoé m’a payé 400 € et 50 € de pourboire", 400, "2026-12-28"),
    ("Zoé a payé la moitié de sa facture de 1 008 €", 500, "2026-12-28"),
    ("Zoé m’a payé 400 €, elle réglera 608 € le 15 janvier", 608, "2026-12-28"),
])
async def test_ce_qui_contredit_la_phrase_ou_la_facture_reste_refuse(client, facture, phrase, montant, jour):
    with pytest.raises(changements.Refus):
        await proposer(facture, phrase, montant, jour)


@pytest.mark.parametrize("promesse", ["elle réglera 608 € le 15 janvier", "elle paiera les 608 € restants en janvier"])
async def test_une_somme_promise_se_distingue_en_citant_le_paiement(client, facture, promesse):
    """Le moteur demande la proposition du paiement ; la donner ne suffisait pas quand la promesse portait une date."""
    phrase, recu = f"Zoé m’a payé 400 €, {promesse}", "Zoé m’a payé 400 €"
    with pytest.raises(changements.Refus, match="extrait_versement"):
        await proposer(facture, phrase, 400)
    assert "Reçu le 28/12/2026 : 400,00" in (await proposer(facture, phrase, 400, extrait_versement=recu))["apres"]
    with pytest.raises(changements.Refus):
        await proposer(facture, phrase, 608, extrait_versement=promesse if "15" in promesse else recu)


@pytest.mark.parametrize("dit,lu", [("douze cents euros", 1200), ("onze cent cinquante euros", 1150), ("mille deux cents euros", 1200)])
def test_les_centaines_au_dela_de_neuf_se_disent(dit, lu):
    assert chiffres_dans_les_sommes(dit).strip() == f"{lu},00 euros"


@pytest.mark.parametrize("phrase,autre", [("J’ai reçu 1 008 € de Zoé et 250 € de Paul", 250), ("Zoé a payé 400 sur les 1 008 €", 400)])
async def test_deux_sommes_possibles_la_personne_choisit(client, facture, phrase, autre):
    """Le modèle a retenu 1 008 €, tout ce qui reste dû. L'autre somme pourrait être le vrai versement : rien n'est présélectionné."""
    la_carte = await proposer(facture, phrase, 1008)
    choix = la_carte["_valeurs"]["choix"]
    assert "apres" not in la_carte and {o["centimes"] for o in choix.values()} == {100800, autre * 100}
    assert all(phrase in o["vue"]["extrait"] for o in choix.values())
    assert not (await oui(la_carte))["success"], "sans choix, rien ne s'enregistre"
    voulu = next(i for i, o in choix.items() if o["centimes"] == autre * 100)
    assert (await oui({**la_carte, "_versement_choisi": voulu}))["success"]
    assert (await lire(client, facture))["montant_regle"] == autre


async def test_deux_factures_citees_le_paiement_de_l_une_se_note(client, facture):
    phrase = f"{facture['invoice_number']} et FACT-2026-002 sont payées"
    assert "Payée" in (await proposer(facture, phrase))["apres"]
    with pytest.raises(changements.Refus, match="numéro de la facture"):
        await proposer(facture, "FACT-2026-002 et FACT-2026-003 sont payées")


async def test_dans_le_fil_jusqu_a_l_enregistrement(client, monkeypatch):
    piece = await facture_du_jour(echue=True)
    jour = date.today() - timedelta(days=3)
    demande = "La cliente du 12 rue des Lilas m’a payé 120 € il y a trois jours, pour ses 2 chauffe-eau"
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, paiement(piece, montant=120, date=jour.isoformat()))), flux_texte("Vérifie le paiement.")])
    affichage = cartes[OUTIL]["confirmation"]["arguments"]
    assert f"Reçu le {jour:%d/%m/%Y} : 120,00" in affichage["apres"] and "Vérifie la date" in affichage["a_savoir"]
    assert not any(cle.startswith("_") and cle != "_provenance_documents" for cle in affichage), affichage


DEUX = "Zoé m’a payé 400 € le 20 décembre et elle m’a payé 608 € le 24 décembre"


@pytest.mark.parametrize("ensemble", [True, False], ids=["meme reponse", "l'un apres l'autre"])
async def test_le_second_paiement_de_la_phrase_n_est_pas_dit_en_attente(client, facture, monkeypatch, ensemble):
    """Le modèle lisait « ce changement attend DÉJÀ la validation » pour un paiement qui n'était sur aucune carte, et annonçait les deux."""
    un, deux = ((OUTIL, {"quoi": "paiement", "geste": "modifier", "cible": facture["invoice_number"], "montant": somme, "date": jour})
                for somme, jour in ((400, "2026-12-20"), (608, "2026-12-24")))
    fil, cartes, _, appels = await demander(client, monkeypatch, DEUX, *([outils(un, deux)] if ensemble else [outils(un), outils(deux)]))
    assert len(cartes) == 1
    lu = appels[-1]["messages"][-1]["content"]
    assert "Celui-ci n’est pas préparé" in lu and "DÉJÀ" not in lu, lu
    # Le premier noté, le second a sa carte et solde la facture.
    choix = next(o["id"] for o in cartes[0]["arguments"]["_choix_versement"] if "400" in o["montant"])
    assert (await choisir(client, fil, cartes[0], choix)).json()["status"] == "executed"
    _, (suite,), _, _ = await demander(client, monkeypatch, "Et les 608 € du 24 décembre aussi", outils(deux))
    assert "Payée · Reste dû 0,00" in suite["arguments"]["apres"]


async def test_le_meme_paiement_redit_attend_deja(client, facture, monkeypatch):
    un = {"quoi": "paiement", "geste": "modifier", "cible": facture["invoice_number"], "montant": 400}
    _, cartes, _, appels = await demander(client, monkeypatch, "Zoé m’a payé 400 € aujourd’hui", outils((OUTIL, un), (OUTIL, {**un, "date": "2026-12-28"})))
    assert len(cartes) == 1 and "attend DÉJÀ" in appels[-1]["messages"][-1]["content"]


async def test_un_second_paiement_apres_une_carte_deja_posee(client, facture, monkeypatch):
    """La première carte est à l'écran et le même tour continue : même règle."""
    posee = await proposer(facture, "Zoé m’a payé 400 € le 20 décembre", 400, "2026-12-20")
    monkeypatch.setattr(chat, "cartes_soeurs", lambda *_: [("carte-1", OUTIL, posee)])
    second = {"quoi": "paiement", "geste": "modifier", "cible": facture["invoice_number"], "montant": 100, "date": "2026-12-24"}
    for appel, dit in ((second, "Celui-ci n’est pas préparé"), ({**second, "montant": 400, "date": "2026-12-20"}, "attend DÉJÀ")):
        phrase = f"Zoé m’a payé {appel['montant']} € le {appel['date'][8:]} décembre"
        _, cartes, _, appels = await demander(client, monkeypatch, phrase, outils((OUTIL, appel)))
        assert not cartes and dit in appels[-1]["messages"][-1]["content"], appels[-1]["messages"][-1]
