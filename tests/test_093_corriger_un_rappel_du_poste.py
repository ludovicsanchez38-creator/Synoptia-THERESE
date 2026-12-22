"""0.93, Plateau (passe 5) : « Rappelle-moi demain à 9 h d'appeler l'assureur », puis « en fait plutôt jeudi à 14 h ».

Le rappel et le point se règlent sur le poste, sans modèle : il n'en savait rien et répondait « quel élément
veux-tu déplacer ? », carte validée ou non. Il relit maintenant la carte et ce qui en a été fait."""
import json
from datetime import date, timedelta

import httpx
import pytest
from app.routers import chat
from app.services.llm import LLMConfig, LLMService
from app.services.providers.base import LLMProvider
from app.services.providers.synthetic import SyntheticProvider

from tests.test_092_relance_annoncee_sans_outil import flux_texte, sse

DEMAIN = (date.today() + timedelta(days=1)).isoformat()


async def _local(client, message):
    r = await client.post("/api/chat/send", json={"message": message, "stream": False})
    assert r.status_code == 200, r.text
    return r.json()["conversation_id"]


async def _relu(client, monkeypatch, fil, message):
    """Ce que le modèle reçoit au message suivant du même fil."""
    appels = []
    await client.post("/api/consents", json={"purpose": "llm", "provider": "synthetic", "granted": True, "text_version": "3",
                                             "data_categories": ["messages", "contexte utile"]})
    await client.post("/api/config/preferences", json={"key": "auto_extract_entities", "value": False, "category": "memory"})
    config = LLMConfig(LLMProvider.SYNTHETIC, "syn:large:text", api_key="identifiant-fictif-de-recette")
    service = LLMService(config)

    def simuler(requete):
        appels.append(json.loads(requete.content))
        return sse(flux_texte("D'accord."))

    async with httpx.AsyncClient(transport=httpx.MockTransport(simuler)) as http:
        service._provider = SyntheticProvider(config, client=http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)
        r = await client.post("/api/chat/send", json={"message": message, "conversation_id": fil, "include_memory": False, "stream": True})
    assert r.status_code == 200, r.text
    return "\n".join(str(m["content"]) for m in appels[0]["messages"] if m["role"] != "system").replace("\u00a0", " ").replace("\u202f", " ")


async def test_un_rappel_pas_encore_valide(client, monkeypatch):
    fil = await _local(client, "Rappelle-moi demain à 9h d'appeler l'assureur")
    relu = await _relu(client, monkeypatch, fil, "En fait plutôt jeudi à 14h")
    assert "Rappelle-moi demain à 9h d'appeler l'assureur" in relu
    assert "« Appeler l'assureur »" in relu and DEMAIN in relu and "PAS encore validée" in relu


async def test_un_rappel_programme_donne_son_identifiant(client, monkeypatch):
    fil = await _local(client, "Rappelle-moi demain à 9h d'appeler l'assureur")
    pose = (await client.post("/api/programmations/rappels", json={"texte": "Appeler l'assureur", "le": DEMAIN, "heure": "09:00"})).json()
    relu = await _relu(client, monkeypatch, fil, "En fait plutôt jeudi à 14h")
    assert f"identifiant {pose['id']}" in relu and "demain à 9 h" in relu and "PAS encore" not in relu
    await client.delete(f"/api/programmations/{pose['id']}")
    assert "Il n’existe plus" in await _relu(client, monkeypatch, fil, "Et le rappel ?")


async def test_deux_rappels_dans_le_meme_fil_ne_se_confondent_pas(client, monkeypatch):
    fil = await _local(client, "Rappelle-moi demain à 9h d'appeler l'assureur")
    r = await client.post("/api/chat/send", json={"message": "Rappelle-moi demain à 11h de payer Hygiène Sud", "stream": False, "conversation_id": fil})
    assert r.status_code == 200
    await client.post("/api/programmations/rappels", json={"texte": "Payer Hygiène Sud", "le": DEMAIN, "heure": "11:00"})
    relu = await _relu(client, monkeypatch, fil, "Finalement laisse tomber l'assureur")
    assert relu.count("PAS encore validée") == 1 and "rappel « Payer Hygiène Sud » programmé demain à 11 h" in relu


@pytest.mark.parametrize("regle", [False, True])
async def test_le_point_se_relit_aussi(client, monkeypatch, regle):
    fil = await _local(client, "Fais-moi un point tous les matins à 7h30")
    if regle:
        await client.put("/api/programmations/point", json={"heure": "07:30", "jours": "1234567"})
    relu = await _relu(client, monkeypatch, fil, "finalement 8h et pas le mercredi")
    assert "point qui revient" in relu and "tous les jours à 07:30" in relu
    assert ("aucun point n’est programmé" in relu) is not regle


async def test_un_autre_geste_du_poste_reste_hors_du_fil(client, monkeypatch):
    """La règle d'avant tient : une action locale sans carte de rappel ne part pas au modèle."""
    fil = await _local(client, "{action: aide}")
    assert "action: aide" not in await _relu(client, monkeypatch, fil, "Bonjour")


@pytest.mark.parametrize("jours,dit", [("124567", "tous les jours sauf le mercredi"), ("1234567", "tous les jours"), ("12345", "du lundi au vendredi"),
                                       ("135", "le lundi, mercredi et vendredi")])
def test_les_jours_du_point_se_disent_court(jours, dit):
    from app.services.programmations import jours_en_clair
    assert jours_en_clair(jours) == dit
