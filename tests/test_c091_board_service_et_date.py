"""0.91 : le Board part sur le service principal et connaît la date du jour.

Campagne des testeurs du 06/12/2026 (plan 0.91, point 17 duodecies, défaut 13 ;
plan de la nuit, section G) :
- Camille et Hélène n'avaient donné leur accord qu'à Mistral ; par défaut,
  l'Analyste et l'Avocat du Diable partaient chez Synthetic, dont la clé
  était présente (tourniquet de ``choix_par_defaut``).
- Chez Mistral, des conseillers proposaient des dates passées : leur
  consigne ne portait pas la date du jour (seule la synthèse la recevait).

Le service principal prend les cinq conseillers quand sa clé est saisie ;
l'écran Décision change toujours un conseiller à la main. Sans clé pour le
service principal, le tourniquet du 05/12 reste.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from tests.test_c090_board_cles import FakeLLM, FakeSession, _brancher, _poser_les_cles

pytestmark = pytest.mark.cles_du_board_reelles

_LUNDI = datetime(2026, 12, 7, 9, 30, tzinfo=timezone(timedelta(hours=1)))


class TestLeServicePrincipalParDefaut:
    def test_le_principal_prend_les_cinq_conseillers(self):
        from app.services.board import choix_par_defaut

        choix = choix_par_defaut(["mistral", "synthetic"], principal="mistral")
        assert set(choix.values()) == {"mistral"}

    def test_cinq_cles_le_principal_l_emporte_aussi(self):
        from app.services.board import choix_par_defaut

        choix = choix_par_defaut(
            ["anthropic", "openai", "grok", "mistral", "gemini"], principal="openai",
        )
        assert set(choix.values()) == {"openai"}

    def test_sans_cle_pour_le_principal_le_tourniquet_reste(self):
        from app.services.board import choix_par_defaut

        choix = {r.value: f for r, f in choix_par_defaut(["openai", "gemini"], principal="mistral").items()}
        assert choix["strategist"] == "openai"
        assert choix["visionary"] == "gemini"
        assert {choix["analyst"], choix["devil"], choix["pragmatic"]} == {"openai", "gemini"}

    @pytest.mark.asyncio
    async def test_l_ecran_recoit_le_principal_pour_chacun(self, client, monkeypatch):
        from app.services import board as board_module

        _poser_les_cles(monkeypatch, ["mistral", "synthetic"])
        monkeypatch.setattr(
            board_module, "get_llm_service",
            lambda: SimpleNamespace(config=SimpleNamespace(provider=SimpleNamespace(value="mistral"))),
        )
        reponse = await client.get("/api/board/fournisseurs")
        assert reponse.status_code == 200, reponse.text
        assert set(reponse.json()["par_defaut"].values()) == {"mistral"}

    @pytest.mark.asyncio
    async def test_le_cas_de_camille_personne_ne_part_chez_synthetic(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService

        _poser_les_cles(monkeypatch, ["mistral", "synthetic"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="mistral")

        trames = [t async for t in BoardService(FakeSession()).deliberate(
            BoardRequest(question="Dois-je embaucher mon apprentie en CDI ?", mode=BoardMode.CLOUD),
        )]

        assert sorted(f for f, _ in appels) == ["mistral"] * 5
        assert {t.provider for t in trames if t.type == "advisor_start"} == {"mistral"}

    @pytest.mark.asyncio
    async def test_un_choix_de_l_ecran_l_emporte_toujours(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService

        _poser_les_cles(monkeypatch, ["mistral", "synthetic"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="mistral")

        [t async for t in BoardService(FakeSession()).deliberate(BoardRequest(
            question="Dois-je embaucher mon apprentie en CDI ?", mode=BoardMode.CLOUD,
            fournisseurs={"devil": "synthetic"},
        ))]

        assert sorted(f for f, _ in appels) == ["mistral"] * 4 + ["synthetic"]


class TestLaDateDuJour:
    def test_la_consigne_porte_la_date_du_poste(self, monkeypatch):
        from app.services import board as board_module

        monkeypatch.setattr(board_module, "_maintenant_du_poste", lambda: _LUNDI)
        consigne = board_module._consigne_du_conseiller("Tu es l'Analyste.", "Profil : Camille.")

        assert consigne.startswith("Tu es l'Analyste.")
        assert "lundi 7 décembre 2026" in consigne
        assert "2026-12-07" in consigne
        assert consigne.endswith("Profil : Camille.")

    def test_sans_profil_la_date_est_la(self, monkeypatch):
        from app.services import board as board_module

        monkeypatch.setattr(board_module, "_maintenant_du_poste", lambda: _LUNDI)
        assert "2026-12-07" in board_module._consigne_du_conseiller("Tu es l'Analyste.", "")

    @pytest.mark.asyncio
    async def test_chaque_conseiller_recoit_la_date(self, monkeypatch):
        from app.models.board import BoardMode, BoardRequest
        from app.services import board as board_module
        from app.services.board import BoardService

        consignes: list[str] = []

        class FakeQuiLit(FakeLLM):
            def prepare_context(self, messages, system_prompt=None):
                consignes.append(system_prompt or "")
                return super().prepare_context(messages, system_prompt=system_prompt)

        _poser_les_cles(monkeypatch, ["mistral"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels)
        monkeypatch.setattr(board_module, "get_llm_service_for_provider", lambda f, **_k: FakeQuiLit(f))
        monkeypatch.setattr(board_module, "_maintenant_du_poste", lambda: _LUNDI)

        [t async for t in BoardService(FakeSession()).deliberate(
            BoardRequest(question="Faut-il ouvrir un second atelier ?", mode=BoardMode.CLOUD),
        )]

        assert len(consignes) == 5
        assert all("2026-12-07" in c and "lundi 7 décembre 2026" in c for c in consignes), consignes
