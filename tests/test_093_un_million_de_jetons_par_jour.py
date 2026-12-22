"""0.93 (décision de Ludo du 22/12) : un million de jetons rédigés par jour, et les 5 $ arrêtent la journée.

À 100 000, une journée chargée s'arrêtait vers 0,40 $, bien avant le plafond choisi en 0.91.
"""

import json

import pytest
from app.models.database import get_session_context
from app.models.entities import Preference
from app.services.token_tracker import TokenLimits, TokenTracker, get_token_tracker
from sqlalchemy import select

MODELE = "mistral-5-0-flash"
ANCIENS = {"max_input_tokens": 8000, "max_output_tokens": 4000, "daily_input_limit": 20_000_000,
           "daily_output_limit": 100_000, "monthly_budget_eur": 50.0, "daily_budget_usd": 5.0, "warn_at_percentage": 80}


def _compteur() -> TokenTracker:
    compteur = object.__new__(TokenTracker)
    compteur._initialized = False
    compteur.__init__()
    compteur.set_limits(TokenLimits())
    return compteur


def _verdict(compteur, **options):
    return compteur.check_limits(input_tokens=100, output_tokens=0, model=MODELE, provider="mistral", **options)


def test_cent_mille_jetons_n_arretent_plus_la_journee():
    compteur = _compteur()
    compteur._today_output, compteur._today_cost = 400_000, 1.6
    assert _verdict(compteur) == {"allowed": True, "warnings": [], "errors": []}


def test_les_cinq_dollars_l_arretent_et_disent_quand_ca_repart():
    compteur = _compteur()
    compteur._today_output, compteur._today_cost = 400_000, 5.0
    verdict = _verdict(compteur)
    assert verdict["allowed"] is False
    erreur, = verdict["errors"]
    assert "Plafond du jour atteint" in erreur and "5,00 $" in erreur and "minuit, heure de Paris" in erreur


@pytest.mark.parametrize("options", [{}, {"board": True}])
def test_le_million_atteint_se_dit_aussi(options):
    compteur = _compteur()
    compteur._today_output = 1_000_000
    verdict = _verdict(compteur, **options)
    assert verdict["allowed"] is False
    assert any("1\u202f000\u202f000 jetons sur 1\u202f000\u202f000 rédigés aujourd'hui" in e and "minuit, heure de Paris" in e
               for e in verdict["errors"])


def test_sans_fournisseur_nomme_le_message_reste_le_meme():
    compteur = _compteur()
    compteur._today_output = 1_000_000
    erreur, = compteur.check_limits(input_tokens=1, output_tokens=1, model=MODELE)["errors"]
    assert "rédigés aujourd'hui" in erreur and "tokens" not in erreur


def test_l_ancien_defaut_enregistre_suit_le_nouveau_mais_pas_un_choix():
    assert TokenLimits.from_dict(ANCIENS).daily_output_limit == 1_000_000
    assert TokenLimits.from_dict({**ANCIENS, "daily_output_limit": 250_000}).daily_output_limit == 250_000
    assert TokenLimits.from_dict({}).daily_output_limit == 1_000_000


async def test_cent_mille_choisi_depuis_reste_cent_mille(client):
    """Qui veut vraiment 100 000 les garde, même après un redémarrage."""
    avant = get_token_tracker().get_limits()
    try:
        assert (await client.post("/api/escalation/limits", json=ANCIENS)).status_code == 200
        assert (await client.get("/api/escalation/limits")).json()["daily_output_limit"] == 100_000
        redemarre = _compteur()
        redemarre._limites_chargees = False
        assert redemarre.get_limits().daily_output_limit == 100_000
        assert (await client.post("/api/escalation/limits", json={})).json()["daily_output_limit"] == 1_000_000
        async with get_session_context() as session:
            for cle in ("token_limits_choisies", "token_limits"):
                await session.delete((await session.execute(select(Preference).where(Preference.key == cle))).scalar_one())
            await session.flush()
            session.add(Preference(key="token_limits", value=json.dumps(ANCIENS), category="llm"))
        # Une base d'avant la 0.93 : le bouton « Sauver » y avait figé l'ancien défaut.
        assert (await client.get("/api/escalation/limits")).json()["daily_output_limit"] == 1_000_000
    finally:
        get_token_tracker().set_limits(avant)
