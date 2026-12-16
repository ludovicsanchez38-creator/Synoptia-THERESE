"""Coûts du Board au départ de la génération, y compris sans réponse HTTP."""

import asyncio
from math import fsum

import httpx
import pytest
from app.services import http_client

from tests import test_c092_board_avis_rapide as avis
from tests import test_debat_parcours as debat
from tests.doubles_board import AVIS, HORS_GRILLE, SILENCE
from tests.test_board_traitement import _demander_arret_du_board

preparer = avis.preparer
traceur = avis.traceur
banc = debat.banc


@pytest.mark.asyncio
@pytest.mark.parametrize("etape", ["avis", "hors_grille", "synthese", "local"])
async def test_annulation_avant_le_premier_mot(client, preparer, traceur, etape):
    """Deux avis simultanés, un avis local ou la synthèse ont déjà reçu la question."""
    synthese = etape == "synthese"
    local = etape == "local"
    if synthese:
        double = await preparer(AVIS, SILENCE)
        roles = ["analyst"]
        attendus = {"analyst", "synthesis"}
    else:
        double = await preparer(SILENCE, SILENCE, local=local)
        roles = ["analyst", "strategist", "devil"]
        attendus = set(roles[:1] if local else roles[:2])
    modele = HORS_GRILLE if etape == "hors_grille" else avis.MODELE
    options = {"mode": "sovereign"} if local else {"modeles": dict.fromkeys(roles, modele)}
    transport = await http_client.get_http_client()
    arrets = []

    async def arreter():
        await double.silence.wait()
        await _demander_arret_du_board()

    async def programme(requete):
        if requete.url.path != "/api/show" and len(double.appels) + 1 == len(attendus):
            arrets.append(asyncio.create_task(arreter()))

    transport.event_hooks["request"].append(programme)
    fil = await avis._lancer(client, advisors=roles, **options)
    await asyncio.gather(*arrets)
    assert len(arrets) == 1 and len(double.appels) == len(attendus)
    assert fil[-1]["type"] == "cancelled"
    assert (await client.get("/api/board/decisions")).json() == []
    historique = traceur.get_usage_history(conversation_id="board")
    assert len(historique) == len(attendus)
    assert historique[0]["input_tokens"] > 0 and historique[0]["output_tokens"] == 0
    releves = fil[-1]["releves"]
    assert set(releves) == attendus
    for role, mesure in releves.items():
        assert mesure["local"] is local
        if etape == "hors_grille":
            assert mesure["tarif_connu"] is False and mesure["cost_eur"] is None
        else:
            assert mesure["tarif_connu"] is True
            assert mesure["cost_eur"] == 0 if local else mesure["cost_eur"] > 0
        if synthese and role == "analyst":
            assert mesure["output_tokens"] == AVIS.sortie
        else:
            assert mesure["output_tokens"] == 0
    _rapprocher(traceur, [r["cost_eur"] for r in releves.values()])
    traceur.record_usage("autre-fil", "gpt-6-sol", "openai", 10, 5)
    relecture = await client.get("/api/escalation/usage/history?conversation_id=board")
    assert relecture.status_code == 200 and relecture.json()["history"] == historique
    export = await client.get("/api/data/export")
    assert export.status_code == 200 and export.json()["board_decisions"] == []
    assert avis.TEMOIN not in export.text and avis.TEMOIN not in relecture.text
    assert export.json()["board_usage"] == {"currency": "USD", "history": historique}


def _rapprocher(compteur, couts):
    historique = compteur.get_usage_history(conversation_id="board")
    assert len(historique) == len(couts)
    total = fsum(c or 0 for c in couts)
    assert total == pytest.approx(fsum(r["cost_eur"] or 0 for r in historique))
    for cumul in (compteur.get_daily_usage(), compteur.get_monthly_usage()):
        assert cumul["cost_eur"] == pytest.approx(total)
        assert cumul["total_tokens"] == sum(r["input_tokens"] + r["output_tokens"] for r in historique)


async def _bloquer(requete):
    raise httpx.RequestError("Blocage avant remise au transport", request=requete)


@pytest.mark.asyncio
async def test_refus_sans_texte_ni_jetons_ne_cree_pas_de_depense(client, preparer, traceur, monkeypatch):
    from app.services.circuit_breaker import CircuitBreakerManager

    monkeypatch.setattr(CircuitBreakerManager, "_instance", None)
    double = await preparer(AVIS)
    transport = await http_client.get_http_client()
    transport.event_hooks["request"].append(_bloquer)
    fil = await avis._lancer(client)
    assert fil[-1]["type"] == "error" and not double.appels
    assert "La délibération est incomplète" in fil[-1]["content"]
    assert not fil[-1].get("releves")
    assert not traceur.get_usage_history(conversation_id="board")
    assert traceur.get_daily_usage()["cost_eur"] == traceur.get_monthly_usage()["cost_eur"] == 0
    _rapprocher(traceur, [])


@pytest.mark.cles_du_board_reelles
@pytest.mark.parametrize("autorises", [0, 17])
def test_debat_bloque_avant_transport(client, banc, autorises):
    """Même garde HTTPX que le banc de recette. Aucun débit pour les refus."""
    double, _, compteur = banc
    transport = http_client.get_http_client.return_value
    refus = []

    async def garde(requete):
        if len(double.appels) >= autorises:
            refus.append(requete.url.path)
            await _bloquer(requete)

    transport.event_hooks["request"].append(garde)
    identifiant, _ = debat.lancer(client)
    fil = debat.flux(client, identifiant)
    assert refus and len(double.appels) == autorises
    couts = [e for e in fil if e["type"] == "cout"]
    assert len(couts) == autorises
    assert [e["appels"] for e in couts] == list(range(1, autorises + 1))
    _rapprocher(compteur, [e["cout_usd"] for e in couts])
    assert client.get("/api/board/decisions/" + identifiant).json()["fil"] == fil
    assert client.get(f"{debat.URL}/{identifiant}/markdown").status_code == 200
