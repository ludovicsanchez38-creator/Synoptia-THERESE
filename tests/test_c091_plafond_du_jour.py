"""0.91 : le plafond du jour se compte en dollars, et son refus se comprend.

Campagne des testeurs du 06/12/2026 (plan 0.91, point 17 duodecies, défaut 5 ;
rapport de Syn, `/data/campagne-personas-0901/syn/RAPPORT.md`, point 2) :
439 116 jetons d'entrée sur 500 000 après 50 minutes et 40 demandes, pour
0,46 $ dépensés. À 500 000, chaque message était refusé jusqu'à minuit avec
une phrase qui ne disait ni le chiffre, ni où relever la limite.

Le plafond du jour devient un montant (5 $ par défaut, le plan de la nuit du
06/12, section C) ; le plafond mensuel de 50 $ reste le second verrou. La
limite en jetons reste réglable (rien n'est retiré), mais son défaut ne
bloque plus une journée de travail ; l'ancien défaut de 500 000 enregistré
en base se lit comme le nouveau.
"""

from __future__ import annotations

import pytest
from app.services.token_tracker import TokenLimits, TokenTracker

MODELE = "syn:large:text"  # 0,60 $ le million en entrée


def _traceur(**limites) -> TokenTracker:
    traceur = object.__new__(TokenTracker)
    traceur._initialized = False
    traceur.__init__()
    traceur.set_limits(TokenLimits(**limites))
    return traceur


class TestUneJourneeDeTravail:
    def test_500000_jetons_ne_bloquent_plus(self):
        traceur = _traceur()
        traceur.record_usage("fil", MODELE, "synthetic", 480_000, 20_000)

        verdict = traceur.check_limits(30_000, model=MODELE, taille_message=500)

        assert verdict["allowed"], verdict
        assert not verdict["errors"]

    def test_le_releve_des_testeurs_passe_sans_avertissement(self):
        """439 116 jetons et 0,46 $ : 9 % du plafond du jour, rien à dire."""
        traceur = _traceur()
        traceur.record_usage("fil", MODELE, "synthetic", 439_116, 12_000)

        verdict = traceur.check_limits(30_000, model=MODELE, taille_message=500)

        assert verdict["allowed"] and not verdict["warnings"], verdict


class TestLePlafondDuJourEnDollars:
    def test_il_refuse_et_dit_le_chiffre_l_heure_et_le_chemin(self):
        traceur = _traceur(daily_budget_usd=0.10)
        traceur.record_usage("fil", MODELE, "synthetic", 150_000, 0)  # 0,09 $

        verdict = traceur.check_limits(30_000, model=MODELE, taille_message=500)  # + 0,018 $

        assert not verdict["allowed"]
        message = " ".join(verdict["errors"])
        assert "Plafond du jour atteint" in message
        assert "0,11 $" in message and "0,10 $" in message
        assert "minuit, heure de Paris" in message
        assert "Paramètres" in message and "Limites" in message

    def test_il_avertit_avant(self):
        traceur = _traceur(daily_budget_usd=1.00)
        traceur.record_usage("fil", MODELE, "synthetic", 1_250_000, 0)  # 0,75 $

        verdict = traceur.check_limits(100_000, model=MODELE, taille_message=500)  # + 0,06 $

        assert verdict["allowed"]
        assert any("plafond du jour" in a and "81 %" in a for a in verdict["warnings"]), verdict

    def test_un_modele_local_ne_coute_rien_et_n_est_pas_bloque(self):
        traceur = _traceur(daily_budget_usd=0.10)
        traceur.record_usage("fil", MODELE, "synthetic", 200_000, 0)  # 0,12 $

        verdict = traceur.check_limits(30_000, model="qwen3:8b", local=True, taille_message=500)

        assert verdict["allowed"], verdict

    def test_le_mois_reste_le_second_verrou(self):
        traceur = _traceur(monthly_budget_eur=0.05)
        traceur.record_usage("fil", MODELE, "synthetic", 100_000, 0)  # 0,06 $

        verdict = traceur.check_limits(1_000, model=MODELE)

        assert not verdict["allowed"]
        assert any("Budget mensuel atteint" in e for e in verdict["errors"])

    def test_le_jour_se_lit_dans_l_usage_du_jour(self):
        traceur = _traceur(daily_budget_usd=2.0)
        traceur.record_usage("fil", MODELE, "synthetic", 1_000_000, 0)  # 0,60 $

        jour = traceur.get_daily_usage()

        assert jour["daily_budget_usd"] == 2.0
        assert jour["cost_usage_pct"] == pytest.approx(30.0)


class TestLaLimiteEnJetonsReste:
    def test_une_limite_choisie_bloque_encore_et_dit_ses_chiffres(self):
        traceur = _traceur(daily_input_limit=1000)

        verdict = traceur.check_limits(1000, model="claude-sonnet-4-6")

        assert not verdict["allowed"]
        message = verdict["errors"][0]
        assert "limite quotidienne de THÉRÈSE" in message
        assert "1\u202f000" in message  # espace fine insécable
        assert "minuit, heure de Paris" in message
        assert "Paramètres" in message

    def test_les_defauts(self):
        defauts = TokenLimits()
        assert defauts.daily_budget_usd == 5.0
        assert defauts.daily_input_limit > 500_000
        assert TokenLimits.from_dict({}).to_dict() == defauts.to_dict()

    def test_l_ancien_defaut_enregistre_se_lit_comme_le_nouveau(self):
        """« Sauver » dans Paramètres enregistrait 500 000 sans que personne
        ne l'ait choisi : relu tel quel, il rebloquerait la journée."""
        assert TokenLimits.from_dict({"daily_input_limit": 500_000}).daily_input_limit == (
            TokenLimits().daily_input_limit
        )
        assert TokenLimits.from_dict({"daily_input_limit": 600_000}).daily_input_limit == 600_000

    def test_le_plafond_du_jour_est_enregistre(self):
        relu = TokenLimits.from_dict(TokenLimits(daily_budget_usd=7.5).to_dict())
        assert relu.daily_budget_usd == 7.5


class TestLesRoutes:
    @pytest.mark.asyncio
    async def test_le_plafond_du_jour_se_regle_et_se_relit(self, client):
        from app.services.token_tracker import get_token_tracker

        avant = get_token_tracker().get_limits()
        try:
            pose = await client.post("/api/escalation/limits", json={
                "max_input_tokens": 8000, "max_output_tokens": 4000,
                "daily_input_limit": 20_000_000, "daily_output_limit": 100_000,
                "monthly_budget_eur": 50.0, "daily_budget_usd": 7.5,
                "warn_at_percentage": 80,
            })
            assert pose.status_code == 200, pose.text
            assert pose.json()["daily_budget_usd"] == 7.5
            relu = await client.get("/api/escalation/limits")
            assert relu.json()["daily_budget_usd"] == 7.5
            jour = await client.get("/api/escalation/usage/daily")
            assert jour.json()["daily_budget_usd"] == 7.5
        finally:
            get_token_tracker().set_limits(avant)

    @pytest.mark.asyncio
    async def test_un_plafond_du_jour_nul_est_refuse(self, client):
        reponse = await client.post("/api/escalation/limits", json={"daily_budget_usd": 0})
        assert reponse.status_code == 422
