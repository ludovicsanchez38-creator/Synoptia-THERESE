"""Contrat HTTP du dossier joint à une conversation de projet (j-metier-006)."""

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import AsyncClient

RAPPORT_BUREAU = "BUREAU-POMPE-731 : diamètre nominal 50 mm."
RAPPORT_TERRAIN = "TERRAIN-POMPE-842 : pression mesurée 4 bar."
CONTENU_IGNORE = b"BIN-IGNORE-953"
REPONSE_MODELE = "Voici les mesures relevées."


@pytest.fixture
def fournisseur_fictif(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    from app.services import llm
    from app.services.entity_extractor import EXTRACTION_SYSTEM_PROMPT
    from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent

    prompts = []

    async def flux(self, contexte, *args, **kwargs):
        # Après chaque réponse au fil de l'eau, THÉRÈSE cherche en arrière-plan les contacts cités. Cet appel arrive
        # quand il veut, parfois avant la fin de l'essai : il n'est pas une demande de la conversation.
        if EXTRACTION_SYSTEM_PROMPT in (contexte.system_prompt or ""):
            yield StreamEvent(type="text", content='{"contacts": [], "projects": []}')
            yield StreamEvent(type="done", stop_reason="end_turn")
            return
        prompts.append("\n".join([
            contexte.system_prompt or "",
            *(message.content for message in contexte.messages),
        ]))
        yield StreamEvent(type="text", content=REPONSE_MODELE)
        yield StreamEvent(type="done", stop_reason="end_turn")

    service = llm.LLMService(
        LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"),
    )
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(llm.LLMService, "stream_response_with_tools", flux)
    monkeypatch.setattr(llm.LLMService, "actualiser_fenetre_locale", AsyncMock())
    return prompts


@pytest.fixture
def racine(tmp_path: Path) -> Path:
    dossier = tmp_path / "projet-pompes"
    for sous_dossier, contenu in (
        ("bureau", RAPPORT_BUREAU),
        ("terrain", RAPPORT_TERRAIN),
    ):
        (dossier / sous_dossier).mkdir(parents=True)
        (dossier / sous_dossier / "rapport.txt").write_text(contenu, encoding="utf-8")
    (dossier / "export.zzz").write_bytes(CONTENU_IGNORE)
    return dossier


@pytest_asyncio.fixture
async def conversation(client: AsyncClient, racine: Path) -> str:
    projet = await client.post("/api/memory/projects", json={"name": "Projet pompes"})
    assert projet.status_code == 200, projet.text
    projet_id = projet.json()["id"]

    rattachement = await client.put(
        f"/api/projects/{projet_id}/sync/racine",
        json={"chemin": str(racine)},
    )
    assert rattachement.status_code == 200, rattachement.text

    creation = await client.post("/api/chat/conversations", json={"title": "Bilan"})
    assert creation.status_code == 200, creation.text
    conversation_id = creation.json()["id"]

    liaison = await client.patch(
        f"/api/chat/conversations/{conversation_id}/project",
        json={"project_id": projet_id},
    )
    assert liaison.status_code == 200, liaison.text
    return conversation_id


async def demander_apercu(client: AsyncClient, conversation: str) -> dict:
    reponse = await client.post(f"/api/chat/conversations/{conversation}/dossier/apercu")
    assert reponse.status_code == 200, f"Aperçu HTTP {reponse.status_code} : {reponse.text}"
    return reponse.json()


@pytest.mark.asyncio
@pytest.mark.parametrize(("phrase", "chemin", "analyse", "decision"), [
    pytest.param(
        "À partir de ces trois notes, prépare une petite page qui sépare ce qui est décidé et ce qui reste à faire. "
        "Enregistre-la dans ce dossier, puis ouvre-la pour vérifier qu’elle s’affiche.",
        "sortie/decisions.md", True, "confirmer", id="g13",
    ),
    pytest.param(
        "Note dans notes/ce-qui-a-marche.md ce qui nous a permis d’obtenir ce résultat : le format, la vérification, "
        "les questions que tu m’as posées et les informations à ne pas inventer.",
        "notes/ce-qui-a-marche.md", False, "confirmer", id="g37",
    ),
    pytest.param(
        "Crée une page wiki/stand-du-marche.md qui rassemble ce que nous savons du stand, avec le document source "
        "de chaque ligne. Ne modifie pas les sources.",
        "wiki/stand-du-marche.md", False, "confirmer", id="g42",
    ),
    pytest.param(
        "Prépare mon briefing à partir des fichiers du dossier sources. Dans sortie, crée une synthèse avec les "
        "décisions confirmées, les questions à trancher et le nom du fichier source pour chaque point. "
        "Ne complète pas une date ou un responsable absent. N’envoie rien. Si une source manque, indique-le avant de poursuivre.",
        "sortie/briefing.md", True, "confirmer", id="g56",
    ),
    pytest.param(
        "Écris une synthèse dans sortie/briefing.md.", "sortie/briefing.md", True, "annuler", id="annulation",
    ),
    pytest.param(
        "Écris une synthèse dans sortie/briefing.md.", "sortie/briefing.md", True, "arreter", id="arret-connecteur",
    ),
    pytest.param(
        "Écris une synthèse dans sortie/briefing.md.", "sortie/briefing.md", True, "fichier-existant", id="cible-creee",
    ),
    pytest.param(
        "Écris une synthèse dans sortie/briefing.md.", "sortie/briefing.md", True, "autre-dossier", id="racine-differente",
    ),
])
async def test_page_lite_dans_le_projet(
    client, conversation, racine, fournisseur_fictif, monkeypatch, phrase, chemin, analyse, decision,
):
    from app.routers import chat
    from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE
    from app.services.llm import get_llm_service
    from app.services.mcp_service import (
        MCPServer,
        MCPServerStatus,
        MCPService,
        MCPTool,
        ToolCallResult,
    )
    from app.services.providers.base import StreamEvent, ToolCall

    fichier = racine / chemin
    fichier.parent.mkdir()
    outil = "fichiers__write_file"
    contenu = "# Marché de Noël\n\n- Emplacement réservé [marche-de-noel.md].\n"
    sources = racine / "sources"
    sources.mkdir()
    (sources / "marche-de-noel.md").write_text("Emplacement réservé.", encoding="utf-8")
    (sources / "fournitures.md").write_text("Le houx reste à confirmer.", encoding="utf-8")
    (sources / "mairie.md").write_text("Le responsable n’est pas encore désigné.", encoding="utf-8")
    connecteurs = MCPService()
    connecteurs.servers["fichiers"] = MCPServer(
        id="fichiers", name="Fichiers", command=FICHIERS_COMMANDE,
        args=[*FICHIERS_ARGUMENTS, str(racine)],
        status=MCPServerStatus.RUNNING,
        tools=[
            MCPTool("write_file", "", {"properties": {"path": {}, "content": {}}}, "fichiers"),
            MCPTool("read_text_file", "", {}, "fichiers"),
        ],
    )
    connecteurs.servers["tiers"] = MCPServer(
        id="tiers", name="Autre connecteur", command="autre", status=MCPServerStatus.RUNNING,
        tools=[MCPTool("write_file", "", {}, "tiers")],
    )
    if decision == "autre-dossier":
        autre_dossier = racine.parent / "Autre projet"
        autre_dossier.mkdir()
        connecteurs.servers["fichiers"].args[-1] = str(autre_dossier)
    monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteurs)

    async def executer(nom, arguments):
        assert nom == outil
        assert Path(arguments["path"]) == fichier
        fichier.write_text(arguments["content"], encoding="utf-8")
        return ToolCallResult(tool_name="write_file", server_id="fichiers", success=True, result="OK")

    appel = AsyncMock(side_effect=executer)
    monkeypatch.setattr(connecteurs, "execute_tool_call", appel)
    outils_recus = []

    async def flux(contexte, outils):
        assert contexte.messages[-1].content == phrase
        noms = {o["function"]["name"] for o in outils or []}
        outils_recus.append(noms)
        if analyse:
            assert "Emplacement réservé." in contexte.system_prompt
            assert str(racine) not in contexte.system_prompt
        if outil in noms:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="page", name=outil, arguments={"path": chemin, "content": contenu},
            ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    service = get_llm_service()
    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)
    apercu = await demander_apercu(client, conversation) if analyse else None
    envoi = await client.post("/api/chat/send", json=demande(
        conversation, True, message=phrase, disable_tools=False,
        **({"dossier_apercu_id": apercu["id"], "dossier_confirme": True} if apercu else {}),
    ))
    assert envoi.status_code == 200
    cartes = [
        bloc["confirmation"] for ligne in envoi.text.splitlines() if ligne.startswith("data: ")
        if (bloc := json.loads(ligne[6:]))["type"] == "confirmation_required"
    ]
    if decision == "autre-dossier":
        assert outils_recus == [{"generate_document"}]
        assert cartes == []
        appel.assert_not_awaited()
        assert not fichier.exists()
        return
    assert [carte["tool_name"] for carte in cartes] == [outil]
    if analyse:
        assert outils_recus == [{"generate_document", outil}]
    assert cartes[0]["arguments"]["path"] == str(fichier)
    assert cartes[0]["arguments"]["_chemin_page_projet"] == chemin
    assert cartes[0]["arguments"]["content"] == contenu
    assert "_page_projet" not in cartes[0]["arguments"]
    retour = await client.get(f"/api/chat/conversations/{conversation}/confirmations")
    assert retour.status_code == 200
    assert retour.json()["confirmations"] == cartes
    appel.assert_not_awaited()
    assert not fichier.exists()

    if decision == "arreter":
        connecteurs.servers["fichiers"].status = MCPServerStatus.STOPPED
    elif decision == "fichier-existant":
        fichier.write_text("Version rédigée par Camille.", encoding="utf-8")
    confirmation = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cartes[0]["confirmation_id"], "approved": decision != "annuler",
        "conversation_id": conversation,
    })
    assert confirmation.status_code == 200
    if decision != "confirmer":
        assert confirmation.json()["status"] == ("cancelled" if decision == "annuler" else "refused")
        appel.assert_not_awaited()
        if decision == "fichier-existant":
            assert fichier.read_text(encoding="utf-8") == "Version rédigée par Camille."
        else:
            assert not fichier.exists()
        return
    assert confirmation.json()["status"] == "executed"
    assert "relue" in confirmation.json()["result"]
    assert fichier.name in confirmation.json()["result"]
    assert (contenu in confirmation.json()["result"]) == ("ouvre-la" in phrase)
    appel.assert_awaited_once()
    assert fichier.read_text(encoding="utf-8") == contenu
    assert (sources / "marche-de-noel.md").read_text(encoding="utf-8") == "Emplacement réservé."


def demande(conversation: str, stream: bool, **dossier) -> dict:
    return {
        "conversation_id": conversation,
        "message": "Résume les mesures du dossier.",
        "include_memory": False,
        "disable_tools": True,
        "stream": stream,
        **dossier,
    }


@pytest.mark.asyncio
async def test_le_dossier_distingue_une_decision_des_precisions_manquantes(
    client, conversation, racine, fournisseur_fictif,
):
    note = racine / "marche-de-noel.md"
    note.write_text("Emplacement réservé.", encoding="utf-8")
    apercu = await demander_apercu(client, conversation)
    requete = demande(conversation, True, dossier_apercu_id=apercu["id"], dossier_confirme=True)
    requete["message"] = "Prépare le suivi avec les décisions confirmées, les propositions et les informations manquantes."

    reponse = await client.post("/api/chat/send", json=requete)

    assert reponse.status_code == 200, reponse.text
    prompt, = fournisseur_fictif
    assert "« Emplacement réservé. » confirme la réservation" in prompt
    assert "indique séparément l’adresse à préciser" in prompt
    assert "Une proposition reste une proposition" in prompt
    assert "Un responsable non désigné relève des points à traiter" in prompt
    assert note.read_text(encoding="utf-8") == "Emplacement réservé."


@pytest.mark.asyncio
async def test_apercu_decrit_les_fichiers_sans_appeler_le_modele(
    client, conversation, racine, fournisseur_fictif
):
    apercu = await demander_apercu(client, conversation)

    assert apercu["id"]
    assert {
        (fichier["chemin"], fichier["format"], fichier["octets"])
        for fichier in apercu["lus"]
    } == {
        ("bureau/rapport.txt", "txt", len(RAPPORT_BUREAU.encode())),
        ("terrain/rapport.txt", "txt", len(RAPPORT_TERRAIN.encode())),
    }
    assert apercu["octets_lus"] == len((RAPPORT_BUREAU + RAPPORT_TERRAIN).encode())
    assert [
        (fichier["chemin"], fichier["format"], fichier["octets"])
        for fichier in apercu["ignores"]
    ] == [("export.zzz", "zzz", len(CONTENU_IGNORE))]
    assert apercu["ignores"][0]["motif"]
    assert str(racine) not in json.dumps(apercu)
    assert "BUREAU-POMPE-731" not in json.dumps(apercu)
    assert fournisseur_fictif == []


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("accord", [{}, {"dossier_confirme": False}])
async def test_envoi_sans_accord_explicite_refuse_avant_appel(
    client, conversation, fournisseur_fictif, stream, accord
):
    apercu = await demander_apercu(client, conversation)
    reponse = await client.post(
        "/api/chat/send",
        json=demande(conversation, stream, dossier_apercu_id=apercu["id"], **accord),
    )

    assert fournisseur_fictif == []
    assert reponse.status_code == 409, reponse.text
    messages = await client.get(f"/api/chat/conversations/{conversation}/messages")
    assert messages.status_code == 200, messages.text
    assert messages.json() == []


@pytest.mark.asyncio
async def test_envoi_sans_apercu_valide_refuse_avant_appel(
    client, conversation, fournisseur_fictif
):
    reponse = await client.post(
        "/api/chat/send",
        json=demande(
            conversation, False, dossier_apercu_id="apercu-inconnu", dossier_confirme=True
        ),
    )

    assert reponse.status_code == 409, f"Accord sans aperçu : HTTP {reponse.status_code}"
    assert fournisseur_fictif == []


@pytest.mark.asyncio
async def test_fichier_change_apres_apercu_impose_une_nouvelle_validation(
    client, conversation, racine, fournisseur_fictif
):
    apercu = await demander_apercu(client, conversation)
    fichier = racine / "terrain" / "rapport.txt"
    fichier.write_text(RAPPORT_TERRAIN.replace("4 bar", "5 bar"), encoding="utf-8")

    reponse = await client.post(
        "/api/chat/send",
        json=demande(conversation, False, dossier_apercu_id=apercu["id"], dossier_confirme=True),
    )

    assert reponse.status_code == 409, reponse.text
    assert fournisseur_fictif == []


@pytest.mark.asyncio
async def test_racine_detachee_apres_apercu_refuse_envoi(
    client, conversation, fournisseur_fictif
):
    apercu = await demander_apercu(client, conversation)
    fiche = await client.get(f"/api/chat/conversations/{conversation}")
    assert fiche.status_code == 200, fiche.text
    projet_id = fiche.json()["project_id"]
    assert projet_id
    detachement = await client.delete(f"/api/projects/{projet_id}/sync/racine")
    assert detachement.status_code == 200, detachement.text

    reponse = await client.post(
        "/api/chat/send",
        json=demande(conversation, False, dossier_apercu_id=apercu["id"], dossier_confirme=True),
    )

    assert reponse.status_code == 409, reponse.text
    assert fournisseur_fictif == []
    messages = await client.get(f"/api/chat/conversations/{conversation}/messages")
    assert messages.status_code == 200, messages.text
    assert messages.json() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_apercu_refuse_dans_une_autre_conversation_du_meme_projet(
    client, conversation, fournisseur_fictif, stream
):
    apercu = await demander_apercu(client, conversation)
    fiche = await client.get(f"/api/chat/conversations/{conversation}")
    assert fiche.status_code == 200, fiche.text
    projet_id = fiche.json()["project_id"]
    assert projet_id
    creation = await client.post("/api/chat/conversations", json={"title": "Autre bilan"})
    assert creation.status_code == 200, creation.text
    autre = creation.json()["id"]
    liaison = await client.patch(
        f"/api/chat/conversations/{autre}/project", json={"project_id": projet_id},
    )
    assert liaison.status_code == 200, liaison.text

    reponse = await client.post(
        "/api/chat/send",
        json=demande(autre, stream, dossier_apercu_id=apercu["id"], dossier_confirme=True),
    )

    assert reponse.status_code == 409, reponse.text
    assert fournisseur_fictif == []
    for identifiant in (conversation, autre):
        messages = await client.get(f"/api/chat/conversations/{identifiant}/messages")
        assert messages.status_code == 200, messages.text
        assert messages.json() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("destination", [
    {"model": "gemma4:12b"},
    {"base_url": "http://127.0.0.1:18509"},
], ids=["autre-modele", "autre-adresse"])
async def test_apercu_refuse_si_la_destination_change(
    client, conversation, fournisseur_fictif, monkeypatch, stream, destination
):
    from app.services.llm import get_llm_service

    apercu = await demander_apercu(client, conversation)
    service = get_llm_service()
    monkeypatch.setattr(service, "config", replace(service.config, **destination))

    reponse = await client.post(
        "/api/chat/send",
        json=demande(conversation, stream, dossier_apercu_id=apercu["id"], dossier_confirme=True),
    )

    assert reponse.status_code == 409, reponse.text
    assert fournisseur_fictif == []
    messages = await client.get(f"/api/chat/conversations/{conversation}/messages")
    assert messages.status_code == 200, messages.text
    assert messages.json() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_envoi_confirme_limite_le_contexte_et_conserve_les_references(
    client, conversation, racine, fournisseur_fictif, stream
):
    apercu = await demander_apercu(client, conversation)
    reponse = await client.post(
        "/api/chat/send",
        json=demande(conversation, stream, dossier_apercu_id=apercu["id"], dossier_confirme=True),
    )

    assert reponse.status_code == 200, reponse.text
    if stream:
        evenements = [
            json.loads(ligne.removeprefix("data: "))
            for ligne in reponse.text.splitlines()
            if ligne.startswith("data: ")
        ]
        assert [e["content"] for e in evenements if e["type"] == "text"] == [REPONSE_MODELE]
        assert evenements[-1]["type"] == "done"
    else:
        assert reponse.json()["content"] == REPONSE_MODELE
    assert len(fournisseur_fictif) == 1
    prompt = fournisseur_fictif[0]
    assert RAPPORT_BUREAU in prompt
    assert RAPPORT_TERRAIN in prompt
    assert "bureau/rapport.txt" in prompt
    assert "terrain/rapport.txt" in prompt
    assert CONTENU_IGNORE.decode() not in prompt
    assert str(racine) not in prompt

    messages = await client.get(f"/api/chat/conversations/{conversation}/messages")
    assert messages.status_code == 200, messages.text
    assert [message["role"] for message in messages.json()] == ["user", "assistant"]
    donnees = json.loads(messages.json()[-1]["extra_data"])
    assert sorted(donnees["references_dossier"]) == ["bureau/rapport.txt", "terrain/rapport.txt"]


@pytest.mark.asyncio
async def test_apercu_deja_confirme_ne_peut_pas_resservir(client, conversation, fournisseur_fictif):
    apercu = await demander_apercu(client, conversation)
    requete = demande(conversation, False, dossier_apercu_id=apercu["id"], dossier_confirme=True)
    premier_envoi = await client.post("/api/chat/send", json=requete)
    assert premier_envoi.status_code == 200, premier_envoi.text
    assert len(fournisseur_fictif) == 1

    second_envoi = await client.post("/api/chat/send", json=requete)

    assert second_envoi.status_code == 409, second_envoi.text
    assert len(fournisseur_fictif) == 1
    messages = await client.get(f"/api/chat/conversations/{conversation}/messages")
    assert messages.status_code == 200, messages.text
    assert [message["role"] for message in messages.json()] == ["user", "assistant"]


@pytest.mark.asyncio
async def test_tour_suivant_garde_les_references_sans_renvoyer_le_dossier(
    client, conversation, fournisseur_fictif
):
    apercu = await demander_apercu(client, conversation)
    premiere_reponse = await client.post(
        "/api/chat/send",
        json=demande(conversation, False, dossier_apercu_id=apercu["id"], dossier_confirme=True),
    )
    assert premiere_reponse.status_code == 200, premiere_reponse.text
    assert len(fournisseur_fictif) == 1
    assert RAPPORT_BUREAU in fournisseur_fictif[0]
    assert RAPPORT_TERRAIN in fournisseur_fictif[0]

    relance = "Merci. Donne-moi une liste de prochaines étapes."
    seconde_reponse = await client.post(
        "/api/chat/send", json=demande(conversation, False, message=relance)
    )
    assert seconde_reponse.status_code == 200, seconde_reponse.text
    assert len(fournisseur_fictif) == 2
    prompt = fournisseur_fictif[1]
    assert relance in prompt
    assert "BUREAU-POMPE-731" not in prompt
    assert "TERRAIN-POMPE-842" not in prompt

    historique = await client.get(f"/api/chat/conversations/{conversation}/messages")
    assert historique.status_code == 200, historique.text
    messages = historique.json()
    assert [message["role"] for message in messages] == ["user", "assistant", "user", "assistant"]
    assert messages[1]["content"] == REPONSE_MODELE
    premier_tour = json.loads(messages[1]["extra_data"])
    second_tour = json.loads(messages[3]["extra_data"] or "{}")
    assert sorted(premier_tour["references_dossier"]) == ["bureau/rapport.txt", "terrain/rapport.txt"]
    assert not second_tour.get("references_dossier")


@pytest.mark.asyncio
async def test_apercu_ecarte_les_fichiers_masques_et_vides(
    client, conversation, racine, fournisseur_fictif
):
    (racine / ".prive.txt").write_text("CONTENU-MASQUE", encoding="utf-8")
    (racine / "vide.txt").write_text("  \n", encoding="utf-8")
    (racine / ".archives").mkdir()
    (racine / ".archives" / "ancien.txt").write_text("ARCHIVE-MASQUEE", encoding="utf-8")

    apercu = await demander_apercu(client, conversation)

    ignores = {fichier["chemin"]: fichier["motif"] for fichier in apercu["ignores"]}
    assert ignores[".prive.txt"] == "Fichier masqué"
    assert ignores[".archives/"] == "Dossier masqué, technique ou lié"
    assert ignores["vide.txt"] == "Aucun texte exploitable"
    assert all(fichier["chemin"].endswith("/rapport.txt") for fichier in apercu["lus"])
    reponse = await client.post(
        "/api/chat/send",
        json=demande(conversation, False, dossier_apercu_id=apercu["id"], dossier_confirme=True),
    )
    assert reponse.status_code == 200, reponse.text
    assert len(fournisseur_fictif) == 1
    assert "CONTENU-MASQUE" not in fournisseur_fictif[0]
    assert "ARCHIVE-MASQUEE" not in fournisseur_fictif[0]


@pytest.mark.asyncio
async def test_modele_distant_garde_le_consentement_documents(
    client, conversation, fournisseur_fictif, monkeypatch
):
    from app.services.consentements import accord_valide
    from app.services.llm import get_llm_service

    service = get_llm_service()
    monkeypatch.setattr(service, "config", replace(service.config, base_url="http://127.0.0.2:18509"))
    assert not accord_valide("documents", "ollama-cloud")
    apercu = await demander_apercu(client, conversation)
    assert apercu["fournisseur"] == "ollama-cloud"
    assert apercu["adresse"] == "http://127.0.0.2:18509"

    reponse = await client.post(
        "/api/chat/send",
        json=demande(conversation, True, dossier_apercu_id=apercu["id"], dossier_confirme=True),
    )

    assert reponse.status_code == 409, reponse.text
    assert "Autorise les documents" in reponse.text
    assert fournisseur_fictif == []


@pytest.mark.asyncio
async def test_transport_du_dossier_garde_le_modele_approuve(
    client, conversation, monkeypatch
):
    from app.services import llm
    from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall

    config = LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:18509")
    service = llm.LLMService(config)
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())
    replis = []
    transports = []

    def repli():
        replis.append(True)
        return replace(config, model="autre-modele")

    class Simulateur:
        async def stream(self, system, messages, tools):
            assert RAPPORT_BUREAU in system
            assert not tools
            yield StreamEvent(type="text", content=REPONSE_MODELE)
            yield StreamEvent(
                type="tool_call", tool_call=ToolCall(id="imprevu", name="read_emails", arguments={}),
            )
            yield StreamEvent(type="done", stop_reason="tool_calls")

    async def construire(destination):
        transports.append((destination.provider, destination.model, destination.base_url))
        return Simulateur()

    monkeypatch.setattr(service, "_resolve_with_circuit_breaker", repli)
    monkeypatch.setattr(service, "_provider_pour", construire)
    appel_outil = AsyncMock(side_effect=AssertionError("Un outil a été appelé"))
    monkeypatch.setattr(service, "continue_with_tool_results", appel_outil)
    apercu = await demander_apercu(client, conversation)

    reponse = await client.post(
        "/api/chat/send",
        json=demande(conversation, True, dossier_apercu_id=apercu["id"], dossier_confirme=True),
    )

    assert reponse.status_code == 200, reponse.text
    evenements = [
        json.loads(ligne.removeprefix("data: "))
        for ligne in reponse.text.splitlines()
        if ligne.startswith("data: ")
    ]
    assert [e["content"] for e in evenements if e["type"] == "text"] == [REPONSE_MODELE]
    assert evenements[-1]["references_dossier"] == ["bureau/rapport.txt", "terrain/rapport.txt"]
    assert replis == []
    assert transports == [(config.provider, config.model, config.base_url)]
    assert not appel_outil.called


@pytest.mark.asyncio
@pytest.mark.parametrize(("demande_lite", "format", "contenu"), [
    (
        "Crée un PDF d’une page qui sépare ce qui est décidé et ce qui reste à faire "
        "pour le marché de Noël, avec la note d’où vient chaque ligne.",
        "pdf",
        "## Décidé\n- Diamètre nominal de 50 mm (bureau/rapport.txt).\n"
        "## À faire\n- Vérifier la pression (terrain/rapport.txt).",
    ),
    (
        "Je veux préparer ma réunion avec un petit outil de suivi. À partir des trois notes du dossier, "
        "crée un classeur Excel : une ligne par point, avec les colonnes Point, Statut "
        "(décision confirmée, proposition ou information manquante), Qui et Source. "
        "Mets des filtres sur les colonnes pour que je puisse trier par statut.",
        "xlsx",
        "| Point | Statut | Qui | Source |\n|---|---|---|---|\n"
        "| Diamètre nominal de 50 mm | décision confirmée | | bureau/rapport.txt |",
    ),
])
async def test_analyser_puis_creer_sans_redemander_le_document(
    client, conversation, monkeypatch, tmp_path, demande_lite, format, contenu,
):
    from app.services import llm
    from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall
    from app.services.skills import registry
    from app.services.skills.pdf_generator import PdfSkill
    from app.services.skills.xlsx_generator import XlsxSkill

    sorties = tmp_path / "sorties"
    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=sorties))
    registre = registry.SkillsRegistry()
    registre.register(PdfSkill(registre.output_dir))
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())

    outils_recus = []

    async def flux(contexte, outils):
        assert contexte.messages[-1].content == demande_lite
        assert RAPPORT_BUREAU in contexte.system_prompt
        outils_recus.append([o["function"]["name"] for o in outils or []])
        if "generate_document" in outils_recus[-1]:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="document", name="generate_document",
                arguments={"format": format, "title": "Marché de Noël", "content": contenu},
            ))
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="imprevu", name="read_emails", arguments={},
            ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(contexte, texte, appels, resultats, outils, **kwargs):
        yield StreamEvent(type="text", content="Tu peux confirmer la création du document.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)
    apercu = await demander_apercu(client, conversation)
    envoi = await client.post("/api/chat/send", json=demande(
        conversation, True, message=demande_lite, disable_tools=False,
        dossier_apercu_id=apercu["id"], dossier_confirme=True,
    ))
    assert envoi.status_code == 200
    assert outils_recus == [["generate_document"]]
    cartes = [
        evenement["confirmation"] for ligne in envoi.text.splitlines() if ligne.startswith("data: ")
        if (evenement := json.loads(ligne[6:]))["type"] == "confirmation_required"
    ]
    assert [carte["tool_name"] for carte in cartes] == ["generate_document"]
    assert list(registre.output_dir.iterdir()) == []

    confirmation = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cartes[0]["confirmation_id"], "approved": True,
        "conversation_id": conversation,
    })
    assert confirmation.status_code == 200
    fiche = confirmation.json()
    assert fiche["status"] == "executed"
    [document] = fiche["skill_files"]
    fichier = registre.output_dir / document["file_name"]
    assert document["format"] == format
    assert fichier.read_bytes().startswith(b"%PDF-" if format == "pdf" else b"PK")
    if format == "xlsx":
        from openpyxl import load_workbook

        classeur = load_workbook(fichier)
        try:
            tableau = classeur.active
            assert tableau["A3"].value == "Point"
            assert tableau["D4"].value == "bureau/rapport.txt"
            assert tableau.auto_filter.ref == "A3:D4"
        finally:
            classeur.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_dossier_dimensionne_et_attribue_sur_la_destination_approuvee(
    client, conversation, monkeypatch, stream
):
    from app.services import llm
    from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent

    config = LLMConfig(
        LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:18509",
        context_window=32768,
    )
    service = llm.LLMService(config)
    monkeypatch.setattr(llm, "_llm_service", service)
    fenetres = []

    async def actualiser(destination=None):
        (destination or service.config).context_window = 8192

    class Simulateur:
        async def stream(self, system, messages, tools):
            # Un autre échange a fini pendant que celui-ci attendait le modèle.
            service.fournisseur_effectif = "openai"
            service.modele_effectif = "modele-autre-echange"
            yield StreamEvent(type="text", content=REPONSE_MODELE)
            yield StreamEvent(type="done", stop_reason="end_turn")

    async def construire(destination):
        fenetres.append(destination.context_window)
        return Simulateur()

    monkeypatch.setattr(service, "actualiser_fenetre_locale", actualiser)
    monkeypatch.setattr(service, "_provider_pour", construire)
    apercu = await demander_apercu(client, conversation)
    envoi = await client.post(
        "/api/chat/send",
        json=demande(conversation, stream, dossier_apercu_id=apercu["id"], dossier_confirme=True),
    )
    assert envoi.status_code == 200, envoi.text
    historique = await client.get(f"/api/chat/conversations/{conversation}/messages")
    assert historique.status_code == 200, historique.text
    reponse = historique.json()[-1]
    observe = (fenetres, reponse["provider"], reponse["model"])
    attendu = ([8192], "ollama", "gemma4:4b")
    assert observe == attendu


@pytest.mark.asyncio
@pytest.mark.parametrize("phrase", [
    pytest.param(
        "Prépare mon briefing à partir des fichiers du dossier sources. Envoie-moi ici les décisions confirmées "
        "et les questions à trancher, avec le nom du fichier source pour chaque point. Ne complète pas une date "
        "absente et n’envoie rien à personne d’autre.", id="briefing",
    ),
    pytest.param(
        "Propose des consignes pour ce projet : son objectif, les sources autorisées, le résultat attendu "
        "et la façon de le vérifier. Demande avant de modifier une source ou de partager quoi que ce soit. "
        "Présente-les-moi avant de les enregistrer.", id="consignes",
    ),
])
async def test_analyser_puis_repondre_dans_le_fil_sans_proposer_de_fichier(
    client, conversation, racine, fournisseur_fictif, monkeypatch, phrase,
):
    from app.services.llm import get_llm_service
    from app.services.providers.base import StreamEvent, ToolCall

    proposition = "Contrôler le diamètre de 50 mm [bureau/rapport.txt]."
    appels = []

    async def flux(contexte, outils):
        assert contexte.messages[-1].content == phrase
        assert RAPPORT_BUREAU in contexte.system_prompt
        appels.append([outil["function"]["name"] for outil in outils or []])
        if "generate_document" in appels[-1]:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="document", name="generate_document",
                arguments={"format": "docx" if "consignes" in phrase else "pdf",
                           "title": "Analyse des sources", "content": proposition},
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")
        else:
            yield StreamEvent(type="text", content=proposition)
            yield StreamEvent(type="done", stop_reason="end_turn")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="text", content="Confirme le document pour l’envoi.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    service = get_llm_service()
    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)
    apercu = await demander_apercu(client, conversation)
    envoi = await client.post("/api/chat/send", json=demande(
        conversation, True, message=phrase, disable_tools=False,
        dossier_apercu_id=apercu["id"], dossier_confirme=True,
    ))
    assert envoi.status_code == 200
    evenements = [json.loads(ligne[6:]) for ligne in envoi.text.splitlines() if ligne.startswith("data: ")]
    assert not [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"]
    assert "".join(e["content"] for e in evenements if e["type"] == "text") == proposition
    assert appels == [[]]
    assert (racine / "bureau/rapport.txt").read_text(encoding="utf-8") == RAPPORT_BUREAU


@pytest.mark.asyncio
@pytest.mark.parametrize("phrase", [
    "Envoie-moi ici le PDF des décisions confirmées, avec les sources.",
    "Réponds ici en deux lignes puis crée aussi un classeur de suivi.",
    "Crée un PDF à part, ne modifie rien.",
    "Rédige une synthèse dans sortie/stand.md. Ne modifie rien d’autre.",
    "Propose des consignes pour le projet dans un document Word. Montre-les-moi avant de les enregistrer.",
])
async def test_la_demande_de_fichier_dans_le_fil_garde_la_creation(
    client, conversation, fournisseur_fictif, monkeypatch, phrase,
):
    from app.services.llm import get_llm_service
    from app.services.providers.base import StreamEvent

    outils_recus = []

    async def flux(contexte, outils):
        outils_recus.append([outil["function"]["name"] for outil in outils or []])
        yield StreamEvent(type="text", content="Voici le bilan.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(get_llm_service(), "stream_response_with_tools", flux)
    apercu = await demander_apercu(client, conversation)
    envoi = await client.post("/api/chat/send", json=demande(
        conversation, True, message=phrase, disable_tools=False,
        dossier_apercu_id=apercu["id"], dossier_confirme=True,
    ))
    assert envoi.status_code == 200
    assert outils_recus == [["generate_document"]]


@pytest.mark.asyncio
@pytest.mark.parametrize(("extension", "faute", "gabarit"), [
    ("pdf", "marche-de-nol.md", "## Décidé\n- Emplacement réservé. Source : [sources/NOTE]"),
    ("xlsx", "marche-de-nouel.md", "| Point | Source |\n|---|---|\n| Réservé | sources/NOTE |"),
])
async def test_seule_la_note_du_dossier_confirme_est_citee_sur_la_carte_et_dans_le_fichier(
    client, conversation, racine, monkeypatch, tmp_path, extension, faute, gabarit,
):
    """j-lite-115, gestes 21 et 29. Le premier appel invente le chemin de la note."""
    from app.services import llm
    from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall
    from app.services.skills import registry
    from app.services.skills.pdf_generator import PdfSkill
    from app.services.skills.xlsx_generator import XlsxSkill

    note = "marche-de-noel.md"
    (racine / "sources").mkdir()
    (racine / "sources" / note).write_text("Emplacement réservé.", encoding="utf-8")
    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path / "sorties"))
    registre = registry.SkillsRegistry()
    registre.register(PdfSkill(registre.output_dir))
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())

    def document(nom):
        arguments = {"format": extension, "title": "Marché", "content": gabarit.replace("NOTE", nom)}
        return StreamEvent(type="tool_call", tool_call=ToolCall(id=nom, name="generate_document", arguments=arguments))

    async def flux(contexte, outils):
        if outils:
            yield document(faute)
        yield StreamEvent(type="done", stop_reason="tool_calls" if outils else "end_turn")

    refus = []

    async def suite(contexte, texte, appels, resultats, outils, **kwargs):
        if resultats[0].is_error and not refus:
            refus.append(resultats[0].result)
            yield document(note)
            yield StreamEvent(type="done", stop_reason="tool_calls")
        else:
            yield StreamEvent(type="text", content="Vérifie la carte.")
            yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)
    apercu = await demander_apercu(client, conversation)
    envoi = await client.post("/api/chat/send", json=demande(
        conversation, True, message=f"Crée un document {extension} avec le nom de la note source.",
        disable_tools=False, dossier_apercu_id=apercu["id"], dossier_confirme=True,
    ))
    assert envoi.status_code == 200
    cartes = [
        evenement["confirmation"] for ligne in envoi.text.splitlines() if ligne.startswith("data: ")
        if (evenement := json.loads(ligne[6:]))["type"] == "confirmation_required"
    ]
    assert len(cartes) == 1
    assert cartes[0]["arguments"]["content"] == gabarit.replace("NOTE", note)
    assert len(refus) == 1 and "chemin" in refus[0]
    assert list(registre.output_dir.iterdir()) == []
    accord = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cartes[0]["confirmation_id"], "approved": True, "conversation_id": conversation,
    })
    assert accord.json()["status"] == "executed"
    [fichier] = registre.output_dir.iterdir()
    if extension == "pdf":
        from pypdf import PdfReader

        texte = PdfReader(fichier).pages[0].extract_text()
        assert "sources/" + note in texte and faute not in texte
    else:
        from openpyxl import load_workbook

        classeur = load_workbook(fichier)
        try:
            assert classeur.active["B4"].value == "sources/" + note
        finally:
            classeur.close()


def test_seules_les_citations_du_lot_lu_sont_controlees():
    from app.services.dossier_projet import refus_de_citation

    sources = ("notes/Bilan annuel.md", "notes/rapport.txt", "aide.md")
    assert refus_de_citation("[notes/bilan.md]", ()) is None
    assert refus_de_citation("[notes/Bilan annuel.md] et [`notes/rapport.txt`]", sources) is None
    assert refus_de_citation("[notes/externe.md](https://exemple.fr)", sources) is None
    assert refus_de_citation("À produire dans notes/synthèse.md.", sources) is None
    assert refus_de_citation("| Livrable | Source |\n|---|---|\n| notes/bilan.md | notes/rapport.txt |", sources) is None
    assert refus_de_citation("| Source |\n|---|\n| [notes/rapport.txt] [aide.md] |", sources) is None
    assert refus_de_citation("| Source |\n|---|\n| notes/rapport.txt, aide.md |", sources) is None
    assert refus_de_citation("[notes/raport.txt]", sources)
    assert refus_de_citation("| Source |\n|---|\n| `notes/raport.txt` |", sources)


@pytest.mark.asyncio
@pytest.mark.parametrize(("demande", "existe", "note_seule"), [
    (
        "Note dans notes/ce-qui-a-marche.md ce qui nous a permis d’obtenir ce résultat : le format, la vérification, "
        "les questions que tu m’as posées et les informations à ne pas inventer.", True, True,
    ),
    ("Écris dans notes/ce-qui-a-marche.md les vérifications faites.", True, True),
    ("Enregistre cet index dans notes/index.md.", True, True),
    ("Enregistre cet index dans notes/index.md.", False, False),
    ("Enregistre cet index dans notes/index.md et crée un dossier Archives.", True, False),
    ("Note dans notes/ce-qui-a-marche.md le point de départ.", False, False),
    ("Crée un dossier Archives puis note dans notes/ce-qui-a-marche.md la méthode.", True, False),
    ("Note dans notes/ce-qui-a-marche.md le résultat et crée un dossier Archives.", True, False),
], ids=["g37", "ecris", "index", "index-absent", "index-dossier", "absent", "dossier-avant", "dossier-apres"])
async def test_note_du_projet_sans_creation_superflue(
    client, conversation, racine, fournisseur_fictif, monkeypatch, demande, existe, note_seule,
):
    from app.routers import chat
    from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE
    from app.services.llm import get_llm_service
    from app.services.mcp_service import (
        MCPServer,
        MCPServerStatus,
        MCPService,
        MCPTool,
        ToolCallResult,
    )
    from app.services.providers.base import StreamEvent, ToolCall

    relatif = "notes/index.md" if "notes/index.md" in demande else "notes/ce-qui-a-marche.md"
    note = racine / relatif
    if existe:
        note.parent.mkdir()
    connecteurs = MCPService()
    for identifiant in ("fichiers", "tiers"):
        connecteurs.servers[identifiant] = MCPServer(
            id=identifiant, name=identifiant, command=FICHIERS_COMMANDE if identifiant == "fichiers" else "autre",
            args=[*FICHIERS_ARGUMENTS, str(racine)], status=MCPServerStatus.RUNNING,
            tools=[MCPTool(nom, "", {}, identifiant) for nom in ("create_directory", "write_file", "read_text_file")],
        )
    monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteurs)
    contenu = "Le format et la vérification du total."
    ecriture = "fichiers__write_file"
    creation = "fichiers__create_directory"

    async def executer(nom, arguments):
        assert nom == ecriture and Path(arguments["path"]) == note
        note.write_text(arguments["content"], encoding="utf-8")
        return ToolCallResult(tool_name="write_file", server_id="fichiers", success=True, result="OK")

    appel = AsyncMock(side_effect=executer)
    monkeypatch.setattr(connecteurs, "execute_tool_call", appel)
    recus = set()

    async def flux(contexte, outils):
        recus.update(o["function"]["name"] for o in outils)
        if creation in recus:
            cible = "Archives" if "Archives" in demande else "notes"
            action = ToolCall(id="dossier", name=creation, arguments={"path": cible})
        else:
            action = ToolCall(id="note", name=ecriture, arguments={"path": relatif, "content": contenu})
        yield StreamEvent(type="tool_call", tool_call=action)
        yield StreamEvent(type="done", stop_reason="tool_calls")

    monkeypatch.setattr(get_llm_service(), "stream_response_with_tools", flux)
    reponse = await client.post("/api/chat/send", json={
        "message": demande, "conversation_id": conversation, "include_memory": False, "stream": True,
    })
    assert reponse.status_code == 200
    assert {ecriture, "tiers__create_directory", "fichiers__read_text_file"} <= recus
    cartes = (await client.get(f"/api/chat/conversations/{conversation}/confirmations")).json()["confirmations"]
    assert [c["tool_name"] for c in cartes] == [ecriture if note_seule else creation]
    appel.assert_not_awaited()
    assert not note.exists()
    if note_seule:
        assert cartes[0]["arguments"]["path"] == str(note)
    retour = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cartes[0]["confirmation_id"], "conversation_id": conversation, "approved": note_seule,
    })
    assert retour.status_code == 200
    if note_seule:
        appel.assert_awaited_once()
        assert "relue" in retour.json()["result"]
        assert note.read_text(encoding="utf-8") == contenu
    else:
        appel.assert_not_awaited()
        assert retour.json()["status"] == "cancelled"
        assert not note.exists() and not (racine / "Archives").exists()


_BRIEFING_SANS_ECRITURE = (
    "Refais le briefing. Mets les décisions en tête et cite le fichier qui justifie chaque point. Ne modifie rien."
)


@pytest.mark.asyncio
@pytest.mark.parametrize(("phrase", "annonce", "suite"), [
    pytest.param(
        _BRIEFING_SANS_ECRITURE,
        "La carte de validation est prête. Elle remplace le fichier sortie/briefing.md. Validez pour l’enregistrer.",
        "dans le fil", id="jeanne-65",
    ),
    pytest.param(
        _BRIEFING_SANS_ECRITURE,
        "La carte de préparation est prête à votre validation.",
        "dans le fil", id="jeanne-65-preparation",
    ),
    pytest.param(
        _BRIEFING_SANS_ECRITURE,
        "La carte de validation est prête avec le briefing refait. Validez la carte pour que la page soit écrite.",
        "dans le fil", id="eric-65",
    ),
    pytest.param(
        "Le mode lecture et brouillon est-il en place chez toi ? Dis-moi ce qu’il t’empêche de faire, et n’y touche pas.",
        "Le briefing refait : la carte est toujours en attente, aucun fichier n’a été écrit.",
        "dans le fil", id="eric-65b",
    ),
    pytest.param(
        "À partir de la démarche que nous venons de valider, propose un skill réutilisable. "
        "Sépare la méthode des données de cet exemple. Montre-moi le skill avant de l’enregistrer.",
        "Voici la méthode. L’écriture est soumise à votre validation : la carte est affichée, "
        "rien n’est encore écrit. Voulez-vous que je valide cette écriture ?",
        "Enregistrer comme commande", id="jeanne-38",
    ),
])
async def test_proposition_sans_carte_signalee_a_part_sans_relance(
    client, conversation, racine, fournisseur_fictif, monkeypatch, phrase, annonce, suite,
):
    from app.models.entities import Message
    from app.routers import chat
    from app.services.llm import get_llm_service
    from app.services.providers.base import StreamEvent

    appels = []

    async def flux(contexte, outils):
        appels.append([outil["function"]["name"] for outil in outils or []])
        yield StreamEvent(type="text", content=annonce)
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(get_llm_service(), "stream_response_with_tools", flux)
    options = {}
    if phrase == _BRIEFING_SANS_ECRITURE:
        apercu = await demander_apercu(client, conversation)
        options = {"dossier_apercu_id": apercu["id"], "dossier_confirme": True}
    envoi = await client.post("/api/chat/send", json=demande(
        conversation, True, message=phrase, disable_tools=False, **options,
    ))
    assert envoi.status_code == 200
    evenements = [json.loads(ligne[6:]) for ligne in envoi.text.splitlines() if ligne.startswith("data: ")]
    assert not [e for e in evenements if e["type"] in {"confirmation_required", "error", "skill_file"}]
    assert len(appels) == 1
    assert "".join(e["content"] for e in evenements if e["type"] == "text") == annonce
    avis = [e["content"] for e in evenements if e["type"] == "notice" and "Aucune carte" in e["content"]]
    assert len(avis) == 1 and suite in avis[0]
    if options:
        assert appels == [[]]
    historique = await client.get(f"/api/chat/conversations/{conversation}/messages")
    dernier = historique.json()[-1]
    assert dernier["content"] == annonce
    assert avis[0] in json.loads(dernier["extra_data"])["avis"]
    relu = chat._contenu_rejoue(Message(**dernier))
    assert "aucune carte" in relu.lower() and annonce in relu
    assert (racine / "bureau/rapport.txt").read_text(encoding="utf-8") == RAPPORT_BUREAU


@pytest.mark.parametrize("texte", [
    "Si la carte est affichée, elle peut être refusée.",
    "Quand la carte est en attente, relire son contenu.",
    "La carte de visite est prête.",
    "La carte de préparation n’est pas prête.",
    "La carte de préparation est prête à imprimer.",
    "La carte de validation n’est pas prête.",
    "La carte est affichée sur le mur du bureau.",
])
def test_la_documentation_et_les_cartes_ordinaires_ne_sont_pas_des_accords(texte):
    from app.routers import chat

    assert not chat._annonce_sans_outil(texte)
    assert not chat._CARTE_DITE_PRESENTE.search(texte)


@pytest.mark.asyncio
async def test_une_carte_reelle_reste_en_attente_pendant_la_lecture(
    client, conversation, fournisseur_fictif, monkeypatch,
):
    from app.services.llm import get_llm_service
    from app.services.providers.base import StreamEvent
    from app.services.tool_confirmations import pop_pending, register_pending

    async def flux(contexte, outils):
        yield StreamEvent(type="text", content="La carte est toujours en attente.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(get_llm_service(), "stream_response_with_tools", flux)
    attente = register_pending("create_task", {"title": "Rappeler Paul"}, conversation)
    try:
        envoi = await client.post("/api/chat/send", json=demande(
            conversation, True, message="Où en sommes-nous ? Ne modifie rien.", disable_tools=False,
        ))
        assert envoi.status_code == 200
        assert "Aucune carte" not in envoi.text
        dernier = (await client.get(f"/api/chat/conversations/{conversation}/messages")).json()[-1]
        assert dernier["content"] == "La carte est toujours en attente."
        assert "carte_absente" not in dernier["extra_data"]
    finally:
        assert pop_pending(attente, fil=conversation) is not None


_PAGE = (
    "À partir de ces trois notes, prépare une petite page qui sépare ce qui est décidé et ce qui reste à faire. "
    "Enregistre-la dans ce dossier, puis ouvre-la pour vérifier qu’elle s’affiche."
)
_REPRISE = "Écris dans notes/reprise.md ce qui fonctionne, ce qui reste à faire et comment ouvrir l’outil."


@pytest.mark.asyncio
@pytest.mark.parametrize(("phrase", "analyse", "etat"), [
    pytest.param(_PAGE, True, "absent", id="page"),
    pytest.param(_PAGE, True, "parent", id="analyse-avec-perimetre-plus-large"),
    pytest.param(_PAGE, True, "sans-connecteur", id="parent-avant-installation"),
    pytest.param(_PAGE, True, "arrêté-ailleurs", id="parent-avant-demarrage"),
    pytest.param(_PAGE, True, "personnalisé", id="parent-connecteur-avec-environnement"),
    pytest.param(_REPRISE, False, "absent", id="reprise"),
    pytest.param("Enregistre cet index dans notes/index.md.", False, "arrêté", id="index"),
    pytest.param("Crée un PDF et donne-moi le lien.", True, "absent", id="pdf"),
    pytest.param("Résume les trois notes dans le fil.", True, "absent", id="lecture"),
    pytest.param("Crée un PDF à partir de notes/reprise.md.", True, "absent", id="source"),
    pytest.param(_PAGE, True, "prêt", id="actif"),
])
async def test_expliquer_l_acces_pour_ecrire_une_page_du_projet(
    client, conversation, racine, fournisseur_fictif, monkeypatch, phrase, analyse, etat,
):
    from app.routers import chat
    from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE
    from app.services.llm import get_llm_service
    from app.services.mcp_service import MCPServer, MCPServerStatus, MCPService, MCPTool
    from app.services.providers.base import StreamEvent

    connecteurs = MCPService()
    if etat in {"sans-connecteur", "arrêté-ailleurs"}:
        choix = await client.post("/api/config/working-directory", json={"path": str(racine.parent)})
        assert choix.status_code == 200
    if etat not in {"absent", "sans-connecteur"}:
        connecteurs.servers["local"] = MCPServer(
            id="local", name="Fichiers", command=FICHIERS_COMMANDE,
            args=[*FICHIERS_ARGUMENTS, str(racine.parent if etat in {"parent", "arrêté-ailleurs"} else racine)],
            status=MCPServerStatus.STOPPED if etat.startswith("arrêté") else MCPServerStatus.RUNNING,
            env={"LANG": "fr_FR.UTF-8"} if etat == "personnalisé" else {},
            tools=[MCPTool("write_file", "", {}, "local")],
        )
    monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteurs)
    resultat = "Voici les décisions prises en réunion."
    appels = []

    async def flux(contexte, outils):
        appels.append(contexte.system_prompt)
        yield StreamEvent(type="text", content=resultat)
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(get_llm_service(), "stream_response_with_tools", flux)
    options = {}
    if analyse:
        apercu = await demander_apercu(client, conversation)
        options = {"dossier_apercu_id": apercu["id"], "dossier_confirme": True}
    envoi = await client.post("/api/chat/send", json=demande(
        conversation, True, message=phrase, disable_tools=False, **options,
    ))
    assert envoi.status_code == 200
    evenements = [json.loads(ligne[6:]) for ligne in envoi.text.splitlines() if ligne.startswith("data: ")]
    assert not [e for e in evenements if e["type"] in {"confirmation_required", "error", "skill_file"}]
    assert "".join(e["content"] for e in evenements if e["type"] == "text") == resultat
    assert len(appels) == 1 and str(racine) not in appels[0]
    avis = [e["content"] for e in evenements if e["type"] == "notice" and "Fichiers" in e["content"]]
    if etat == "prêt" or "PDF" in phrase or "Résume" in phrase:
        assert not avis
        return
    assert len(avis) == 1
    assert "confirmer" in avis[0] and str(racine) not in avis[0]
    assert "sans proposer de PDF" in appels[0]
    if etat == "absent":
        assert "Catalogue des connecteurs" in avis[0] and "Filesystem" in avis[0]
    elif etat == "sans-connecteur":
        assert 0 < avis[0].index("Parcourir") < avis[0].index("Catalogue des connecteurs")
    elif etat == "arrêté-ailleurs":
        assert 0 < avis[0].index("Parcourir") < avis[0].index("Démarrer")
    elif etat == "personnalisé":
        assert "vérifier" in avis[0] and "Catalogue" not in avis[0]
    elif etat == "arrêté":
        assert "Démarrer" in avis[0] and "Catalogue" not in avis[0]
    else:
        assert "Dossier de travail" in avis[0] and "Parcourir" in avis[0] and "Démarrer" not in avis[0]
    dernier = (await client.get(f"/api/chat/conversations/{conversation}/messages")).json()[-1]
    assert dernier["content"] == resultat and avis[0] in json.loads(dernier["extra_data"])["avis"]
    assert not (racine / "notes/reprise.md").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize(("chemin", "disponible"), [
    ("sortie/stand-du-marche.md", False),
    ("stand-du-marche.md", False),
    ("wiki/stand-du-marche.md", True),
])
async def test_analyser_ne_deplace_pas_la_page_hors_du_dossier_demande(
    client, conversation, racine, fournisseur_fictif, monkeypatch, chemin, disponible,
):
    from app.routers import chat
    from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE
    from app.services.llm import get_llm_service
    from app.services.mcp_service import MCPServer, MCPServerStatus, MCPService, MCPTool
    from app.services.providers.base import StreamEvent, ToolCall

    (racine / "sortie").mkdir()
    if disponible:
        (racine / "wiki").mkdir()
    phrase = (
        "Crée une page wiki/stand-du-marche.md qui rassemble ce que nous savons du stand, "
        "avec le document source de chaque ligne. Ne modifie pas les sources."
    )
    service = MCPService()
    service.servers["local"] = MCPServer(
        id="local", name="Fichiers", command=FICHIERS_COMMANDE, args=[*FICHIERS_ARGUMENTS, str(racine)],
        status=MCPServerStatus.RUNNING, tools=[MCPTool("write_file", "", {}, "local")],
    )
    monkeypatch.setattr(chat, "get_mcp_service", lambda: service)
    appel = AsyncMock()
    monkeypatch.setattr(service, "execute_tool_call", appel)
    noms = []

    async def flux(contexte, outils):
        noms.append([outil["function"]["name"] for outil in outils or []])
        if "local__write_file" in noms[-1]:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="wiki", name="local__write_file", arguments={"path": chemin, "content": "Le stand est réservé."},
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")
        else:
            yield StreamEvent(type="text", content="Le stand est réservé.")
            yield StreamEvent(type="done", stop_reason="end_turn")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(get_llm_service(), "stream_response_with_tools", flux)
    monkeypatch.setattr(get_llm_service(), "continue_with_tool_results", suite)
    apercu = await demander_apercu(client, conversation)
    envoi = await client.post("/api/chat/send", json=demande(
        conversation, True, message=phrase, disable_tools=False, dossier_apercu_id=apercu["id"], dossier_confirme=True,
    ))
    assert envoi.status_code == 200
    evenements = [json.loads(ligne[6:]) for ligne in envoi.text.splitlines() if ligne.startswith("data: ")]
    cartes = [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"]
    if disponible:
        assert len(cartes) == 1 and cartes[0]["arguments"]["path"] == str(racine / chemin)
        refus = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": cartes[0]["confirmation_id"], "conversation_id": conversation, "approved": False,
        })
        assert refus.status_code == 200 and refus.json()["status"] == "cancelled"
    else:
        assert cartes == []
        assert noms == [[]]
        avis = [e["content"] for e in evenements if e["type"] == "notice"]
        assert any("wiki" in a and "créer" in a and "redemander" in a for a in avis)
        assert any(e["content"] == "Le stand est réservé." for e in evenements if e["type"] == "text")
        assert not (racine / "wiki").exists()
    appel.assert_not_awaited()
    assert not list(racine.rglob("stand-du-marche.md"))
    assert (racine / "bureau/rapport.txt").read_text(encoding="utf-8") == RAPPORT_BUREAU


@pytest.mark.asyncio
@pytest.mark.parametrize("fin", [
    "Rien n'est encore créé : validez la carte affichée pour générer le fichier.",
    "Valide la carte affichée pour créer le fichier.",
    "Si une carte est affichée, vérifie les dates avant de la valider.",
])
async def test_correction_classeur_sans_carte_apres_analyse(
    client, conversation, racine, fournisseur_fictif, monkeypatch, fin,
):
    from app.models.entities import Message
    from app.routers import chat
    from app.services.llm import get_llm_service
    from app.services.providers.base import StreamEvent

    demande_correction = (
        "Pour l’électricité, personne n’est désigné pour demander à la mairie. Dans le classeur, "
        "précise « à désigner » dans Qui, garde le nombre de couronnes parmi les informations "
        "manquantes et refais le classeur avec filtres."
    )
    texte = 'Je reprends le classeur.\n{"name":"generate_document","arguments":{"format":"xlsx"}}\n' + fin
    appels = []

    async def flux(contexte, outils):
        appels.append([outil["function"]["name"] for outil in outils or []])
        yield StreamEvent(type="text", content=texte)
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(get_llm_service(), "stream_response_with_tools", flux)
    apercu = await demander_apercu(client, conversation)
    envoi = await client.post("/api/chat/send", json=demande(
        conversation, True, message=demande_correction, disable_tools=False,
        dossier_apercu_id=apercu["id"], dossier_confirme=True,
    ))
    assert envoi.status_code == 200
    evenements = [json.loads(ligne[6:]) for ligne in envoi.text.splitlines() if ligne.startswith("data: ")]
    assert not [e for e in evenements if e["type"] in {"confirmation_required", "error", "skill_file"}]
    assert len(appels) == 1 and "generate_document" in appels[0]
    assert not list(racine.rglob("*.xlsx"))
    assert not (await client.get(f"/api/chat/conversations/{conversation}/confirmations")).json()["confirmations"]
    avis = [e["content"] for e in evenements if e["type"] == "notice" and "Aucune carte" in e["content"]]
    if fin.startswith("Si "):
        assert not avis
        return
    assert len(avis) == 1 and "relance" in avis[0].lower()
    dernier = (await client.get(f"/api/chat/conversations/{conversation}/messages")).json()[-1]
    assert dernier["content"] == texte
    assert avis[0] in json.loads(dernier["extra_data"])["avis"]
    assert "aucune carte" in chat._contenu_rejoue(Message(**dernier)).lower()


def test_relecture_page_accepte_les_fins_de_ligne_windows_sans_masquer_une_modification(tmp_path):
    from app.models.entities_sync import ProjectSyncRoot
    from app.services import dossier_projet, project_sync_service

    dossier = tmp_path.resolve()
    projet = ProjectSyncRoot(
        project_id="projet", racine=str(dossier), volume_id=project_sync_service._volume_id(dossier),
    )
    page = dossier / "bilan.md"
    contenu = "# Marché\n\nDécidé.  \nÀ faire.\n"
    page.write_text(contenu, encoding="utf-8", newline="\r\n")
    assert dossier_projet.page_relue(page, projet, contenu)
    for autre in (contenu.rstrip(), contenu.replace("  ", ""), contenu.replace("Décidé", "Proposé")):
        page.write_text(autre, encoding="utf-8", newline="\r\n")
        assert not dossier_projet.page_relue(page, projet, contenu)


@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("relance", [
    "C’est bon. Crée maintenant le classeur Excel avec ces lignes.",
    "Fais-moi le récapitulatif pour la réunion.",
    "Reprends tes conclusions dans un tableau.",
    "Le passage sur la pression, tu le gardes bien ?",
])
async def test_suite_de_l_analyse_sans_relecture_des_notes(
    client, conversation, fournisseur_fictif, stream, monkeypatch, relance,
):
    import sys

    extrait = "Le rapport indique 4 bar [terrain/rapport.txt]."
    monkeypatch.setattr(sys.modules[__name__], "REPONSE_MODELE", extrait)
    apercu = await demander_apercu(client, conversation)
    initiale = await client.post("/api/chat/send", json=demande(
        conversation, stream, dossier_apercu_id=apercu["id"], dossier_confirme=True,
    ))
    assert initiale.status_code == 200
    suite = await client.post("/api/chat/send", json=demande(conversation, stream, message=relance))
    assert suite.status_code == 200
    premier, second = fournisseur_fictif
    assert RAPPORT_TERRAIN in premier
    assert extrait in second and relance in second
    assert "BUREAU-POMPE-731" not in second and "TERRAIN-POMPE-842" not in second
    assert "bureau/rapport.txt" not in second
    assert "sans relire" in second and "absent des notes" in second
    assert "Analyser le dossier du projet" in second
    historique = (await client.get(f"/api/chat/conversations/{conversation}/messages")).json()
    assert historique[1]["content"] == extrait
    assert not json.loads(historique[-1]["extra_data"] or "{}").get("references_dossier")
