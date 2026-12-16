"""D5, R3 et R4. Les plafonds du débat survivent au redémarrage, sans toucher au Bot."""

import json

import pytest
from app.models.database import get_sync_session
from app.models.entities import Preference
from app.services import board, token_tracker
from app.services.token_tracker import TokenLimits
from sqlmodel import select

pytestmark = pytest.mark.asyncio
ROUTE = "/api/escalation/limits/debat"
DEFAUTS = {
    "cloud": {"plafond_usd": 3.0, "duree_s": 900, "replique_s": 210},
    "local": {"duree_s": 900, "replique_s": 210},
}
CHOIX = {
    "cloud": {"plafond_usd": 0.05, "duree_s": 300, "replique_s": 45},
    "local": {"duree_s": 1800, "replique_s": 270},
}


async def test_defauts_et_relecture_par_le_moteur_avant_ouverture_des_parametres(client, monkeypatch):
    reponse = await client.get(ROUTE)
    assert reponse.status_code == 200 and reponse.json() == DEFAUTS
    pose = await client.post(ROUTE, json=CHOIX)
    assert pose.status_code == 200 and pose.json() == CHOIX
    # Une nouvelle instance ne doit pas dépendre du GET de l'écran.
    monkeypatch.setattr(token_tracker, "_token_tracker", None)
    monkeypatch.setattr(token_tracker.TokenTracker, "_instance", None)
    cloud = board.plafonds_debat(local=False)
    local = board.plafonds_debat(local=True)
    assert (cloud.plafond_usd, cloud.duree_s, cloud.replique_s) == (0.05, 300, 45)
    assert (local.duree_s, local.replique_s) == (1800, 270)
    assert (await client.get(ROUTE)).json() == CHOIX


async def test_budget_du_bot_et_debat_independants_dans_les_deux_sens(client, monkeypatch):
    monkeypatch.setattr(token_tracker, "_token_tracker", None)
    monkeypatch.setattr(token_tracker.TokenTracker, "_instance", None)
    general = TokenLimits(daily_budget_usd=7.5, monthly_budget_eur=61).to_dict()
    assert (await client.post("/api/escalation/limits", json=general)).status_code == 200
    assert (await client.post(ROUTE, json=CHOIX)).status_code == 200
    with get_sync_session() as session:
        pref = session.exec(select(Preference).where(Preference.key == "token_limits")).one()
        assert json.loads(pref.value) == general
        assert all(type(v) in (int, float) for v in general.values())
    general["daily_budget_usd"] = 8.5
    assert (await client.post("/api/escalation/limits", json=general)).status_code == 200
    assert (await client.get(ROUTE)).json() == CHOIX
    assert token_tracker.get_token_tracker().get_limits().daily_budget_usd == 8.5


@pytest.mark.parametrize(("mode", "champ", "valeur"), [
    ("cloud", "plafond_usd", 0), ("cloud", "plafond_usd", "Infinity"),
    ("cloud", "replique_s", 19), ("local", "replique_s", 0),
    ("local", "duree_s", -1), ("local", "duree_s", 30.5),
])
async def test_refus_sans_ecraser_les_valeurs_sauvees(client, mode, champ, valeur):
    assert (await client.post(ROUTE, json=CHOIX)).status_code == 200
    invalide = {**CHOIX, mode: {**CHOIX[mode], champ: valeur}}
    assert (await client.post(ROUTE, json=invalide)).status_code == 422
    assert (await client.get(ROUTE)).json() == CHOIX


@pytest.mark.parametrize("route", ["status", "usage/daily", "usage/monthly", "usage/stats"])
async def test_cumul_illisible_dans_les_reglages_ne_vaut_pas_zero(client, monkeypatch, tmp_path, route):
    """Le chemin indiqué par le refus du Board doit signaler la panne, lui aussi."""
    fichier = tmp_path / "usage.json"
    monkeypatch.setattr(token_tracker.TokenTracker, "_fichier_usage", staticmethod(lambda: fichier))
    monkeypatch.setattr(token_tracker.TokenTracker, "_instance", None)
    monkeypatch.setattr(token_tracker, "_token_tracker", None)
    fichier.write_text("{", encoding="utf-8")
    chemin = "/api/escalation/" + route
    refus = await client.get(chemin)
    assert refus.status_code == 503
    assert refus.json() == {
        "code": "HTTP_ERROR", "message": "Impossible de lire tes dépenses. Réessaie dans un instant.",
    }
    assert str(fichier) not in refus.text
    # Le réglage du débat est indépendant du fichier de consommation.
    assert (await client.get(ROUTE)).json() == DEFAUTS
    compteur = token_tracker.get_token_tracker()
    fichier.write_text(json.dumps({
        "today_date": compteur._today_date, "today_cost": 0.01,
        "current_month": compteur._current_month, "month_cost": 0.02,
    }), encoding="utf-8")
    suite = await client.get(chemin)
    assert suite.status_code == 200
    valeurs = suite.json()
    if route in ("usage/daily", "usage/monthly"):
        assert valeurs["cost_usd"] == (0.01 if route == "usage/daily" else 0.02)
    else:
        suffixe = "_usage" if route == "status" else ""
        assert valeurs["daily" + suffixe]["cost_eur"] == 0.01
        assert valeurs["monthly" + suffixe]["cost_eur"] == 0.02
