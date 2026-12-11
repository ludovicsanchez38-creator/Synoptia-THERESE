"""Les notes d'un tarif joint ne deviennent pas des lignes de prix."""

import csv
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

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quel est le prix de la livraison standard dans le tarif joint ?"
REPONSE = "La livraison standard coûte 40 € selon le tarif joint."
LIGNE_MONTAGE = r'Montage | "Option distincte\nLivraison | Standard" | 285 €'
LIGNE_LIVRAISON = "Livraison | Standard | 40 €"


def creer_tarif(chemin: Path, separateur: str = ",") -> None:
    with chemin.open("w", encoding="utf-8", newline="") as fichier:
        tableau = csv.writer(fichier, delimiter=separateur)
        tableau.writerow(["Prestation", "Conditions", "Prix TTC"])
        tableau.writerow(["Montage", "Option distincte\nLivraison | Standard", "285 €"])
        tableau.writerow(["Livraison", "Standard", "40 €"])


@pytest.mark.parametrize(
    ("extension", "separateur"), [("csv", ","), ("csv", ";"), ("tsv", "\t")],
    ids=["virgules", "points-virgules", "tabulations"],
)
def test_une_note_multiligne_reste_dans_sa_cellule(tmp_path, extension, separateur):
    fichier = tmp_path / f"tarifs-stand.{extension}"
    creer_tarif(fichier, separateur)

    texte = extract_text(fichier)

    assert texte is not None
    assert texte.splitlines() == [
        "Prestation | Conditions | Prix TTC",
        "-" * 40,
        LIGNE_MONTAGE,
        LIGNE_LIVRAISON,
    ]


def test_une_barre_litterale_ne_cree_pas_de_colonne(tmp_path):
    fichier = tmp_path / "tarifs-stand.csv"
    fichier.write_text('Prestation,"Note | variante",Prix TTC\nMontage,"Pose | dépose",285 €\n', encoding="utf-8")

    texte = extract_text(fichier)

    assert texte is not None
    assert texte.splitlines() == [
        'Prestation | "Note | variante" | Prix TTC',
        "-" * 40,
        'Montage | "Pose | dépose" | 285 €',
    ]


async def test_le_chat_associe_le_prix_a_la_bonne_prestation_du_csv_joint(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "tarifs-stand.csv"
    creer_tarif(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        lignes = "\n".join(message["content"] for message in messages).splitlines()
        demandes.append(lignes)
        prix_identifie = LIGNE_MONTAGE in lignes and LIGNE_LIVRAISON in lignes
        texte = REPONSE if prix_identifie else "Je ne peux pas distinguer les deux prestations."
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
    assert "Livraison | Standard | 285 €" not in demandes[0]
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original
