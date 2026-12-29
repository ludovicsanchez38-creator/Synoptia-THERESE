"""Après un calcul sur une hypothèse nouvelle, proposer la copie du tableau sans la créer."""

import httpx
import pytest
from app.routers import chat
from app.services.consentements import enregistrer_accord
from openpyxl import Workbook

from tests.test_t4_5_chemins_differes import texte_sse
from tests.test_t4_7_rfc import appel_outil, evenements, preparer


@pytest.mark.parametrize("demande", [
    "Les encres augmentent de 6 %, quelle rentabilité par tirage ?",
    "Le fil + 4 %, combien par bobine ?",
    "le lait monte de 3 pourcen sa done koi par fromage",
])
def test_un_calcul_sur_une_hypothese_appelle_une_proposition(demande):
    assert chat.proposer_le_tableau(demande, "On obtient 35 €.", ["cout.xlsx"])
    assert not chat.proposer_le_tableau(demande, "On obtient 35 €. Je te mets le tableau à jour ?", ["cout.xlsx"])
    assert not chat.proposer_le_tableau(demande, "On obtient 35 €.", ["cout.docx"])
    assert not chat.proposer_le_tableau(demande + " Sans modifier le fichier.", "On obtient 35 €.", ["cout.xlsx"])


@pytest.mark.parametrize("demande", ["Combien de lignes ?", "Qui a payé 10 % ?", "Combien de taux sont à 20 % ?"])
def test_la_lecture_simple_ne_propose_rien(demande):
    assert not chat.proposer_le_tableau(demande, "Il y en a 12.", ["prix.xlsx"])


async def test_proposition_apres_le_calcul_sur_la_piece_jointe(client, monkeypatch, tmp_path):
    for finalite in ("llm", "documents"):
        enregistrer_accord(finalite, "openai", True, "3", ["memory_cards_r2_v1"])
    chemin = tmp_path / "tirages.xlsx"
    classeur = Workbook()
    classeur.active.append(["Encre", "Papier"])
    classeur.active.append([20, 10])
    classeur.save(chemin)
    avant = chemin.read_bytes()
    reponses = iter([appel_outil("calculer", {"operations": [{"calcul": "20*1.1 + 10"}]}), texte_sse("Le tirage revient à 32 €. ")])

    async def transport(_req):
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=next(reponses))

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        preparer(monkeypatch, http)
        flux = evenements(await client.post("/api/chat/send", json={
            "message": "Encre + 10 %, combien coûte un tirage ?", "file_paths": [str(chemin)], "include_memory": False, "stream": True}))
    texte = "".join(e["content"] for e in flux if e["type"] == "text")
    assert "32" in texte and "copie du tableau" in texte
    assert not any(e["type"] == "confirmation_required" for e in flux) and chemin.read_bytes() == avant
