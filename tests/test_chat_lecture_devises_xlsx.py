"""Le chat conserve la devise affichée dans le classeur joint."""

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
from app.services.skills.formules_tableur import FORMAT_EUROS_CENTIMES
from openpyxl import Workbook

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quel est le prix de la livraison et dans quelle devise, d’après le classeur joint ?"
PRIX_ATTENDU = "Livraison | 1\u202f285,50 €"
REPONSE = "La livraison coûte 1\u202f285,50 €."
ECHEC = "Le classeur me donne 1285,5 sans devise."


def creer_tarif(
    chemin: Path, valeur: object = 1285.5, format_cellule: str = FORMAT_EUROS_CENTIMES,
) -> None:
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Tarifs"
    feuille.column_dimensions["B"].width = 22
    feuille.append(["Poste", "Montant"])
    feuille.append(["Livraison", valeur])
    feuille["B2"].number_format = format_cellule
    classeur.save(chemin)


@pytest.mark.parametrize(("valeur", "format_cellule", "attendu"), [
    (1285.5, FORMAT_EUROS_CENTIMES, "1\u202f285,50 €"),
    (285.125, "#,##0.00 [$€-fr-FR]", "285,13 €"),
    (-285.125, '£#,##0.00', "-£285,13"),
    (0, '$0.00', "$0,00"),
    (285.5, r'0.00\ €', "285,50 €"),
    (42, "0 [$CHF-807]", "42 CHF"),
    (285.5, "General", "285.5"),
    (5, '0.00 "euros à vérifier"', "5"),
    (7, "0.00 [$-40C]", "7"),
    (11, '0.00 "€";0.00 "$"', "11"),
    ("sur devis", FORMAT_EUROS_CENTIMES, "sur devis"),
])
def test_lecture_de_la_devise_xlsx(tmp_path, valeur, format_cellule, attendu):
    chemin = tmp_path / "tarifs.xlsx"
    creer_tarif(chemin, valeur, format_cellule)

    texte = extract_text(chemin)

    assert texte is not None
    assert texte.splitlines()[-1] == f"Livraison | {attendu}"


async def test_le_chat_lit_le_prix_et_sa_devise_dans_le_classeur_joint(client, monkeypatch, tmp_path):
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
        texte = REPONSE if PRIX_ATTENDU in contexte else ECHEC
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
    assert PRIX_ATTENDU in demandes[0]
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original
