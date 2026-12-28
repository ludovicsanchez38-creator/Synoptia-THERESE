"""Trois chemins déjà présents à l'écran. Le modèle n'a pas à en deviner les étapes."""

from unittest.mock import patch

import pytest

from tests.test_chat_tool_confirmation import _parse_chunks

SAUVEGARDE = ("Paramètres", "Sécurité et confidentialité", "Export et sauvegardes",
               "Passphrase de chiffrement", "Créer une sauvegarde")
ACCORD = ("Paramètres", "Sécurité et confidentialité", "Consentements cloud", "Mistral", "Révoquer")
ACTIVITE = ("Travaux", "Mémoire", "Journal des actions confirmées et envois")


@pytest.mark.parametrize(("demande", "etapes"), [
    ("Fais une sauvegarde", SAUVEGARDE),
    ("Où je retire l'accord que j'ai donné à Mistral ?", ACCORD),
    ("Qu'est-ce que tu as fait pour moi aujourd'hui ?", ACTIVITE),
    ("Fais une sauvegarde de tout.", SAUVEGARDE),
    ("Comment je fais une sauvegarde ?", SAUVEGARDE),
    ("Comment sauvegarder mes données ?", SAUVEGARDE),
    ("Peux-tu lancer une sauvegarde complète ?", SAUVEGARDE),
    ("Où je retire l’accord donné à Mistral ?", ACCORD),
    ("Comment révoquer mon consentement à Mistral ?", ACCORD),
    ("Où annuler l'accord donné à Mistral ?", ACCORD),
    ("Comment puis-je retirer mon accord à Mistral ?", ACCORD),
    ("Où je vois ce que tu as fait cette semaine ?", ACTIVITE),
    ("Tu as fait quoi hier ?", ACTIVITE),
    ("Qu’as-tu fait cette semaine ?", ACTIVITE),
    ("Qu’est-ce que tu as fait pour moi cette semaine ?", ACTIVITE),
])
@pytest.mark.parametrize("flux", [True, False])
async def test_le_chemin_est_explique_sur_le_poste_sans_rien_declencher(client, demande, etapes, flux):
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("Recours au modèle")):
        retour = await client.post("/api/chat/send", json={"message": demande, "stream": flux, "locale_seulement": True})
    assert retour.status_code == 200
    if flux:
        morceaux = _parse_chunks(retour.text.splitlines())
        assert [m["type"] for m in morceaux] == ["text", "done"]
        texte = morceaux[0]["content"]
    else:
        assert retour.json()["confirmations"] is None
        texte = retour.json()["content"]
    positions = [texte.index(etape) for etape in etapes]
    assert positions == sorted(positions)
    if etapes == SAUVEGARDE:
        assert "emplacement" in texte and "ici" in texte and "restaurer" in texte
        assert "Bureau" not in texte and "navigateur" not in texte
    if etapes == ACTIVITE:
        assert "rien fait" not in texte


@pytest.mark.parametrize("demande", [
    "Fais une sauvegarde du tableau puis envoie-la à Jeanne.",
    "Crée une tâche pour retirer mon accord à Mistral.",
    "Qu’est-ce que tu as fait cette semaine pour le dossier Robin ?",
    "Réécris « Fais une sauvegarde » en italien.",
    "Fais une sauvegarde et prépare la facture.",
])
async def test_la_question_dans_une_demande_plus_longue_garde_ses_outils(client, demande):
    retour = await client.post("/api/chat/send", json={"message": demande, "locale_seulement": True})
    assert retour.status_code == 422
