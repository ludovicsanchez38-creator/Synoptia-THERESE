"""Une note sur plusieurs lignes reste une cellule du classeur joint."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
from app.routers import chat
from app.services import indexation
from app.services.consentements import enregistrer_accord
from app.services.file_parser import extract_text
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.providers.openai import OpenAIProvider
from openpyxl import Workbook
from openpyxl.styles import Alignment

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quel montant TTC est indiqué pour la pose simple dans le classeur joint ?"
REPONSE = "La pose simple coûte 90,00 € TTC selon le classeur joint."
ECHEC = "Les lignes du classeur ne permettent pas de distinguer les deux montants."
LIGNE_PREMIUM = r'Pose premium | "Avec nacelle\nPose simple | sans nacelle" | 270,00 €'
LIGNE_SIMPLE = 'Pose simple | "Mur | sol" | 90,00 €'


def creer_devis(chemin: Path) -> None:
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Prestations"
    feuille.append(["Prestation", "Conditions", "Montant TTC"])
    feuille.append(["Pose premium", "Avec nacelle\nPose simple | sans nacelle", 270])
    feuille.append(["Pose simple", "Mur | sol", 90])
    feuille["B2"].alignment = Alignment(wrap_text=True)
    for adresse in ("C2", "C3"):
        feuille[adresse].number_format = '0.00 "€"'
    classeur.save(chemin)


def test_le_classeur_joint_conserve_les_limites_des_cellules(tmp_path):
    fichier = tmp_path / "devis.xlsx"
    creer_devis(fichier)

    texte = extract_text(fichier)

    assert texte is not None
    assert not any(ligne.startswith("Pose simple | sans nacelle |") for ligne in texte.splitlines())
    assert texte.splitlines() == [
        "## Feuille : Prestations", "", "Prestation | Conditions | Montant TTC",
        LIGNE_PREMIUM, LIGNE_SIMPLE,
    ]


async def test_le_chat_associe_le_montant_a_la_bonne_prestation_du_classeur_joint(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "devis.xlsx"
    creer_devis(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        lignes = "\n".join(message["content"] for message in messages).splitlines()
        demandes.append(lignes)
        texte = REPONSE if LIGNE_PREMIUM in lignes and LIGNE_SIMPLE in lignes else ECHEC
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
    assert not any(ligne.startswith("Pose simple | sans nacelle |") for ligne in demandes[0])
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original
