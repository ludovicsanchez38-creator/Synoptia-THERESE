"""Une carte de document suffit, même si les arguments sont d’abord recopiés dans la réponse."""

import json

import pytest
from app.services.providers.base import LLMProvider

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

DOCUMENT = {"format": "docx", "title": "Location du four", "content": "Le four est à rendre propre."}


def _avec_carte(annonce, arguments, taille=4):
    morceaux = [{"choices": [{"delta": {"content": annonce[i:i+taille]}}]} for i in range(0, len(annonce), taille)]
    return "".join(f"data: {json.dumps(m)}\n\n" for m in morceaux) + flux_outils(
        LLMProvider.SYNTHETIC, [("generate_document", arguments)],
    )


@pytest.mark.parametrize("taille", [1, 4, 800])
async def test_le_code_double_ne_passe_ni_dans_le_flux_ni_dans_le_fil(client, monkeypatch, taille):
    avant = DOCUMENT | {"content": "Le four est à rendre propre et froid."}
    texte = "Je prépare le contrat.\n\n```json\n" + json.dumps(avant, indent=2) + "\n```\n\nVoici les points à vérifier."
    _, cartes, reponse = await _jouer(client, monkeypatch, "Prépare le contrat de location du four en Word.", [
        _avec_carte(texte, DOCUMENT, taille), flux_texte("Vérifie le nom du locataire."),
    ])
    carte = cartes["generate_document"]
    assert carte["confirmation"]["arguments"]["content"] == DOCUMENT["content"]
    assert "Je prépare" in reponse and "Voici les points" in reponse and "Vérifie le nom" in reponse
    assert "```" not in reponse and "froid" not in reponse and '"content"' not in reponse
    fil = carte["conversation_id"]
    messages = (await client.get(f"/api/chat/conversations/{fil}/messages")).json()
    assert [m["content"] for m in messages if m["role"] == "assistant"] == [reponse]


@pytest.mark.parametrize("demande", [
    "Mets les conditions du four dans une convention imprimable.",
    "Il me faut un document modifiable pour la location.",
    "Tu me rédiges le papier à faire signer au locataire ?",
])
async def test_apres_une_lecture_le_bloc_de_la_carte_est_aussi_retire(client, monkeypatch, demande):
    texte = "Voici le contrat.\n\n```json\n" + json.dumps({"action": "generate_document", **DOCUMENT}) + "\n```"
    _, cartes, reponse = await _jouer(client, monkeypatch, demande, [
        flux_outils(LLMProvider.SYNTHETIC, [("list_tasks", {})]),
        _avec_carte(texte, DOCUMENT), flux_texte("Vérifie les dates."),
    ])
    assert "generate_document" in cartes and "Voici le contrat." in reponse
    assert "```json" not in reponse and '"content"' not in reponse


async def test_le_code_sans_appel_et_le_bloc_questions_restent_disponibles(client, monkeypatch):
    exemple = "Exemple\n```json\n" + json.dumps(DOCUMENT) + "\n```\n"
    questions = '```questions\n{"questions":[{"intitule":"Quelle durée ?","choix":["Un jour","Deux jours"]}]}\n```'
    _, cartes, reponse = await _jouer(client, monkeypatch, "Explique-moi ce JSON.", [flux_texte(exemple + questions)])
    assert not cartes
    assert reponse == exemple + questions


@pytest.mark.parametrize("autre", [
    {"title": "Le moule"},
    {"format": "pdf"},
    {"action": "montrer_un_exemple"},
    {"content": "Exemple indépendant sur une autre convention."},
])
async def test_un_exemple_distinct_ne_disparait_pas(client, monkeypatch, autre):
    exemple = "Exemple\n```json\n" + json.dumps(DOCUMENT | autre) + "\n```"
    _, cartes, reponse = await _jouer(client, monkeypatch, "Montre-moi aussi un exemple JSON.", [
        _avec_carte(exemple, DOCUMENT), flux_texte("Voici la carte."),
    ])
    assert "generate_document" in cartes
    assert exemple in reponse
