"""0.93, réunion des trois chasses : deux silences.

Une panne du service rendue dans un flux ouvert en 200 finissait sur « le modèle n'a pas rédigé de réponse » :
la phrase accusait le modèle. Et « Je reprends le devis avec le nouveau client », devis joint, s'arrêtait là,
une fois sur quatre, sans carte ni question. Clients inventés."""
import json

import httpx
import pytest
from app.routers.chat import _retouche_annoncee
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider
from app.services.providers.mistral import MistralProvider

from tests.test_t4_7_rfc import evenements, preparer


async def demander(client, monkeypatch, flux):
    enregistrer_accord("llm", "mistral", True, "3", [])

    async def transport(_requete):
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=flux)

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        service = preparer(monkeypatch, http)
        service.config = LLMConfig(LLMProvider.MISTRAL, "mistral-5-0-flash", api_key="factice")
        service._provider = MistralProvider(service.config, http)
        return evenements(await client.post("/api/chat/send", json={"message": "Bonjour", "stream": True}))


@pytest.mark.parametrize("panne", [
    {"object": "error", "message": "upstream secret-interne", "type": "internal_server_error", "code": "502"},
    {"error": {"message": "upstream secret-interne", "code": 503}}, {"object": "error", "message": {"detail": "secret-interne"}, "code": "3700"}, None,
], ids=["502", "503", "code-maison", "flux-vide"])
async def test_une_panne_dans_le_flux_se_dit_comme_une_panne(client, monkeypatch, panne):
    flux = await demander(client, monkeypatch, f"data: {json.dumps(panne)}\n\n" if panne else "")
    dit = " ".join(str(e.get("content")) for e in flux if e["type"] in ("error", "text"))
    assert any(e["type"] == "error" for e in flux), dit
    assert "n’a pas rédigé" not in dit and "secret-interne" not in dit


async def test_une_reponse_ordinaire_passe_toujours(client, monkeypatch):
    morceau = {"choices": [{"delta": {"content": "Bonjour."}, "finish_reason": "stop"}]}
    flux = await demander(client, monkeypatch, f"data: {json.dumps(morceau)}\n\n")
    assert "Bonjour." in "".join(e["content"] or "" for e in flux if e["type"] == "text") and not [e for e in flux if e["type"] == "error"]


ANNONCE = "Je reprends le devis à l’identique, avec le nouveau client, la date et le numéro. Je conserve une validité d’un mois."


@pytest.mark.parametrize("texte,demande,attendu", [
    (ANNONCE, "Fais le même devis pour M. Yves Roche, 3 rue des Écoles", True),
    ("Je vais modifier l’article 4 et garder le reste.", "Passe la caution à 300 €", True),
    ("Je prépare le document. Quel est le numéro du devis ?", "Fais le même devis pour M. Roche", False),
    ("La caution est de 200 €, à l’article 4.", "Passe-moi le montant de la caution", False),
    ("Je corrige trois points dans ta lettre.", "Que penses-tu de ma lettre ?", False),
])
def test_une_modification_annoncee_sans_suite_se_reconnait(texte, demande, attendu):
    assert _retouche_annoncee(texte, demande) is attendu


async def test_le_modele_est_relance_une_fois_et_la_carte_arrive(client, monkeypatch, tmp_path):
    from docx import Document

    from tests.test_092_relance_annoncee_sans_outil import flux_texte
    from tests.test_chat_contact_puis_tache import flux_outils

    chemin = tmp_path / "devis.docx"
    document = Document()
    for ligne in ("Devis D-2026-041", "Client : Mme Delmas, 12 rue du Marché", "Pose de volets : 2 180 €"):
        document.add_paragraph(ligne)
    document.save(chemin)
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", ["documents"])
    contenu = "Devis D-2027-001\n\nClient : M. Yves Roche, 3 rue des Écoles\n\nPose de volets : 2 180 €"
    reponses = [flux_texte(ANNONCE), flux_outils(LLMProvider.SYNTHETIC, [("generate_document", {"format": "docx", "title": "Devis", "content": contenu})])]
    appels = []

    async def transport(_requete):
        appels.append(1)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=reponses[len(appels) - 1] if len(appels) <= 2 else flux_texte("À valider."))

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        preparer(monkeypatch, http)
        monkeypatch.setattr("app.services.path_security.validate_file_path", lambda p, *a, **k: __import__("pathlib").Path(p))
        flux = evenements(await client.post("/api/chat/send", json={
            "message": "Fais le même devis pour M. Yves Roche, 3 rue des Écoles, numéro D-2027-001.", "stream": True, "file_paths": [str(chemin)]}))
    cartes = [e["confirmation"]["tool_name"] for e in flux if e["type"] == "confirmation_required"]
    assert cartes == ["generate_document"], [(e["type"], e.get("content")) for e in flux]
