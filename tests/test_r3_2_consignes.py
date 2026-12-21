"""R3 : le payload du chat reflète les consignes enregistrées sans redémarrage."""
import pytest
from app.services import llm

from tests.test_j89_consignes_donnees import fixture_profil  # noqa: F401
from tests.test_r2_3_outil import fournisseur  # noqa: F401


@pytest.mark.asyncio
async def test_enregistrement_therese_md_recharge_le_chat(profil, client, db_session, fournisseur):  # noqa: F811
    (profil / "THERESE.md").write_text("Ancien témoin FICTIF-ANCIEN", encoding="utf-8")
    assert 'FICTIF-ANCIEN' in llm.load_therese_md()
    texte = 'Consigne fictive : le témoin est FICTIF-NOUVEAU.'
    vue = (await client.get('/api/config/therese-md')).json()
    reponse = await client.post('/api/config/therese-md', json={'content': texte, 'revision': vue['revision']})
    assert reponse.status_code == 200
    assert (await client.get('/api/config/therese-md')).json()['content'] == texte
    await client.post('/api/chat/send', json={'message': 'Bonjour', 'stream': True})
    systeme = fournisseur[2][-1]['system']
    assert texte in systeme
    assert 'FICTIF-ANCIEN' not in systeme
    # Une suppression depuis l'application ne garde pas davantage l'ancien cache.
    await client.post('/api/config/therese-md', json={'content': ''})
    await client.post('/api/chat/send', json={'message': 'Bonjour', 'stream': True})
    assert 'FICTIF-NOUVEAU' not in fournisseur[2][-1]['system']


@pytest.mark.asyncio
async def test_identite_de_jeanne_respecte_le_vouvoiement_du_nouveau_fil(profil, client, fournisseur):  # noqa: F811
    """j-parite-001. Le rappel final forçait « Tu es » après la consigne de Jeanne."""
    personne = {"name": "Jeanne Roux", "role": "Fleuriste"}
    assert (await client.post("/api/config/profile", json=personne)).status_code == 200
    url = "/api/config/therese-md"

    async def enregistrer(texte):
        revision = (await client.get(url)).json()["revision"]
        reponse = await client.post(url, json={"content": texte, "revision": revision})
        assert reponse.status_code == 200
        assert (await client.get(url)).json()["content"] == texte

    async def question_neuve(message):
        reponse = await client.post("/api/chat/send", json={"message": message, "stream": True})
        assert reponse.status_code == 200
        return fournisseur[2][-1]["system"]

    await enregistrer("Vouvoyez-moi.")
    await question_neuve("Montre-moi mes consignes personnelles. Ne les modifie pas.")
    assert (await client.get(url)).json()["content"] == "Vouvoyez-moi."
    systeme = await question_neuve("Qui suis-je ?")
    assert "Vouvoyez-moi." in systeme and "Fleuriste" in systeme
    assert "Tu es Jeanne Roux" not in systeme
    rappel = systeme.split("Vouvoyez-moi.")[-1]
    assert "Jeanne Roux" in rappel and "qui suis-je" in rappel.casefold()
    assert "THÉRÈSE est le nom de l'assistante" in rappel
    assert "règles numérotées de son profil" in rappel

    await enregistrer("")
    retour = await question_neuve("Qui suis-je ?")
    assert "Vouvoyez-moi." not in retour
    assert "Tu es Jeanne Roux" in retour


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_briefing_local_apres_vouvoyez_moi(profil, client, fournisseur, stream):  # noqa: F811
    """j-parite-033. Le texte local respecte aussi la consigne de Jeanne."""
    from tests.test_chat_tool_confirmation import _parse_chunks

    url = "/api/config/therese-md"
    revision = (await client.get(url)).json()["revision"]
    sauvegarde = await client.post(url, json={"content": "Vouvoyez-moi.", "revision": revision})
    assert sauvegarde.status_code == 200
    avant = len(fournisseur[2])
    reponse = await client.post("/api/chat/send", json={
        "message": "Programme ce briefing tous les matins à 8 heures.",
        "stream": stream,
    })
    assert reponse.status_code == 200
    assert len(fournisseur[2]) == avant
    if stream:
        evenements = _parse_chunks(reponse.text.splitlines())
        assert [e["type"] for e in evenements] == ["text", "done"]
        texte = evenements[0]["content"]
    else:
        assert reponse.json()["confirmations"] is None
        texte = reponse.json()["content"]
    # 0.93 : le point se programme, la réponse n'annonce plus une limite levée.
    assert texte.startswith("Voici ce que contiendra ce point")
    assert "tu " not in texte.casefold()
    assert "Je ne peux pas" not in texte
    assert (await client.get(url)).json()["content"] == "Vouvoyez-moi."


@pytest.mark.asyncio
@pytest.mark.parametrize("outil", ["read_text_file", "list_directory"])
async def test_consultation_apres_vouvoyez_moi(profil, client, monkeypatch, outil):  # noqa: F811
    """j-parite-036. Le reçu de Jeanne reste distinct du texte de son document."""
    from types import SimpleNamespace

    from tests.test_dossier_par_le_chat_fichiers import SOUS_DOSSIER, _confirmer, _service

    url = "/api/config/therese-md"
    revision = (await client.get(url)).json()["revision"]
    sauvegarde = await client.post(url, json={"content": "Vouvoyez-moi.", "revision": revision})
    assert sauvegarde.status_code == 200
    brut = "[FILE] Essai PROPULSER.md" if outil == "list_directory" else "Tu peux garder ta demande telle quelle."
    resultat = SimpleNamespace(success=True, result={"content": [{"type": "text", "text": brut}]})
    recu = await _confirmer(client, monkeypatch, _service(resultat), f"fichiers__{outil}", {"path": SOUS_DOSSIER})
    assert recu["status"] == "executed"
    phrase = recu["result"]
    if outil == "read_text_file":
        assert brut in phrase
    suite = phrase.split("aucun fichier.")[-1]
    assert "joins" not in suite and "ta demande" not in suite
    assert "joindre" in suite.casefold() and "accord" in suite
    assert (await client.get(url)).json()["content"] == "Vouvoyez-moi."
