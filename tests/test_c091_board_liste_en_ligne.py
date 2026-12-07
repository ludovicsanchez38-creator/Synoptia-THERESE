"""0.91, point 17 quindecies, suite : le Board lit la liste en ligne de Synthetic.

Réponse de Ludo (carte val-2026-12-07-14, q3, 07/12 à 20h15) : « Lire la
liste en ligne de Synthetic, comme le chat ». Les modèles proposés à un
conseiller chez Synthetic sont ceux du sélecteur du chat : une seule lecture
partagée de GET /models, repli sur le catalogue si elle ne répond pas. Le
moteur accepte un modèle qui n'est que dans cette liste.

La sonde de dérive ne doit pas crier chaque jour : si la liste publique ne
porte aucun alias ``syn:``, les alias ne peuvent pas y être vérifiés, et leur
absence n'est pas une dérive.

Aucun appel réseau : chaque test injecte un faux client HTTP.
"""

from __future__ import annotations

import pytest

from tests.test_c090_board_cles import FakeSession, _brancher, _poser_les_cles

pytestmark = pytest.mark.cles_du_board_reelles

TOURNANT = "hf:nouveau-labo/Tournant-1"


def _liste_publique(*ids: str, sans_outils: tuple[str, ...] = ()) -> dict:
    lignes = [{"id": i, "supported_features": ["tools"]} for i in ids]
    lignes += [{"id": i, "supported_features": []} for i in sans_outils]
    return {"data": lignes}


class _Reponse:
    def __init__(self, corps):
        self.corps = corps

    def raise_for_status(self):
        return None

    def json(self):
        return self.corps


class _Client:
    def __init__(self, corps=None, erreur: Exception | None = None):
        self.corps = corps
        self.erreur = erreur
        self.urls: list[str] = []

    async def get(self, url, **_k):
        self.urls.append(url)
        if self.erreur:
            raise self.erreur
        return _Reponse(self.corps)


@pytest.fixture
def liste_en_ligne(monkeypatch):
    """Branche un faux client HTTP partout où la liste se lit ; lecture active."""
    from app.services import board as board_module

    monkeypatch.setenv("THERESE_SONDE_CATALOGUE", "on")
    # La délibération sonde aussi quand la lecture est active : état neuf.
    monkeypatch.setattr(board_module, "_etat_catalogue", {})
    monkeypatch.setattr(board_module, "_ids_sondes", {})
    monkeypatch.setattr(board_module, "_date_derniere_sonde", None)

    def poser(client: _Client) -> _Client:
        async def _donner():
            return client

        from app.routers import config as config_router
        from app.services import http_client

        monkeypatch.setattr(http_client, "get_http_client", _donner)
        monkeypatch.setattr(config_router, "get_http_client", _donner)
        return client

    return poser


class TestUneSeuleLecturePartagee:
    @pytest.mark.asyncio
    async def test_les_alias_connus_d_abord_puis_les_modeles_tournants(self):
        from app.services.modeles_catalogue import frontier
        from app.services.providers.synthetic import (
            SYNTHETIC_MODELS_URL,
            modeles_synthetic_en_ligne,
        )

        client = _Client(_liste_publique(TOURNANT, frontier("synthetic"), sans_outils=("hf:x/SansOutils",)))

        liste = await modeles_synthetic_en_ligne(client)

        assert client.urls == [SYNTHETIC_MODELS_URL]
        assert liste == [frontier("synthetic"), TOURNANT]

    @pytest.mark.asyncio
    async def test_repli_sur_le_catalogue_si_la_liste_ne_repond_pas(self):
        import httpx
        from app.services.modeles_catalogue import modeles_ordonnes
        from app.services.providers.synthetic import modeles_synthetic_en_ligne

        liste = await modeles_synthetic_en_ligne(_Client(erreur=httpx.ConnectError("hors ligne")))

        assert liste == modeles_ordonnes("synthetic")

    @pytest.mark.asyncio
    async def test_le_chat_et_le_board_proposent_la_meme_liste(self, monkeypatch, liste_en_ligne):
        from app.routers import config as config_router
        from app.services import board as board_module
        from app.services.modeles_catalogue import frontier

        liste_en_ligne(_Client(_liste_publique(frontier("synthetic"), TOURNANT)))
        _poser_les_cles(monkeypatch, ["synthetic"])
        monkeypatch.setattr(board_module, "_service_principal", lambda: "synthetic")

        chat = await config_router._available_models_for("synthetic")
        info = await board_module.fournisseurs_pour_l_ecran()

        (synthetic,) = info.disponibles
        assert [m.id for m in synthetic.modeles] == chat
        assert TOURNANT in chat
        assert synthetic.modele == frontier("synthetic")

    @pytest.mark.asyncio
    async def test_la_route_du_board_rend_la_liste_en_ligne(self, client, monkeypatch, liste_en_ligne):
        from app.services import board as board_module
        from app.services.modeles_catalogue import frontier

        liste_en_ligne(_Client(_liste_publique(frontier("synthetic"), TOURNANT)))
        _poser_les_cles(monkeypatch, ["synthetic"])
        monkeypatch.setattr(board_module, "_service_principal", lambda: "synthetic")

        reponse = await client.get("/api/board/fournisseurs")

        assert reponse.status_code == 200, reponse.text
        assert TOURNANT in [m["id"] for m in reponse.json()["disponibles"][0]["modeles"]]

    @pytest.mark.asyncio
    async def test_lecture_coupee_en_test_aucun_client_demande(self, monkeypatch):
        """THERESE_SONDE_CATALOGUE=off (posé par conftest) : catalogue seul."""
        from app.services import board as board_module
        from app.services import http_client
        from app.services.modeles_catalogue import modeles_ordonnes

        monkeypatch.setenv("THERESE_SONDE_CATALOGUE", "off")

        async def _interdit():
            raise AssertionError("aucune lecture réseau attendue")

        monkeypatch.setattr(http_client, "get_http_client", _interdit)
        _poser_les_cles(monkeypatch, ["synthetic"])
        monkeypatch.setattr(board_module, "_service_principal", lambda: "synthetic")

        info = await board_module.fournisseurs_pour_l_ecran()

        assert [m.id for m in info.disponibles[0].modeles] == modeles_ordonnes("synthetic")


class TestLeMoteurAccepteLaListeEnLigne:
    @pytest.mark.asyncio
    async def test_un_modele_tournant_est_interroge(self, monkeypatch, liste_en_ligne):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import PLANCHER_MAX_TOKENS_CONSEILLER, BoardService
        from app.services.modeles_catalogue import frontier

        liste_en_ligne(_Client(_liste_publique(frontier("synthetic"), TOURNANT)))
        _poser_les_cles(monkeypatch, ["synthetic"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="synthetic")
        # _brancher coupe la lecture des listes ; ce test la veut active.
        monkeypatch.setenv("THERESE_SONDE_CATALOGUE", "on")

        trames = [t async for t in BoardService(FakeSession()).deliberate(
            BoardRequest(
                question="Dois-je ouvrir une seconde boutique à Manosque ?",
                mode=BoardMode.CLOUD,
                fournisseurs={"analyst": "synthetic"},
                modeles={"analyst": TOURNANT},
            ),
        )]

        assert [t for t in trames if t.type == "error"] == []
        recus = [k for f, k in appels if k["model_override"] == TOURNANT]
        assert len(recus) == 1
        assert recus[0]["max_tokens_override"] == PLANCHER_MAX_TOKENS_CONSEILLER

    @pytest.mark.asyncio
    async def test_absent_des_deux_listes_le_refus_reste(self, monkeypatch, liste_en_ligne):
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService
        from app.services.error_handler import ErreurPourEcran
        from app.services.modeles_catalogue import frontier

        liste_en_ligne(_Client(_liste_publique(frontier("synthetic"))))
        _poser_les_cles(monkeypatch, ["synthetic"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="synthetic")
        monkeypatch.setenv("THERESE_SONDE_CATALOGUE", "on")

        with pytest.raises(ErreurPourEcran) as erreur:
            [t async for t in BoardService(FakeSession()).deliberate(
                BoardRequest(
                    question="Dois-je ouvrir une seconde boutique à Manosque ?",
                    mode=BoardMode.CLOUD,
                    fournisseurs={"analyst": "synthetic"},
                    modeles={"analyst": TOURNANT},
                ),
            )]

        assert TOURNANT in str(erreur.value)
        assert appels == []

    @pytest.mark.asyncio
    async def test_modele_du_catalogue_aucune_lecture_en_ligne(self, monkeypatch, liste_en_ligne):
        """Un modèle déjà au catalogue ne coûte aucun appel avant la délibération."""
        from app.models.board import BoardMode, BoardRequest
        from app.services.board import BoardService

        client = liste_en_ligne(_Client(_liste_publique()))
        monkeypatch.setenv("THERESE_SONDE_CATALOGUE", "off")
        _poser_les_cles(monkeypatch, ["synthetic"])
        appels: list[tuple[str, dict]] = []
        _brancher(monkeypatch, appels, principal_="synthetic")

        [t async for t in BoardService(FakeSession()).deliberate(
            BoardRequest(
                question="Dois-je ouvrir une seconde boutique à Manosque ?",
                mode=BoardMode.CLOUD,
                fournisseurs={"analyst": "synthetic"},
                modeles={"analyst": "hf:zai-org/GLM-5.3"},
            ),
        )]

        assert client.urls == []


class TestPasDeFausseAlerteSurLesAlias:
    @pytest.fixture
    def sonde_vierge(self, monkeypatch):
        from app.services import board as board_module

        monkeypatch.setattr(board_module, "_etat_catalogue", {})
        monkeypatch.setattr(board_module, "_ids_sondes", {})
        return board_module

    @pytest.mark.asyncio
    async def test_liste_sans_aucun_alias_syn_aucune_derive(self, sonde_vierge):
        board_module = sonde_vierge
        await board_module._sonder_un("synthetic", "sk-x", _Client(_liste_publique("hf:zai-org/GLM-5.3")))

        assert board_module.etat_catalogue("synthetic") is not True
        assert board_module.derives_connues() == {}
        assert board_module.derives_des_modeles({"synthetic": ["syn:small:text"]}) == {}
        # Un identifiant hf: reste vérifié.
        assert board_module.derives_des_modeles({"synthetic": ["hf:retire/Ancien-1"]}) == {
            "synthetic": ["hf:retire/Ancien-1"],
        }

    @pytest.mark.asyncio
    async def test_liste_avec_des_alias_l_alias_absent_reste_une_derive(self, sonde_vierge):
        board_module = sonde_vierge
        await board_module._sonder_un(
            "synthetic", "sk-x", _Client(_liste_publique("syn:small:text", "hf:zai-org/GLM-5.3")),
        )

        assert board_module.etat_catalogue("synthetic") is True
        assert board_module.derives_des_modeles({"synthetic": ["syn:large:vision"]}) == {
            "synthetic": ["syn:large:vision"],
        }
