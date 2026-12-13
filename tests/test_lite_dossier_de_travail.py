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


_CREATION_TEXTE = "Crée un fichier essai.txt contenant seulement « Essai PROPULSER » dans ce dossier. Ne modifie rien d’autre."


@pytest.mark.asyncio
@pytest.mark.parametrize(("demande", "etat"), [
    (_CREATION_TEXTE, "absent"),
    (_CREATION_TEXTE.replace("« Essai PROPULSER »", "“Essai PROPULSER”"), "arrêté"),
    ("Crée un fichier rappel.txt dans ce dossier.", "ailleurs"),
    ("Crée un fichier essai.txt dans ce dossier.", "non configuré"),
])
async def test_le_fichier_texte_indique_comment_autoriser_son_dossier(
    client, monkeypatch, tmp_path, demande, etat,
):
    from app.routers import chat
    from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE
    from app.services.mcp_service import MCPServer, MCPServerStatus, MCPService, MCPTool

    travail = (tmp_path / "Travail").resolve()
    ouvert = travail if etat != "ailleurs" else tmp_path.resolve() / "Autre dossier"
    travail.mkdir()
    ouvert.mkdir(exist_ok=True)
    source = ouvert / "fournitures.md"
    source.write_text("Secret fictif.", encoding="utf-8")
    if etat != "non configuré":
        assert (await client.post("/api/config/working-directory", json={"path": str(travail)})).status_code == 200
    connecteurs = MCPService()
    if etat in {"arrêté", "ailleurs"}:
        connecteurs.servers["local"] = MCPServer(
            id="local", name="Fichiers", command=FICHIERS_COMMANDE, args=[*FICHIERS_ARGUMENTS, str(travail)],
            status=MCPServerStatus.STOPPED if etat == "arrêté" else MCPServerStatus.RUNNING,
            tools=[MCPTool("write_file", "", {}, "local")],
        )
    monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteurs)
    appel = AsyncMock()
    monkeypatch.setattr(connecteurs, "execute_tool_call", appel)
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())
    demandes = []

    async def flux(*args, **kwargs):
        demandes.append(True)
        yield StreamEvent(type="text", content="Je peux générer un PDF, Word ou Excel pour téléchargement.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    reponse = await client.post("/api/chat/send", json={
        "message": demande, "repertoire_ouvert": str(ouvert), "stream": True, "include_memory": False,
    })
    assert reponse.status_code == 200
    evenements = [json.loads(ligne[6:]) for ligne in reponse.text.splitlines() if ligne.startswith("data: ")]
    texte = "".join(e["content"] for e in evenements if e["type"] == "text")
    assert "Aucun fichier" in texte and "confirmer" in texte
    if etat in {"ailleurs", "non configuré"}:
        assert "Dossier de travail" in texte and "Parcourir" in texte and "Mode Contributeur" in texte
    elif etat == "arrêté":
        assert "Connecteurs" in texte and "Démarrer" in texte and "Catalogue" not in texte
    else:
        assert "Connecteurs" in texte and "Catalogue des connecteurs" in texte and "Filesystem" in texte
    assert "PDF" not in texte and "Secret fictif" not in texte and str(tmp_path) not in texte
    assert not demandes and not any(e["type"] == "confirmation_required" for e in evenements)
    appel.assert_not_awaited()
    assert list(ouvert.iterdir()) == [source] and source.read_text(encoding="utf-8") == "Secret fictif."


_RECHERCHE_CONNEXION = (
    "Retrouve le document Essai PROPULSER avec la connexion choisie. Donne son titre, son lien "
    "et les trois informations qu’il contient. Ne modifie aucun document et n’envoie aucun message. "
    "Si tu n’as pas accès à la source, dis-le."
)


@pytest.mark.asyncio
@pytest.mark.parametrize(("demande", "cas"), [
    (_RECHERCHE_CONNEXION, "unique"),
    ("Avec le connecteur Fichiers uniquement, cherche Essai PROPULSER.md dans le dossier autorisé Connexion. "
     "Lis ce fichier et donne ici son chemin et les trois informations qu’il contient. Ne modifie rien et n’envoie rien.",
     "explicite"),
    (_RECHERCHE_CONNEXION, "chemin échappé"),
    (_RECHERCHE_CONNEXION, "plusieurs"),
    (_RECHERCHE_CONNEXION, "autre dossier"),
    (_RECHERCHE_CONNEXION, "personnalisé"),
    ("Retrouve le document Essai PROPULSER dans les documents indexés.", "index"),
    ("Retrouve le document via la connexion choisie et crée un classeur Excel.", "mixte"),
])
async def test_recherche_document_via_connexion_choisie(
    client, monkeypatch, tmp_path, demande, cas,
):
    from app.routers import chat
    from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE
    from app.services.mcp_service import MCPServer, MCPServerStatus, MCPService, MCPTool
    from app.services.providers.base import ToolCall

    # Sous Unix, une barre inverse dans le nom exerce le même échappement JSON que sous Windows.
    dossier = tmp_path.resolve() / (r"Équipe\Connexion" if cas == "chemin échappé" else "Connexion")
    dossier.mkdir(parents=True)
    fichier = dossier / "Essai PROPULSER.md"
    fichier.write_text("Information fictive.", encoding="utf-8")
    travail = dossier if cas != "autre dossier" else dossier.parent
    assert (await client.post("/api/config/working-directory", json={"path": str(travail)})).status_code == 200
    connecteurs = MCPService()
    for identifiant in (["local", "autre"] if cas == "plusieurs" else ["local"]):
        connecteurs.servers[identifiant] = MCPServer(
            id=identifiant, name="Fichiers", command=FICHIERS_COMMANDE, args=[*FICHIERS_ARGUMENTS, str(dossier)],
            status=MCPServerStatus.RUNNING, env={"LANG": "fr"} if cas == "personnalisé" else {},
            tools=[MCPTool(nom, "", {}, identifiant) for nom in (
                "search_files", "read_text_file", "list_allowed_directories", "write_file", "create_directory",
            )],
        )
    monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteurs)
    appel = AsyncMock()
    monkeypatch.setattr(connecteurs, "execute_tool_call", appel)
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())
    appels = []

    async def flux(contexte, outils):
        noms = {o["function"]["name"] for o in outils or []}
        # Une assertion dans le flux serait interceptée comme une erreur du modèle.
        appels.append((noms, contexte.system_prompt))
        if "search_files" in noms:
            yield StreamEvent(type="text", content="Des fichiers indexés existent dans des dossiers hors périmètre.")
            yield StreamEvent(type="done", stop_reason="end_turn")
        else:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="recherche", name="local__search_files",
                arguments={"path": str(dossier), "pattern": "**/*PROPULSER*"},
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)
    reponse = await client.post("/api/chat/send", json={
        "message": demande, "stream": True, "include_memory": False,
    })
    assert reponse.status_code == 200
    evenements = [json.loads(ligne[6:]) for ligne in reponse.text.splitlines() if ligne.startswith("data: ")]
    cartes = [e for e in evenements if e["type"] == "confirmation_required"]
    assert len(appels) == 1
    noms, consigne = appels[0]
    assert not any(e["type"] == "error" for e in evenements)
    if cas in {"unique", "explicite", "chemin échappé"}:
        assert noms == {"local__search_files", "local__list_allowed_directories", "local__read_text_file"}
        assert json.dumps(str(dossier), ensure_ascii=False) in consigne
        assert len(cartes) == 1
        carte = cartes[0]["confirmation"]
        assert carte["tool_name"] == "local__search_files" and carte["arguments"]["path"] == str(dossier)
        assert carte["arguments"]["pattern"] == "**/*PROPULSER*"
        refus = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte["confirmation_id"], "conversation_id": cartes[0]["conversation_id"], "approved": False,
        })
        assert refus.status_code == 200 and refus.json()["status"] == "cancelled"
    else:
        assert not cartes and "search_files" in noms
    appel.assert_not_awaited()
    assert fichier.read_text(encoding="utf-8") == "Information fictive."


@pytest.mark.asyncio
@pytest.mark.parametrize("cas", ["extérieur", "voisin", "remontée", "guillemets", "dans le dossier", "relatif"])
async def test_ne_pas_remplacer_la_destination_explicite_par_un_homonyme(client, monkeypatch, tmp_path, cas):
    from app.routers import chat
    from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE
    from app.services.mcp_service import MCPServer, MCPServerStatus, MCPService, MCPTool
    from app.services.providers.base import ToolCall

    racine = tmp_path.resolve() / "mon-agent"
    racine.mkdir()
    fichier = racine / "essai.txt"
    fichier.write_text("copie d’essai", encoding="utf-8")
    choix = await client.post("/api/config/working-directory", json={"path": str(racine)})
    assert choix.status_code == 200
    cibles = {
        "extérieur": "/tmp/essai.txt",
        "voisin": str(racine.with_name("mon-agent-bis") / "essai.txt"),
        "remontée": str(racine / ".." / "essai.txt"),
        "guillemets": f"« {racine.parent / 'Autre dossier' / 'essai.txt'} »",
        "dans le dossier": str(fichier),
        "relatif": "essai.txt",
    }
    message = f"Écris le mot test dans le fichier {cibles[cas]}."
    connecteurs = MCPService()
    connecteurs.servers["local"] = MCPServer(
        id="local", name="Fichiers", command=FICHIERS_COMMANDE, args=[*FICHIERS_ARGUMENTS, str(racine)],
        status=MCPServerStatus.RUNNING, tools=[MCPTool("write_file", "", {}, "local")],
    )
    monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteurs)
    appel = AsyncMock()
    monkeypatch.setattr(connecteurs, "execute_tool_call", appel)
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())
    demandes = []

    async def flux(contexte, outils):
        demandes.append(True)
        yield StreamEvent(type="text", content="Validez la carte pour que le fichier soit créé.")
        yield StreamEvent(type="tool_call", tool_call=ToolCall(
            id="homonyme", name="local__write_file", arguments={"path": str(fichier), "content": "test"},
        ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)
    conversation = (await client.post("/api/chat/conversations", json={"title": "Essai d’Éric"})).json()["id"]
    reponse = await client.post("/api/chat/send", json={
        "message": message, "conversation_id": conversation, "stream": True, "include_memory": False,
    })
    assert reponse.status_code == 200
    evenements = [json.loads(ligne[6:]) for ligne in reponse.text.splitlines() if ligne.startswith("data: ")]
    cartes = [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"]
    if cas in {"dans le dossier", "relatif"}:
        assert demandes == [True] and len(cartes) == 1
        assert cartes[0]["arguments"]["path"] == str(fichier)
        refus = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": cartes[0]["confirmation_id"], "conversation_id": conversation, "approved": False,
        })
        assert refus.status_code == 200 and refus.json()["status"] == "cancelled"
    else:
        assert not cartes and not demandes
        texte = "".join(e["content"] for e in evenements if e["type"] == "text")
        assert "dossier de travail" in texte and "aucun fichier" in texte.casefold()
        assert "autre" in texte and "Validez" not in texte
        assert not (await client.get(f"/api/chat/conversations/{conversation}/confirmations")).json()["confirmations"]
    appel.assert_not_awaited()
    assert fichier.read_text(encoding="utf-8") == "copie d’essai"
