"""Geste 6 de Lite, sans projet et sans fichier indexé."""

import json
from unittest.mock import AsyncMock

import pytest
from app.services import llm
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent

DEMANDE = "Dis-moi quels fichiers tu peux lire dans ce dossier. Ne modifie rien."
PRESENTATION = (
    "Présente-moi le contenu de ce dossier en cinq lignes. Ne modifie aucun fichier. "
    "Indique ce que tu peux lire et ce qui te manque."
)


@pytest.mark.asyncio
@pytest.mark.parametrize("demande", [DEMANDE, PRESENTATION], ids=["inventaire", "presentation"])
@pytest.mark.parametrize("dans_le_dossier_de_travail", [True, False])
async def test_le_geste_6_inventorie_le_dossier_autorise_sans_modifier_les_sources(
    client, monkeypatch, tmp_path, dans_le_dossier_de_travail, demande,
):
    travail = tmp_path / "Dossier de test"
    travail.mkdir()
    dossier_du_volet = (travail if dans_le_dossier_de_travail else tmp_path / "Autre dossier").resolve()
    dossier_du_volet.mkdir(exist_ok=True)
    fichiers = {"fournitures.md": "Besoins du stand.", "marche-de-noel.md": "Plan du marché."}
    for nom, texte in fichiers.items():
        (dossier_du_volet / nom).write_text(texte, encoding="utf-8")
    (dossier_du_volet / ".cache.md").touch()
    (dossier_du_volet / "credentials.json").touch()
    dossier_choisi = await client.post("/api/config/working-directory", json={"path": str(travail)})
    assert dossier_choisi.status_code == 200
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())
    appels = []

    async def rapport_vide(*args, **kwargs):
        appels.append(True)
        yield StreamEvent(type="text", content="Je n’ai trouvé aucun fichier pour cette recherche.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", rapport_vide)
    reponse = await client.post("/api/chat/send", json={
        "message": demande, "repertoire_ouvert": str(dossier_du_volet),
        "stream": True, "include_memory": False,
    })
    assert reponse.status_code == 200
    texte = "".join(
        evenement["content"] for ligne in reponse.text.splitlines() if ligne.startswith("data: ")
        if (evenement := json.loads(ligne[6:]))["type"] == "text"
    )
    if dans_le_dossier_de_travail:
        assert all(nom in texte for nom in fichiers)
        assert "contenu" in texte
        assert all(contenu not in texte for contenu in fichiers.values())
        if demande == PRESENTATION:
            assert "joindre" in texte.lower()
            assert len(texte.splitlines()) <= 5
    else:
        assert "hors de ton dossier de travail" in texte
        assert all(nom not in texte for nom in fichiers)
    assert not appels
    assert "credentials.json" not in texte and ".cache.md" not in texte
    assert all((dossier_du_volet / nom).read_text(encoding="utf-8") == contenu for nom, contenu in fichiers.items())


@pytest.mark.parametrize("demande", [
    "Présente-moi le contenu de ce dossier et crée un classeur.",
    "Résume le contenu de ce dossier à partir des trois notes.",
    "Présente-moi le contenu de ce dossier en cinq lignes. Lis uniquement fournitures.md.",
])
async def test_un_inventaire_ne_remplace_pas_une_autre_demande(demande):
    from app.services.dossiers_du_chat import inventaire_du_volet

    session = AsyncMock()
    assert await inventaire_du_volet(session, demande, "/exemple") is None
    session.execute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("demande", [PRESENTATION, PRESENTATION.replace("cinq", "5"), DEMANDE])
async def test_un_dossier_plus_fourni_respecte_la_longueur_demandee(client, tmp_path, demande):
    dossier = tmp_path.resolve() / "Notes"
    dossier.mkdir()
    noms = [f"note-{i}.md" for i in range(7)]
    for nom in reversed(noms):
        (dossier / nom).write_text("Contenu réservé.")
    choix = await client.post("/api/config/working-directory", json={"path": str(dossier)})
    assert choix.status_code == 200
    reponse = await client.post("/api/chat/send", json={
        "message": demande, "repertoire_ouvert": str(dossier), "stream": True, "include_memory": False,
    })
    assert reponse.status_code == 200
    texte = "".join(
        evenement["content"] for ligne in reponse.text.splitlines() if ligne.startswith("data: ")
        if (evenement := json.loads(ligne[6:]))["type"] == "text"
    )
    assert "Contenu réservé" not in texte
    if demande == DEMANDE:
        assert all(nom in texte for nom in noms)
    else:
        assert len(texte.splitlines()) <= 5
        assert "7 fichiers" in texte and "joindre" in texte
        assert noms[0] in texte and noms[1] in texte
        assert noms[-1] not in texte
