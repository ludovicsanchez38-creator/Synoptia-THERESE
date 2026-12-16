"""D6 et R7, depuis la place du débat jusqu’au transport de chaque fournisseur."""

from unittest.mock import AsyncMock

import pytest
from app.models.board import BoardRequest
from app.services import board, consentements, llm, token_tracker
from app.services.debat import carte
from app.services.debat.appels import Appels, TourManque
from app.services.debat.fil import Fil
from app.services.modeles_catalogue import CATALOGUE, resoudre_effort

from tests.doubles_board import AVIS, VIDE_LENGTH, VIDE_STOP, DoubleBoard, Reponse


@pytest.mark.asyncio
@pytest.mark.parametrize("fournisseur", sorted(CATALOGUE))
async def test_seconde_chance_sur_chaque_transport(db_session, monkeypatch, fournisseur, caplog):
    local = fournisseur == "ollama"
    modele = CATALOGUE[fournisseur].modeles[0]
    monkeypatch.setattr(llm, "_get_api_key_from_db", lambda nom: "temoin-fictif-du-debat")
    monkeypatch.setattr(
        llm,
        "_base_url_configuree",
        lambda nom: "https://exemple.invalid/v1" if nom == "qwen" else None,
    )
    compteur = object.__new__(token_tracker.TokenTracker)
    compteur._initialized = False
    compteur.__init__()
    compteur.set_limits(token_tracker.TokenLimits())
    monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
    demande = BoardRequest(question="Ouvrir le samedi ?", mode="sovereign" if local else "cloud")
    place = dict(id="analyst", tarif_connu=board.tarif_connu_board(fournisseur, modele))
    table = carte.Table(
        demande,
        {"analyst": carte.service(fournisseur, modele, "medium")},
        board.plafonds_debat(local=local),
        dict(participants=[place], appels_max=11 if local else 25),
    )
    fil = await Fil.ouvrir("exemple", demande, table.ouverture)
    if not local:
        consentements.ouvrir_accord_debat(fil.id)
    appels = Appels(table, fil)
    double = DoubleBoard(VIDE_LENGTH, AVIS, VIDE_STOP, Reponse("", statut=400))
    async with double.client() as client:
        monkeypatch.setattr(
            "app.services.http_client.get_http_client", AsyncMock(return_value=client)
        )
        resultat = await appels.demander("analyst", "table", "Donne ton avis.", demande.question)
        assert resultat.texte == AVIS.texte
        assert len(double.appels) == 2
        with pytest.raises(TourManque, match="rien répondu"):
            await appels.demander("analyst", "relance-1", "Donne ton avis.", demande.question)
        assert len(double.appels) == 3
        with pytest.raises(TourManque, match="pas pu répondre"):
            await appels.demander("analyst", "relance-2", "Donne ton avis.", demande.question)
    assert len(double.appels) == 4
    assert {r.modele for r in double.appels} == {modele}
    assert len({r.hote for r in double.appels}) == 1
    assert [r.effort for r in double.appels] == [
        resoudre_effort(modele, effort, fournisseur)
        for effort in ("medium", "low", "medium", "medium")
    ]
    assert [e["appels"] for e in fil.evenements[1:]] == [1, 2, 3, 4]
    assert fil.evenements[1]["detail"]["analyst"]["output_tokens"] == VIDE_LENGTH.sortie
    assert "temoin-fictif-du-debat" not in str((double.journal, fil.evenements, caplog.text))


def test_abonnement_chatgpt_refuse_pour_un_conseiller(client, monkeypatch):
    config = llm.LLMConfig(llm.LLMProvider.OPENAI, "gpt-6-sol", api_key="factice")
    monkeypatch.setattr(board, "get_llm_service", lambda: llm.LLMService(config))
    transport = AsyncMock(side_effect=AssertionError("Aucun appel à la préparation"))
    monkeypatch.setattr("app.services.http_client.get_http_client", transport)
    refus = client.post(
        "/api/board/debats/preparer",
        json=dict(question="Ouvrir le samedi ?", fournisseurs={"strategist": "chatgpt"}),
    )
    assert refus.status_code == 400
    assert "ChatGPT est réservé au chat" in refus.json()["message"]
    assert not consentements.historique()
    transport.assert_not_awaited()
