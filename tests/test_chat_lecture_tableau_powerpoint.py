"""Le chat lit les cellules d’un tableau d’une présentation jointe."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from app.routers import chat
from app.services import indexation
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.providers.openai import OpenAIProvider
from pptx import Presentation
from pptx.util import Inches

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quel montant le tableau prévoit-il pour la location du stand ?"
REPONSE = "Le tableau prévoit 247,50 € pour la location du stand."
ENTETE = "Poste\tMontant\tStatut"
LOCATION = "Location du stand\t247,50 €\tConfirmé"
DECORATION = "Décoration\t\tÀ décider"
TRANSPORT = "Transport aller-retour\t\tInclus"


def creer_presentation(chemin: Path, *, tableau_seul: bool) -> None:
    presentation = Presentation()
    diapo = presentation.slides.add_slide(presentation.slide_layouts[6])
    if not tableau_seul:
        titre = diapo.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(0.5))
        titre.text_frame.text = "Budget du marché"
        diapo.notes_slide.notes_text_frame.text = "Relire avant la réunion."
    tableau = diapo.shapes.add_table(4, 3, Inches(1), Inches(2), Inches(7), Inches(2)).table
    lignes = [
        ("Poste", "Montant", "Statut"),
        ("Location du stand", "247,50 €", "Confirmé"),
        ("Décoration", "", "À décider"),
        ("Transport\naller-retour", "", "Inclus"),
    ]
    for rang, ligne in enumerate(lignes):
        for colonne, valeur in enumerate(ligne):
            tableau.cell(rang, colonne).text = valeur
    tableau.cell(3, 0).merge(tableau.cell(3, 1))
    presentation.save(chemin)


@pytest.mark.parametrize("tableau_seul", [False, True], ids=["titre-et-notes", "tableau-seul"])
async def test_le_chat_lit_le_montant_dans_le_tableau_powerpoint(
    client, monkeypatch, tmp_path, tableau_seul,
):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    presentation = tmp_path / "budget-marche.pptx"
    creer_presentation(presentation, tableau_seul=tableau_seul)
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if LOCATION in contexte else "Le montant ne figure pas dans le texte lu."
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=texte_sse(texte))

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        service = LLMService(LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice"))
        service._provider = OpenAIProvider(service.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)
        reponse = await client.post("/api/chat/send", json={
            "message": QUESTION,
            "file_paths": [str(presentation)],
            "stream": False,
            "include_memory": False,
            "disable_tools": True,
        })

    assert reponse.status_code == 200
    assert len(demandes) == 1
    contexte = demandes[0]
    assert LOCATION in contexte
    assert ENTETE in contexte
    assert DECORATION in contexte
    assert TRANSPORT in contexte
    assert "Diapositive 1" in contexte
    if not tableau_seul:
        assert contexte.index("Budget du marché") < contexte.index(ENTETE)
        assert contexte.index(DECORATION) < contexte.index("Relire avant la réunion.")
    assert reponse.json()["content"] == REPONSE
