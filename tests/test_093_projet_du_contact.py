"""0.93 (décision du 17/12, défaut D-08) : le projet préparé au même tour que la
fiche d'un contact lui est rattaché.

Constat : après un rendez-vous, THÉRÈSE proposait la fiche et le projet ; les
deux confirmés, le projet restait sans client et « qu'a-t-on fait pour lui ? »
l'oubliait. Les deux cartes s'affichent toujours ensemble, et se confirment
dans l'ordre que la personne veut. Données inventées."""

import json

import httpx
import pytest
from app.routers import chat
from app.services import origines_documentaires as od
from app.services.llm import LLMService
from app.services.projet_du_contact import fiche_du_projet, preparer_la_carte
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.providers.synthetic import SyntheticProvider
from app.services.tool_confirmations import nouveau_tour, register_pending

from tests.test_092_contact_projet_puis_tache import CONTACT, DEMANDE, PROJET, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils
from tests.test_chat_tool_confirmation import _parse_chunks

SANS_NOM = {"name": "Formation en trois séances", "budget": 3600}


async def _cartes(client, monkeypatch, *appels_du_modele):
    """Un tour dont le modèle appelle ces outils ; rend les cartes, le fil et ce que le modèle a relu."""
    recus: list[dict] = []

    def simuler(requete):
        recus.append(json.loads(requete.content))
        texte = (flux_outils(LLMProvider.SYNTHETIC, list(appels_du_modele)) if len(recus) == 1
                 else flux_texte("Les cartes attendent ta confirmation."))
        return httpx.Response(200, text=texte, headers={"Content-Type": "text/event-stream"})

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
        reponse = await client.post("/api/chat/send", json={"message": DEMANDE, "include_memory": False, "stream": True})
    evenements = _parse_chunks(reponse.text.splitlines())
    cartes = [e for e in evenements if e["type"] == "confirmation_required"]
    return ({e["confirmation"]["tool_name"]: e["confirmation"] for e in cartes}, cartes[0]["conversation_id"],
            json.dumps(recus[1]["messages"], ensure_ascii=False))


async def _repondre(client, carte, fil, oui=True):
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "approved": oui, "conversation_id": fil})
    assert reponse.status_code == 200, reponse.text
    return reponse.json().get("result")


async def _projet(client):
    projet, = (await client.get("/api/memory/projects")).json()
    return projet


@pytest.mark.parametrize("appels", ["fiche d'abord", "projet d'abord"])
@pytest.mark.parametrize("premier_oui", ["create_contact", "create_project"])
async def test_les_deux_cartes_se_rejoignent_dans_les_deux_ordres(client, monkeypatch, appels, premier_oui):
    outils = [("create_contact", CONTACT), ("create_project", PROJET)]
    cartes, fil, relu = await _cartes(client, monkeypatch, *(outils if appels == "fiche d'abord" else outils[::-1]))
    assert set(cartes) == {"create_contact", "create_project"}, "les deux cartes restent visibles ensemble"
    assert cartes["create_project"]["arguments"]["contact_name"] == "Paul Ferrier", "la carte dit le lien"
    assert "sera rattaché à Paul Ferrier" in relu

    second_oui = "create_project" if premier_oui == "create_contact" else "create_contact"
    premier = await _repondre(client, cartes[premier_oui], fil)
    second = await _repondre(client, cartes[second_oui], fil)
    contact, = (await client.get("/api/memory/contacts")).json()
    assert (await _projet(client))["contact_id"] == contact["id"]
    if premier_oui == "create_contact":
        assert second.endswith("Il est rattaché à Paul Ferrier.")
    else:
        assert premier.endswith("Il sera rattaché à Paul Ferrier quand sa fiche sera créée.")
        assert second.endswith("Le projet « Formation Menuiserie Ferrier » lui est rattaché.")


async def test_le_modele_peut_dire_le_lien_que_le_nom_ne_montre_pas(client, monkeypatch):
    cartes, fil, _ = await _cartes(client, monkeypatch, ("create_contact", CONTACT),
                                   ("create_project", SANS_NOM | {"lier_au_contact_en_attente": True}))
    assert "lier_au_contact_en_attente" not in cartes["create_project"]["arguments"]
    await _repondre(client, cartes["create_contact"], fil)
    await _repondre(client, cartes["create_project"], fil)
    assert (await _projet(client))["contact_id"]


async def test_un_projet_sans_rapport_reste_sans_client(client, monkeypatch):
    """Et un modèle ne choisit jamais la fiche : une clé du moteur inventée ne sert à rien."""
    cartes, fil, _ = await _cartes(client, monkeypatch, ("create_contact", CONTACT),
                                   ("create_project", SANS_NOM | {"_contact_id": "inventé", "contact_name": "Inventé"}))
    assert "contact_name" not in cartes["create_project"]["arguments"]
    await _repondre(client, cartes["create_contact"], fil)
    recu = await _repondre(client, cartes["create_project"], fil)
    assert "rattaché" not in recu
    assert (await _projet(client))["contact_id"] is None


async def test_la_fiche_refusee_n_empeche_pas_le_projet_et_se_dit(client, monkeypatch):
    cartes, fil, _ = await _cartes(client, monkeypatch, ("create_contact", CONTACT), ("create_project", PROJET))
    await _repondre(client, cartes["create_contact"], fil, oui=False)
    assert (await _repondre(client, cartes["create_project"], fil)).endswith("Aucun contact ne lui est rattaché.")
    assert (await _projet(client))["contact_id"] is None


async def test_la_fiche_deja_au_carnet_recoit_le_projet(client, monkeypatch):
    cree = await client.post("/api/memory/contacts", json=CONTACT)
    assert cree.status_code == 200, cree.text
    cartes, fil, _ = await _cartes(client, monkeypatch, ("create_contact", CONTACT), ("create_project", PROJET))
    assert set(cartes) == {"create_project"}, "aucune carte pour une fiche qui existe"
    assert (await _repondre(client, cartes["create_project"], fil)).endswith("Il est rattaché à Paul Ferrier.")
    assert (await _projet(client))["contact_id"] == cree.json()["id"]


def test_deux_fiches_au_meme_tour_seul_le_nom_tranche():
    autre = {"first_name": "Nadia", "last_name": "Morel", "company": "Morel Conseil"}
    assert fiche_du_projet(PROJET, [CONTACT, autre]) == CONTACT
    assert fiche_du_projet(SANS_NOM | {"lier_au_contact_en_attente": True}, [CONTACT, autre]) is None
    assert fiche_du_projet({"name": "Ferrier et Morel, atelier commun"}, [CONTACT, autre]) is None


async def test_apres_un_document_les_deux_fiches_se_rejoignent_et_gardent_leur_origine(client, db_session):
    """Les deux couloirs ensemble : cases à cocher, origine gardée, et le lien."""
    fil, documents = "fil-document", ["notes-visite.md"]
    nouveau_tour(fil)
    projet, contact = dict(PROJET), dict(CONTACT)
    preparer_la_carte(projet, CONTACT, None)
    identifiants = {}
    for outil, arguments in (("create_project", projet), ("create_contact", contact)):
        arguments["_provenance_documents"] = "documents"
        od.poser_les_champs(outil, arguments, documents)
        identifiants[outil] = (register_pending(outil, arguments, fil), arguments["_champs_a_valider"])
    assert "contact_name" in identifiants["create_project"][1], "le lien se vérifie comme le reste"
    for identifiant, champs in identifiants.values():
        reponse = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": identifiant, "approved": True, "conversation_id": fil, "champs_valides": champs})
        assert reponse.json()["status"] == "executed", reponse.text
    enregistre = await _projet(client)
    assert await od.ids_documentaires(db_session, "contact") == {enregistre["contact_id"]}
    assert await od.ids_documentaires(db_session, "project") == {enregistre["id"]}
