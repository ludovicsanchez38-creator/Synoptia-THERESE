"""0.90.2, lot civilite : une civilité n'est jamais enregistrée comme prénom.

Source : campagne de personas du 08/12 (Hélène, défaut 3). Les arguments
simulés sont ceux que la campagne a relevés ; aucune vraie réponse de modèle
n'est rejouée.
"""

import httpx
import pytest
from app.routers import chat
from app.services.civilite_contact import est_civilite, ranger_civilite
from app.services.llm import LLMService
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.providers.synthetic import SyntheticProvider

from tests.test_chat_contact_puis_tache import flux_outils
from tests.test_chat_tool_confirmation import _parse_chunks

MESSAGE = ("Ajoute Monsieur Martin, 12 rue des Lilas à Manosque, dans mes contacts "
           "et crée une tâche pour le rappeler jeudi.")
ADRESSE = "12 rue des Lilas, Manosque"
ARGS_MISTRAL = {"first_name": "Monsieur", "last_name": "Martin", "address": ADRESSE}
ARGS_SYNTHETIC = {"first_name": "Martin", "address": ADRESSE}


# --- Les deux cas du rapport, au niveau de la remise en ordre -------------

def test_mistral_prenom_monsieur():
    assert ranger_civilite(ARGS_MISTRAL, MESSAGE) == {"last_name": "Martin", "address": ADRESSE}


def test_synthetic_martin_en_prenom():
    assert ranger_civilite(ARGS_SYNTHETIC, MESSAGE) == {"last_name": "Martin", "address": ADRESSE}


# --- Les civilités listées ------------------------------------------------

CIVILITES = ["Monsieur", "Madame", "Mademoiselle", "M.", "Mme", "Mlle", "Mr", "Me",
             "Maître", "Dr", "Docteur", "Pr", "Professeur",
             "monsieur", "MADAME", "Mme.", "Mlle.", "Mr.", "Dr.", "Pr.", "maitre", "M"]


@pytest.mark.parametrize("civilite", CIVILITES)
def test_civilite_seule_en_prenom_tombe(civilite):
    assert est_civilite(civilite)
    assert ranger_civilite({"first_name": civilite, "last_name": "Dupont"}) == {"last_name": "Dupont"}


@pytest.mark.parametrize("civilite", CIVILITES)
def test_civilite_collee_retiree(civilite):
    assert ranger_civilite({"first_name": f"{civilite} Jean", "last_name": "Dupont"}) == {
        "first_name": "Jean", "last_name": "Dupont"}
    assert ranger_civilite({"first_name": "Claire", "last_name": f"{civilite} Dupont"}) == {
        "first_name": "Claire", "last_name": "Dupont"}


@pytest.mark.parametrize("arguments,attendu", [
    ({"first_name": "M. et Mme", "last_name": "Martin"}, {"last_name": "Martin"}),
    ({"first_name": "Monsieur & Madame", "last_name": "Roux"}, {"last_name": "Roux"}),
    ({"last_name": "M. et Mme Martin"}, {"last_name": "Martin"}),
])
def test_couple_de_civilites(arguments, attendu):
    assert ranger_civilite(arguments) == attendu


@pytest.mark.parametrize("civilite", ["Madame", "Mme", "M.", "Monsieur", "Docteur", "Me", "madame"])
def test_bascule_quand_le_message_l_etablit(civilite):
    message = f"Ajoute {civilite} Dupont dans mes contacts, elle habite à Forcalquier."
    assert ranger_civilite({"first_name": "Dupont"}, message) == {"last_name": "Dupont"}


# --- Ce qui ne doit pas bouger ---------------------------------------------

@pytest.mark.parametrize("arguments,message", [
    ({"first_name": "Jean", "last_name": "Martin"}, "Ajoute Jean Martin dans mes contacts."),
    ({"first_name": "Jean", "last_name": "Martin"}, "Ajoute Monsieur Jean Martin dans mes contacts."),
    ({"first_name": "Marc"}, "Ajoute Marc dans mes contacts."),
    ({"first_name": "Médéric", "last_name": "Roux"}, "Ajoute Médéric Roux."),
    ({"first_name": "Prudence", "last_name": "Blanc"}, "Ajoute Prudence Blanc."),
    ({"first_name": "Mélanie"}, "Ajoute Mélanie."),
    ({"company": "Atelier Martin", "first_name": "Jeanne", "last_name": "Martin",
      "email": "jeanne@atelier.fr"}, "Ajoute l'Atelier Martin."),
    ({"company": "Boulangerie Dupain"}, "Ajoute la Boulangerie Dupain."),
    # Martin sans civilité devant : rien ne prouve que c'est un nom.
    ({"first_name": "Martin"}, "Ajoute Martin dans mes contacts."),
    # « me » pronom, pas Maître.
    ({"first_name": "Martin"}, "Tu peux me Martin ajouter ?"),
    # « Monsieur Jean Martin » : Jean est suivi d'un autre nom, on ne devine rien.
    ({"first_name": "Jean"}, "Ajoute Monsieur Jean Martin."),
])
def test_ne_bouge_pas(arguments, message):
    assert ranger_civilite(arguments, message) == arguments


# --- De bout en bout : la carte montre ce qui sera enregistré --------------

@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [ARGS_MISTRAL, ARGS_SYNTHETIC], ids=["mistral", "synthetic"])
async def test_carte_et_fiche_sans_civilite(client, monkeypatch, arguments):
    def simuler(requete):
        return httpx.Response(200, text=flux_outils(LLMProvider.SYNTHETIC, [("create_contact", arguments)]),
                              headers={"Content-Type": "text/event-stream"})

    assert (await client.post("/api/consents", json={
        "purpose": "llm", "provider": "synthetic", "granted": True,
        "text_version": "3", "data_categories": ["messages", "contexte utile"],
    })).status_code == 200
    assert (await client.post("/api/config/preferences", json={
        "key": "auto_extract_entities", "value": False, "category": "memory",
    })).status_code == 200
    async with httpx.AsyncClient(transport=httpx.MockTransport(simuler)) as transport:
        config = LLMConfig(LLMProvider.SYNTHETIC, "syn:large:text", api_key="identifiant-fictif-de-recette")
        service = LLMService(config)
        service._provider = SyntheticProvider(config, client=transport)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)

        reponse = await client.post("/api/chat/send", json={
            "message": MESSAGE, "include_memory": False, "stream": True,
        })
        evenements = _parse_chunks(reponse.text.splitlines())
        carte = next(e for e in evenements if e["type"] == "confirmation_required")["confirmation"]
        assert carte["tool_name"] == "create_contact"
        assert "first_name" not in carte["arguments"], carte["arguments"]
        assert carte["arguments"]["last_name"] == "Martin"
        resultat = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte["confirmation_id"], "approved": True,
            "conversation_id": next(e for e in evenements if e["type"] == "confirmation_required")["conversation_id"],
        })
        assert resultat.status_code == 200, resultat.text

    contact, = (await client.get("/api/memory/contacts")).json()
    assert contact["first_name"] in (None, "")
    assert contact["last_name"] == "Martin"
    assert contact["address"] == ADRESSE
