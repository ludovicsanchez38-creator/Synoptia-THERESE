"""Rejeu du fil commun à la salle et au journal, sans démarrer le moteur."""

import json
from datetime import datetime
from pathlib import Path

from app.models.board import AdvisorRole, BoardSynthesis

EXEMPLE = Path(__file__).parent / "fixtures" / "board" / "exemple-debat.jsonl"


def test_rejeu_du_debat_cloud() -> None:
    fil = [json.loads(ligne) for ligne in EXEMPLE.read_text(encoding="utf-8").splitlines()]
    assert [e["seq"] for e in fil] == list(range(1, len(fil) + 1))
    dates = [datetime.fromisoformat(e["t"]) for e in fil]
    assert all(t.utcoffset() is not None for t in dates)
    assert dates == sorted(dates)
    ouverture = fil[0]
    assert ouverture["type"] == "ouverture"
    assert ouverture["mode"] == "cloud" and ouverture["recherche_web"]
    assert ouverture["appels_max"] == 25 and ouverture["plafond_usd"] == 3
    conseillers = [role.value for role in AdvisorRole]
    places = ouverture["participants"]
    assert [p["id"] for p in places] == ["therese", *conseillers]
    assert [p["place"] for p in places] == list(range(6))
    assert all(p["present"] and p["fournisseur"] and p["modele"] for p in places)
    assert fil[-1]["type"] == "fin" and fil[-1]["raison"] == "termine"

    paroles = [e for e in fil if e["type"] == "parole"]
    assert sorted(e["agent"] for e in paroles if e["tour"] == "table") == sorted(conseillers)
    assert all(0 < len(e["texte"]) <= 1200 for e in paroles)
    intervention, = [e for e in fil if e["type"] == "intervention"]
    assert intervention["agent"] == "vous" and "Avocat du diable" in intervention["texte"]
    precedent = None
    for tour in ("relance-1", "relance-2"):
        mains = [e for e in fil if e["type"] == "main" and e["tour"] == tour]
        assert {e["agent"] for e in mains} == set(conseillers)
        levees = {e["agent"] for e in mains if e["levee"] and e["raison"]}
        choix = [e for e in fil if e["type"] == "donne_parole" and e["tour"] == tour]
        assert 1 <= len(choix) <= 3
        assert {e["agent"] for e in choix} <= levees
        assert choix[0]["agent"] != precedent
        precedent = choix[-1]["agent"]
        if tour == "relance-2":
            assert choix[0]["agent"] == "devil" and intervention["seq"] < mains[0]["seq"]
        assert all(e["repond_a"] in [*conseillers, "vous"] for e in paroles if e["tour"] == tour)
    incident, = [e for e in fil if e["type"] == "erreur"]
    assert incident["agent"] == "strategist" and not incident["ecarte"]
    assert paroles[-1]["agent"] == "therese" and paroles[-1]["tour"] == "synthese"
    synthese = BoardSynthesis.model_validate(paroles[-1]["synthese"])
    assert synthese.confidence and synthese.recommendation in paroles[-1]["texte"]
    assert "Stratège" in paroles[-1]["texte"]


def test_cout_par_appel_et_tarif_inconnu() -> None:
    fil = [json.loads(ligne) for ligne in EXEMPLE.read_text(encoding="utf-8").splitlines()]
    tarifs = {p["id"]: p["tarif_connu"] for p in fil[0]["participants"]}
    assert not tarifs["visionary"]
    totaux = {agent: 0.0 if connu else None for agent, connu in tarifs.items()}
    appels = 0
    for i, evenement in enumerate(fil):
        if evenement["type"] != "cout":
            continue
        appels += 1
        agent = evenement["agent"]
        assert evenement["appels"] == appels
        assert (agent, evenement["tour"]) == (fil[i + 1]["agent"], fil[i + 1]["tour"])
        assert evenement["tarif_connu"] == tarifs[agent]
        if tarifs[agent]:
            totaux[agent] = round(totaux[agent] + evenement["cout_usd"], 6)
        else:
            assert evenement["cout_usd"] is None
        assert evenement["detail"] == {
            cle: {"cout_usd": total, "tarif_connu": tarifs[cle]} for cle, total in totaux.items()
        }
        assert evenement["total_usd"] == round(sum(v for v in totaux.values() if v is not None), 6)
    # Ouverture, cinq avis, dix mains, deux choix, cinq prises de parole (dont la panne), synthèse.
    assert appels == 1 + 5 + 10 + 2 + 5 + 1 <= fil[0]["appels_max"]
