"""La carte et le fichier gardent le paiement inconnu dans les deux modes."""

from types import SimpleNamespace

import pytest
from app.services.providers.base import StreamEvent, ToolCall
from app.services.skills import registry
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

from tests.test_091_chemin_connecteur import cartes, moteur
from tests.test_091_classeur_de_facturation import DEMANDE, FACTURATION_AVEC_STATUT


@pytest.mark.parametrize("mode", ["outil", "tableau"])
async def test_paiement_non_renseigne(client, tmp_path, monkeypatch, mode):
    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path))
    registre = registry.SkillsRegistry()
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    tableau = (
        "\n".join("| " + ligne + " |" for ligne in FACTURATION_AVEC_STATUT.strip().splitlines()) + "\n"
    )

    async def lire(systeme, messages, outils):
        if mode == "outil":
            yield StreamEvent(
                type="tool_call",
                tool_call=ToolCall(
                    id="tableau",
                    name="generate_document",
                    arguments={"format": "xlsx", "title": "Facturation", "content": tableau},
                ),
            )
            yield StreamEvent(type="done", stop_reason="tool_calls")
        else:
            yield StreamEvent(type="text", content=tableau)
            yield StreamEvent(type="done", stop_reason="end_turn")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    moteur(monkeypatch, SimpleNamespace(stream=lire, continue_with_tool_results=suite))
    fil = (
        await client.post("/api/chat/conversations", json={"title": "Facturation fictive"})
    ).json()["id"]
    flux = await client.post(
        "/api/chat/send", json={"conversation_id": fil, "message": DEMANDE, "include_memory": False}
    )
    (carte,) = cartes(flux)
    lignes = carte["arguments"]["_apercu_classeur"]["feuilles"][0]["lignes"]
    avant = [ligne[6] for ligne in lignes[2:4]]
    assert not list(registre.output_dir.glob("*.xlsx"))
    retour = await client.post(
        "/api/chat/confirm-tool",
        json={
            "confirmation_id": carte["confirmation_id"],
            "conversation_id": fil,
            "approved": True,
        },
    )
    assert retour.json()["status"] == "executed"
    (chemin,) = registre.output_dir.glob("*.xlsx")
    livre = load_workbook(chemin)
    apres = [livre.active[f"G{i}"].value for i in (4, 5)]
    livre.close()
    assert avant == apres == ["Non renseigné"] * 2, (avant, apres)
