"""j-factures-020. La date d'une proposition ne justifie pas la somme de l'autre."""

from datetime import date, timedelta

import pytest

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_corriger_brouillon import lire, pdf
from tests.test_094_paiements import paiement
from tests.test_094_pdf_au_mail import accord, boite  # noqa: F401
from tests.test_094_source_du_versement import _location


@pytest.mark.parametrize("recu,autre", [
    ("J’ai reçu 400 € le {jour}", "608 € viendront le {suite}"),
    ("Crédit de 400 € en banque aujourd’hui", "Leur prochain chèque de 608 € est daté du {iso}"),
    ("Le {aujourdhui} on m’a payé quatre cents euros", "Les 608 euros étaient annoncés hier"),
    ("Ça y est le {jour} les 400 € sont là", "Avant-hier on me parlait encore de 608 €"),
])
@pytest.mark.parametrize("inverse", [False, True])
@pytest.mark.parametrize("erreur", [True, False])
async def test_date_et_somme_dans_la_meme_proposition(
    client, monkeypatch, boite, recu, autre, inverse, erreur,  # noqa: F811
):
    facture = await _location()
    jour = date.today()
    suite = jour + timedelta(days=10)
    dates = {"jour": f"{jour:%d/%m/%Y}", "suite": f"{suite:%d/%m/%Y}",
             "aujourdhui": jour.isoformat(), "iso": suite.isoformat()}
    recu, autre = recu.format(**dates), autre.format(**dates)
    demande = ". ".join((autre, recu) if inverse else (recu, autre)) + "."
    arguments = paiement(facture, date=jour.isoformat(), montant=608 if erreur else 400)
    arguments["extrait_versement"] = autre if erreur else recu
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, arguments)), flux_texte("Vérifie le versement reçu.")])
    assert (await lire(facture.id)).status == "sent"
    boite.send_message.assert_not_called()
    if erreur:
        assert not cartes
        return
    assert set(cartes) == {OUTIL}
    carte = cartes[OUTIL]["confirmation"]
    fil = cartes[OUTIL]["conversation_id"]
    if dates["suite"] in autre or dates["iso"] in autre:
        assert recu in carte["arguments"]["a_savoir"]
        assert f"Reçu le {jour:%d/%m/%Y} : 400,00" in carte["arguments"]["apres"]
        assert (await accord(client, fil, carte)).status_code == 200
    else:
        # Décision de Syn du 28/12. Seule la personne distingue deux parts datées recevables.
        assert (await accord(client, fil, carte)).status_code == 422
        options = carte["arguments"]["_choix_versement"]
        assert {o["extrait"] for o in options} == {recu, autre}
        choix, = [o for o in options if o["extrait"] == recu]
        assert choix["date"] == f"{jour:%d/%m/%Y}" and choix["montant"] == "400,00\u00a0€"
        reponse = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte["confirmation_id"], "conversation_id": fil, "approved": True,
            "choix_versement": choix["id"],
        })
        assert reponse.status_code == 200
        assert f"Reçu le {jour:%d/%m/%Y} : 400,00" in reponse.json()["result"]
    piece = await lire(facture.id)
    assert (piece.montant_regle, piece.reste_du) == (400, 608)
    assert [v.date for v in piece.versements] == [jour.isoformat()]
    assert "608,00" in await pdf(facture.id)
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("citation", [True, False])
@pytest.mark.parametrize("bon_jour", [True, False])
async def test_un_seul_montant_deux_dates(client, monkeypatch, citation, bon_jour):
    facture = await _location()
    autre = "Aujourd’hui j’ai relancé le camping"
    source = "Hier la banque a crédité 400 €"
    jour = date.today() - timedelta(days=int(bon_jour))
    arguments = paiement(facture, date=jour.isoformat(), montant=400)
    if citation:
        arguments["extrait_versement"] = source
    _, cartes, _ = await _jouer(client, monkeypatch, autre + ". " + source + ".", [
        outils((OUTIL, arguments)), flux_texte("Vérifie le versement reçu.")])
    assert (await lire(facture.id)).status == "sent"
    if not bon_jour:
        assert not cartes
        return
    assert set(cartes) == {OUTIL}
    carte = cartes[OUTIL]["confirmation"]["arguments"]
    assert source in carte["a_savoir"]
    assert f"Reçu le {jour:%d/%m/%Y} : 400,00" in carte["apres"]


@pytest.mark.parametrize("recu,autre", [
    ("J’ai reçu 400 € hier", "608 € viendront demain"),
    ("Le {jour} mon relevé indique 400 €", "On reparlera des 608 € à la livraison"),
    ("Crédit du {iso} pour quatre cents euros", "Un autre virement de 608 euros est prévu"),
    ("Avant la fermeture hier on m’a donné 400", "Il y aura encore 608 à la fin"),
])
@pytest.mark.parametrize("inverse", [True, False])
@pytest.mark.parametrize("erreur", [True, False])
async def test_une_seule_somme_portant_une_date(
    client, monkeypatch, boite, recu, autre, inverse, erreur,  # noqa: F811
):
    facture = await _location()
    jour = date.today() - timedelta(days=1)
    recu = recu.format(iso=jour.isoformat(), jour=f"{jour:%d/%m/%Y}")
    demande = ". ".join((autre, recu) if inverse else (recu, autre)) + "."
    arguments = paiement(facture, date=jour.isoformat(), montant=608 if erreur else 400)
    arguments["extrait_versement"] = autre if erreur else recu
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, arguments)), flux_texte("Vérifie le versement reçu.")])
    assert (await lire(facture.id)).status == "sent"
    boite.send_message.assert_not_called()
    if erreur:
        assert not cartes
        return
    assert set(cartes) == {OUTIL}
    carte = cartes[OUTIL]["confirmation"]
    assert recu in carte["arguments"]["a_savoir"]
    assert f"Reçu le {jour:%d/%m/%Y} : 400,00" in carte["arguments"]["apres"]
    assert (await accord(client, cartes[OUTIL]["conversation_id"], carte)).status_code == 200
    relue = await lire(facture.id)
    assert (relue.montant_regle, relue.reste_du) == (400, 608)
    assert [v.date for v in relue.versements] == [jour.isoformat()]
    assert "608,00" in await pdf(facture.id)
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("contexte", ["Pointage du {jour}", "Le {jour} pour FACT-2025-012", ""])
def test_sans_autre_somme_datee_la_citation_reste_utilisable(contexte):
    from app.services.changements_paiements import verifier_demande

    jour = date.today() - timedelta(days=int(bool(contexte)))
    extrait = "Un virement de 400 € est arrivé"
    message = f"{contexte.format(jour=jour.isoformat())}. {extrait}. 608 € à venir."
    donnees = {"montant": 400, "extrait_versement": extrait, "date": jour.isoformat(), "cible": "FACT-2025-012"}
    verifier_demande(donnees, message)
    assert donnees["_source_verifiee"] == extrait
