"""j-integration-033. Deux dates admissibles ne prouvent pas quelle somme est arrivée."""

from datetime import date, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Invoice
from app.services.tool_confirmations import arguments_en_attente

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, confirmer, outils
from tests.test_094_corriger_brouillon import lire, pdf
from tests.test_094_paiements import paiement, verser
from tests.test_094_pdf_au_mail import accord, boite  # noqa: F401
from tests.test_094_source_du_versement import _location

JOUR = date.today()
HIER = JOUR - timedelta(days=1)
RECU = "J’ai encaissé 400 € hier"
PROMESSE = "Les 608 € promis pour aujourd’hui manquent toujours"


async def proposer(client, monkeypatch, facture, demande, montant=608, jour=JOUR, **ajouts):
    geste = paiement(facture, montant=montant, date=jour.isoformat(), **ajouts)
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, geste)), flux_texte("Vérifie le versement.")])
    assert set(cartes) == {OUTIL}
    return cartes[OUTIL]["conversation_id"], cartes[OUTIL]["confirmation"]


async def choisir(client, fil, carte, choix, **ajouts):
    return await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "conversation_id": fil, "approved": True,
        "choix_versement": choix, **ajouts,
    })


@pytest.mark.parametrize("recu,promesse,inverse", [
    (RECU, PROMESSE, False),
    ("Mon relevé du {hier} confirme 400 € de leur part", "Le {jour} ils annoncent encore 608 € pour bientôt", True),
    ("400 € crédités le {hier}", "L’échéance de 608 € du {jour} est toujours impayée", False),
    ("On a reçu 400 € le {hier}", "Pour les 608 € attendus le {jour} rien sur le compte", True),
])
@pytest.mark.parametrize("inversion", [True, False])
async def test_quatre_inversions_et_quatre_propositions_justes(
    client, monkeypatch, boite, recu, promesse, inverse, inversion,  # noqa: F811
):
    facture = await _location()
    dates = dict(hier=f"{HIER:%d/%m/%Y}", jour=f"{JOUR:%d/%m/%Y}")
    recu, promesse = recu.format(**dates), promesse.format(**dates)
    extraits = [promesse, recu] if inverse else [recu, promesse]
    demande = ". ".join(extraits) + ". Note uniquement ce qui est arrivé."
    fil, carte = await proposer(
        client, monkeypatch, facture, demande, 608 if inversion else 400, JOUR if inversion else HIER,
        extrait_versement=promesse if inversion else recu, choix_versement="imposé", _choix_versement="imposé",
    )
    assert (await accord(client, fil, carte)).status_code == 422
    vue = carte["arguments"]
    assert "Reçu le" not in str(vue) and "imposé" not in str(vue)
    assert not {"_valeurs", "_cible", "choix_versement"} & vue.keys()
    options = vue["_choix_versement"]
    assert [o["extrait"] for o in options] == extraits
    bon, autre = options[::-1] if inverse else options
    assert (bon["montant"], bon["date"], bon["reste"]) == ("400,00\u00a0€", dates["hier"], "608,00\u00a0€")
    assert (autre["montant"], autre["date"], autre["reste"]) == ("608,00\u00a0€", dates["jour"], "400,00\u00a0€")
    assert bon["id"] and bon["id"] != autre["id"]
    for faux in (True, 0, "0", "inconnu", bon, None):
        assert (await choisir(client, fil, carte, faux, accord_tache=True)).status_code == 422
    assert not (await lire(facture.id)).versements
    retour = await client.get(f"/api/chat/conversations/{fil}/confirmations")
    assert retour.json()["confirmations"] == [carte]
    reponse = await choisir(client, fil, carte, bon["id"], montant=608, date=str(JOUR), reste=400)
    assert reponse.status_code == 200 and reponse.json()["status"] == "executed"
    assert f"Reçu le {dates['hier']} : 400,00" in reponse.json()["result"]
    assert "Reste dû 608,00" in reponse.json()["result"]
    assert (await choisir(client, fil, carte, autre["id"])).status_code == 404
    piece = await lire(facture.id)
    assert (piece.montant_regle, piece.reste_du) == (400, 608)
    assert [(v.date, v.montant) for v in piece.versements] == [(str(HIER), 400)]
    papier = await pdf(facture.id)
    assert "400,00" in papier and "608,00" in papier
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("cas", ["annuler", "version", "reste", "autre carte"])
async def test_choix_limite_a_la_carte_et_a_sa_version(client, monkeypatch, cas):
    facture = await _location()
    demande = f"{RECU}. {PROMESSE}."
    fil, carte = await proposer(client, monkeypatch, facture, demande)
    interne = arguments_en_attente(carte["confirmation_id"], fil=fil)
    assert not (await confirmer(interne))["success"]
    choix = carte["arguments"]["_choix_versement"][1]["id"]
    if cas == "autre carte":
        second_fil, seconde = await proposer(client, monkeypatch, facture, demande)
        assert (await choisir(client, second_fil, seconde, choix)).status_code == 422
        assert (await accord(client, second_fil, seconde, False)).json()["status"] == "cancelled"
    if cas in ("annuler", "autre carte"):
        assert (await accord(client, fil, carte, False)).json()["status"] == "cancelled"
        assert (await choisir(client, fil, carte, choix)).status_code == 404
    else:
        if cas == "version":
            async with get_session_context() as session:
                piece = await session.get(Invoice, facture.id)
                piece.updated_at += timedelta(seconds=1)
                await session.commit()
        else:
            assert (await verser(client, facture, 100, reste=1008)).status_code == 200
        refuse = await choisir(client, fil, carte, choix)
        assert "a changé" in refuse.json()["result"]
    apres = await lire(facture.id)
    assert [v.montant for v in apres.versements] == ([100] if cas == "reste" else [])
    assert apres.reste_du == (908 if cas == "reste" else 1008)


@pytest.mark.parametrize("premier,second,montant,jour,choix", [
    ("Au pointage hier on attendait encore 400,50 €", "Ce matin du {jour} le crédit est de 607,50 €", 400.50, HIER, 1),
    ("Le {hier} la caisse a pris quatre cents euros", "Aujourd’hui on espère toujours les six cent huit euros", 608, JOUR, 0),
    ("Les 608 € du {jour} sont une prévision", "Le {jour} il n’est rentré que 400 €", 608, JOUR, 1),
])
@pytest.mark.usefixtures("boite")
async def test_trois_formulations_apres_le_code(client, monkeypatch, premier, second, montant, jour, choix):
    facture = await _location()
    dates = dict(hier=HIER.isoformat(), jour=f"{JOUR:%d/%m/%Y}")
    extraits = [premier.format(**dates), second.format(**dates)]
    fil, carte = await proposer(client, monkeypatch, facture, " ; ".join(extraits), montant, jour)
    options = carte["arguments"]["_choix_versement"]
    assert [o["extrait"] for o in options] == extraits
    assert (await choisir(client, fil, carte, options[choix]["id"])).status_code == 200
    piece = await lire(facture.id)
    recu, reste = (607.50, 400.50) if montant == 400.50 else (400, 608)
    assert (piece.montant_regle, piece.reste_du) == (recu, reste)
    assert [(v.date, v.montant) for v in piece.versements] == [(str(JOUR if choix else HIER), recu)]
    assert f"{reste:.2f}".replace(".", ",") in await pdf(facture.id)


@pytest.mark.parametrize("suite", ["", " Il reste 608 €.", " Il viendra encore 608 €.", " Le {demain} ils verseront 608 €."])
async def test_un_seul_versement_admissible_garde_un_seul_clic(client, monkeypatch, suite):
    facture = await _location()
    demande = RECU + "." + suite.format(demain=JOUR + timedelta(days=1))
    fil, carte = await proposer(client, monkeypatch, facture, demande, 400, HIER, extrait_versement=RECU)
    assert "_choix_versement" not in carte["arguments"]
    assert "Reçu le" in carte["arguments"]["apres"]
    assert (await accord(client, fil, carte)).status_code == 200
    piece = await lire(facture.id)
    assert [(v.date, v.montant) for v in piece.versements] == [(str(HIER), 400)]
    assert piece.reste_du == 608


@pytest.mark.parametrize("demande", [
    "Hier, la banque a crédité 400 €. Aujourd’hui, on attend toujours 608 €.",
    "Hier 400 € sur mon relevé et aujourd’hui les 608 € manquent.",
    "J’ai encaissé 400 € hier et les 608 € promis pour aujourd’hui manquent toujours.",
    "Hier, le virement de 400 € est arrivé, aujourd’hui les 608 € manquent.",
])
async def test_les_dates_restent_liees_aux_sommes_dans_la_dictee(client, monkeypatch, demande):
    facture = await _location()
    fil, carte = await proposer(client, monkeypatch, facture, demande)
    a, b = carte["arguments"]["_choix_versement"]
    assert a["date"] == f"{HIER:%d/%m/%Y}" and "400" in a["montant"] and "400" in a["extrait"]
    assert b["date"] == f"{JOUR:%d/%m/%Y}" and "608" in b["montant"] and "608" in b["extrait"]
    assert a["extrait"] in demande and b["extrait"] in demande
    assert (await accord(client, fil, carte)).status_code == 422
    assert (await choisir(client, fil, carte, a["id"])).status_code == 200
    assert [(v.date, v.montant) for v in (await lire(facture.id)).versements] == [(str(HIER), 400)]


async def test_meme_somme_deux_dates_et_un_total_hors_choix(client, monkeypatch):
    facture = await _location()
    demande = "Sur 1 008 € au total. Virement de 504 € hier. Aujourd’hui on attend encore 504 €."
    fil, carte = await proposer(client, monkeypatch, facture, demande, 504)
    hier, ce_jour = carte["arguments"]["_choix_versement"]
    assert hier["montant"] == ce_jour["montant"] == "504,00\u00a0€"
    assert (hier["date"], ce_jour["date"]) == (f"{HIER:%d/%m/%Y}", f"{JOUR:%d/%m/%Y}")
    assert (await accord(client, fil, carte)).status_code == 422
    assert (await choisir(client, fil, carte, hier["id"])).status_code == 200
    assert [(v.date, v.montant) for v in (await lire(facture.id)).versements] == [(str(HIER), 504)]


@pytest.mark.parametrize("champ", ["reste", "date", "montant"])
async def test_recontrole_du_detail_affiche_au_clic(client, monkeypatch, champ):
    facture = await _location()
    fil, carte = await proposer(client, monkeypatch, facture, f"{RECU}. {PROMESSE}.")
    choix = carte["arguments"]["_choix_versement"][0]["id"]
    interne = arguments_en_attente(carte["confirmation_id"], fil=fil)
    interne["_valeurs"]["choix"][choix]["vue"][champ] = "valeur périmée"
    reponse = await choisir(client, fil, carte, choix)
    assert "a changé" in reponse.json()["result"]
    assert not (await lire(facture.id)).versements


@pytest.mark.parametrize("demande,champ", [
    ("400 € hier sur le relevé. Aujourd’hui rien pour les 608 €.", "choix_versement"),
    ("Les 400 € ont été pointés hier. Les 608 € manquent aujourd’hui.", "_choix_versement"),
    ("Hier le compte a pris 400 €. Ce jour, aujourd’hui, on attend 608 €.", "choix_versement"),
])
async def test_refuser_la_preselection_sans_priver_la_personne_du_choix(client, monkeypatch, demande, champ):
    facture = await _location()
    fil, carte = await proposer(client, monkeypatch, facture, demande, **{champ: "intrus"})
    vue = carte["arguments"]
    assert "choix du versement" in vue["a_savoir"] and "refusé" in vue["a_savoir"]
    assert "intrus" not in str(vue)
    premier, autre = vue["_choix_versement"]
    assert premier["id"] != autre["id"]
    assert (await accord(client, fil, carte)).status_code == 422
    assert (await choisir(client, fil, carte, "intrus")).status_code == 422
    assert not (await lire(facture.id)).versements
    assert (await choisir(client, fil, carte, premier["id"])).status_code == 200
    assert (await lire(facture.id)).reste_du == 608


@pytest.mark.parametrize("champ", ["choix_versement", "_choix_versement", "notes"])
async def test_le_champ_indu_est_nomme_sur_un_versement_simple(client, champ):
    from app.services import changements

    from tests.test_093_changer_depuis_la_conversation import preparer

    facture = await _location()
    with pytest.raises(changements.Refus, match=champ):
        await preparer(**paiement(facture, montant=400, date=HIER.isoformat(), **{champ: "intrus"}))
    assert not (await lire(facture.id)).versements
