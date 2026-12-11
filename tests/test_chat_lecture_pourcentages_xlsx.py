"""Le chat lit les taux tels qu'ils sont affichés dans un classeur joint."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from app.routers import chat
from app.services import indexation
from app.services.consentements import enregistrer_accord
from app.services.file_parser import extract_text
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.providers.openai import OpenAIProvider
from openpyxl import Workbook

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quel est le taux de TVA affiché pour la livraison dans le classeur joint ?"
TAUX_ATTENDU = "Livraison | 20 %"
REPONSE = "Le taux de TVA affiché pour la livraison est de 20 %."


def creer_tarif(chemin: Path) -> None:
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Tarifs"
    feuille.append(["Poste", "TVA"])
    feuille.append(["Livraison", 0.2])
    feuille["B2"].number_format = "0%"
    classeur.save(chemin)


async def test_le_chat_lit_le_taux_de_tva_affiche_dans_le_classeur_joint(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "tarifs.xlsx"
    creer_tarif(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if TAUX_ATTENDU in contexte else "Le classeur me donne 0,2 sans unité."
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=texte_sse(texte))

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        service = LLMService(LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice"))
        service._provider = OpenAIProvider(service.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)
        reponse = await client.post("/api/chat/send", json={
            "message": QUESTION,
            "file_paths": [str(fichier)],
            "stream": False,
            "include_memory": False,
            "disable_tools": True,
        })

    assert reponse.status_code == 200
    assert len(demandes) == 1
    assert TAUX_ATTENDU in demandes[0]
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original


@pytest.mark.parametrize(("valeur", "format_cellule", "attendu"), [
    (0.055, "0.0 %", "5,5 %"),
    (-0.125, "0.00%", "-12,50 %"),
    (0.025, "0%", "3 %"),
    (-0.025, "0%", "-3 %"),
    (0, "0%", "0 %"),
    (0.2, "General", "0.2"),
    (5, '0" %"', "5"),
    (5, r"0\ \%", "5"),
    ("sur devis", "0%", "sur devis"),
    (True, "0%", "True"),
    (None, "0%", ""),
])
def test_lecture_du_format_des_taux_xlsx(tmp_path, valeur, format_cellule, attendu):
    classeur = Workbook()
    feuille = classeur.active
    feuille.append(["Poste", "Valeur"])
    feuille.append(["Livraison", valeur])
    feuille["B2"].number_format = format_cellule
    chemin = tmp_path / "tarifs.xlsx"
    classeur.save(chemin)

    texte = extract_text(chemin)

    assert texte is not None
    assert texte.splitlines()[-1] == f"Livraison | {attendu}"
