"""0.91, points 17 nonies et 17 duodecies : la recherche web doit mener la tâche au bout.

Constat de Ludo (06/12, Mistral) : « PPT sur l'élevage des vaches au Brésil ».
Deux recherches confirmées, deux bulles « La recherche est terminée, mais le
modèle n'a pas rédigé de réponse », et jamais de fichier. Causes lues dans
`chat.py` : une carte et une reprise par recherche, et une reprise lancée sans
aucun outil (`tools=None`, « Aucun autre outil n'est disponible »).
"""
import json
from unittest.mock import AsyncMock, MagicMock

import app.routers.chat as chat
import pytest
import pytest_asyncio
from app.services.context import ContextWindow
from app.services.llm import Message, StreamEvent, ToolCall
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.tool_confirmations import pop_pending, register_pending

FIL = "fil-recherche-091"
QUESTION = "Fais-moi un PPT sur l'élevage des vaches au Brésil"
MESSAGES_DIFFERES = [{"role": "user", "content": QUESTION, "contient_documents": False}]


@pytest.fixture(autouse=True)
def _file_de_cartes_isolee(monkeypatch):
    """La file des cartes est globale : chaque test part d'une file vide."""
    from app.services import tool_confirmations

    monkeypatch.setattr(tool_confirmations, "_pending", {})


def _outil(nom: str) -> dict:
    return {"type": "function", "function": {"name": nom, "parameters": {"type": "object", "properties": {}}}}


class ModeleScenarise:
    """Faux fournisseur : chaque appel de continuation joue l'étape suivante."""

    def __init__(self, etapes: list[list[StreamEvent]]):
        self.etapes = etapes
        self.appels: list[dict] = []
        self.config = None

    def prepare_context(self, messages):
        contexte = ContextWindow(messages=messages)
        contexte.config_effective = LLMConfig(provider=LLMProvider.MISTRAL, model="mistral-large-4-0")
        return contexte

    async def continue_with_tool_results(self, context, *args, **kwargs):
        noms = ("assistant_content", "tool_calls", "tool_results", "tools")
        suite = {**dict(zip(noms[:len(args)], args, strict=True)), **kwargs}
        self.appels.append({"system": context.system_prompt, **suite})
        etape = self.etapes[min(len(self.appels) - 1, len(self.etapes) - 1)]
        for evenement in etape:
            yield evenement


def _brancher(monkeypatch, modele, *, resultats_web=None):
    recherche = AsyncMock(side_effect=resultats_web or (lambda args: f"[Source: web]\nURL: https://exemple.fr/{args['query']}\nRésultat.\n[End web]"))
    monkeypatch.setattr(chat, "execute_web_search", recherche)
    monkeypatch.setattr(chat, "get_llm_service", lambda: modele)
    monkeypatch.setattr(chat, "filtrer_historique", lambda messages, config: (messages, None))
    monkeypatch.setattr(chat, "_attribution", lambda *_: ("mistral", "mistral-large-4-0"))
    monkeypatch.setattr(chat, "get_token_tracker", lambda: MagicMock())
    return recherche


async def _fil(client):
    reponse = await client.post("/api/chat/conversations", json={"id": FIL, "title": "Vaches au Brésil"})
    assert reponse.status_code in (200, 201), reponse.text


def _evenements(chunks: list[str]) -> list[dict]:
    return [json.loads(c.removeprefix("data: ")) for c in chunks if c.startswith("data: ")]


@pytest.mark.asyncio
async def test_deux_recherches_du_meme_tour_donnent_une_seule_carte():
    class Modele:
        config = None

        async def continue_with_tool_results(self, *args, **kwargs):
            yield StreamEvent(type="text", content="Je prépare le PowerPoint après la recherche.")
            yield StreamEvent(type="done", stop_reason="end_turn")

    appels = [
        ToolCall(id="r1", name="web_search", arguments={"query": "élevage bovin Brésil"}),
        ToolCall(id="r2", name="web_search", arguments={"query": "cheptel Brésil 2025"}),
        ToolCall(id="r3", name="web_search", arguments={"query": "élevage bovin Brésil"}),
        ToolCall(id="r4", name="web_search", arguments={"query": "  "}),
    ]
    outils = [_outil("web_search"), _outil("generate_document")]
    contexte = ContextWindow(messages=[Message(role="user", content=QUESTION)])
    chunks = [c async for c in chat._execute_tools_and_continue(
        Modele(), None, contexte, "", appels, outils, FIL, 3, session=MagicMock(),
    )]
    cartes = [e for e in _evenements(chunks) if e["type"] == "confirmation_required"]
    assert len(cartes) == 1
    carte = cartes[0]["confirmation"]
    assert carte["tool_name"] == "web_search"
    assert [r["query"] for r in carte["arguments"]["recherches"]] == ["élevage bovin Brésil", "cheptel Brésil 2025"]
    action = pop_pending(carte["confirmation_id"], fil=FIL)
    assert action is not None
    _, arguments, _ = action
    assert arguments["_web_messages"][-1]["content"] == QUESTION
    assert set(arguments["_outils_du_tour"]) == {"web_search", "generate_document"}


@pytest.mark.asyncio
async def test_une_seule_recherche_garde_la_carte_d_avant():
    class Modele:
        config = None

        async def continue_with_tool_results(self, *args, **kwargs):
            yield StreamEvent(type="done", stop_reason="end_turn")

    appel = ToolCall(id="r1", name="web_search", arguments={"query": "aide apprenti"})
    chunks = [c async for c in chat._execute_tools_and_continue(
        Modele(), None, ContextWindow(messages=[Message(role="user", content="Quelle aide ?")]), "",
        [appel], [_outil("web_search")], FIL, 3, session=MagicMock(),
    )]
    cartes = [e for e in _evenements(chunks) if e["type"] == "confirmation_required"]
    assert len(cartes) == 1
    assert cartes[0]["confirmation"]["arguments"]["query"] == "aide apprenti"
    assert "recherches" not in cartes[0]["confirmation"]["arguments"]


@pytest.mark.asyncio
async def test_deux_recherches_confirmees_une_seule_reprise_avec_les_outils(client, monkeypatch):
    await _fil(client)
    modele = ModeleScenarise([[
        StreamEvent(type="text", content="Voici ce que disent les sources."),
        StreamEvent(type="done", stop_reason="end_turn", input_tokens=50, output_tokens=10),
    ]])
    recherche = _brancher(monkeypatch, modele)
    cid = register_pending("web_search", {
        "recherches": [{"query": "élevage bovin Brésil"}, {"query": "cheptel Brésil 2025"}],
        "_provenance_documents": "sans_document", "_web_messages": MESSAGES_DIFFERES,
        "_outils_du_tour": ["web_search", "generate_document", "create_task"],
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["result"] == "Voici ce que disent les sources."
    assert recherche.await_count == 2
    assert len(modele.appels) == 1
    suite = modele.appels[0]
    assert len(suite["tool_calls"]) == 2
    assert [r.result for r in suite["tool_results"]][1].startswith("[Source: web]\nURL: https://exemple.fr/cheptel")
    noms = {t["function"]["name"] for t in suite["tools"]}
    assert {"generate_document", "create_task"} <= noms
    # Une recherche confirmée ne relance pas de recherche : pas de carte en chaîne.
    assert "web_search" not in noms
    assert "Aucun autre outil" not in suite["system"]


@pytest.mark.asyncio
async def test_un_document_demande_pendant_la_reprise_devient_une_carte(client, monkeypatch):
    await _fil(client)
    appel_document = ToolCall(id="doc000001", name="generate_document", arguments={
        "format": "pptx", "title": "Élevage bovin au Brésil", "content": "# Le cheptel\n- 230 millions de têtes",
    })
    modele = ModeleScenarise([
        [StreamEvent(type="tool_call", tool_call=appel_document),
         StreamEvent(type="done", stop_reason="tool_calls")],
        [StreamEvent(type="text", content="Le plan est prêt : confirme la carte pour créer la présentation."),
         StreamEvent(type="done", stop_reason="end_turn")],
    ])
    _brancher(monkeypatch, modele)
    ecriture = AsyncMock(return_value="fichier écrit")
    monkeypatch.setattr(chat, "execute_workspace_tool", ecriture)
    cid = register_pending("web_search", {
        "query": "élevage bovin Brésil", "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES_DIFFERES, "_outils_du_tour": ["web_search", "generate_document"],
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["result"] == "Le plan est prêt : confirme la carte pour créer la présentation."
    cartes = corps["confirmations"]
    assert [c["tool_name"] for c in cartes] == ["generate_document"]
    assert cartes[0]["arguments"]["format"] == "pptx"
    ecriture.assert_not_called()  # rien n'est écrit avant le oui de l'utilisateur
    assert pop_pending(cartes[0]["confirmation_id"], fil=FIL)[0] == "generate_document"


@pytest.mark.parametrize("outil_a_la_relance", [True, False])
@pytest.mark.asyncio
async def test_apres_la_recherche_une_confirmation_sans_carte_est_reprise(
    client, monkeypatch, outil_a_la_relance,
):
    await _fil(client)
    annonce = "Confirme l’action affichée pour générer le fichier PowerPoint."
    sans_outil = [StreamEvent(type="text", content=annonce), StreamEvent(type="done", stop_reason="end_turn")]
    document = ToolCall(id="doc000001", name="generate_document", arguments={
        "format": "pptx", "title": "Élevage bovin au Brésil", "content": "# Le cheptel\n- 230 millions de têtes",
    })
    suite = [StreamEvent(type="text", content="Confirme la carte pour créer la présentation."),
             StreamEvent(type="done", stop_reason="end_turn")]
    avec_outil = [StreamEvent(type="tool_call", tool_call=document),
                  StreamEvent(type="done", stop_reason="tool_calls")]
    modele = ModeleScenarise([sans_outil, avec_outil, suite] if outil_a_la_relance else [sans_outil])
    recherche = _brancher(monkeypatch, modele)
    ecriture = AsyncMock()
    monkeypatch.setattr(chat, "execute_workspace_tool", ecriture)
    cid = register_pending("web_search", {
        "query": "élevage bovin Brésil", "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES_DIFFERES, "_outils_du_tour": ["web_search", "generate_document"],
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert annonce not in corps["result"]
    assert "sans appeler d'outil" in modele.appels[1]["system"]
    assert len(modele.appels) == (3 if outil_a_la_relance else 2)
    assert recherche.await_count == 1
    ecriture.assert_not_called()
    if outil_a_la_relance:
        assert [c["tool_name"] for c in corps["confirmations"]] == ["generate_document"]
        assert corps["result"] == "Confirme la carte pour créer la présentation."
    else:
        assert not corps.get("confirmations")
        assert chat._PHRASE_ANNONCE_SANS_OUTIL in corps["result"]


@pytest.mark.asyncio
async def test_une_reprise_vide_est_relancee_une_fois(client, monkeypatch):
    await _fil(client)
    modele = ModeleScenarise([
        [StreamEvent(type="done", stop_reason="end_turn")],
        [StreamEvent(type="text", content="Le Brésil compte environ 230 millions de bovins."),
         StreamEvent(type="done", stop_reason="end_turn")],
    ])
    _brancher(monkeypatch, modele)
    cid = register_pending("web_search", {
        "query": "cheptel Brésil", "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES_DIFFERES, "_outils_du_tour": ["web_search", "generate_document"],
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["result"] == "Le Brésil compte environ 230 millions de bovins."
    assert len(modele.appels) == 2
    assert "vide" in modele.appels[1]["system"]


@pytest.mark.asyncio
async def test_deux_reprises_vides_donnent_un_message_clair(client, monkeypatch):
    await _fil(client)
    modele = ModeleScenarise([[StreamEvent(type="done", stop_reason="end_turn")]])
    _brancher(monkeypatch, modele)
    cid = register_pending("web_search", {
        "query": "cheptel Brésil", "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES_DIFFERES, "_outils_du_tour": ["generate_document"],
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    texte = reponse.json()["result"]
    assert len(modele.appels) == 2  # une seule relance, pas de boucle
    assert "n'a pas rédigé de réponse" not in texte
    assert "relance" in texte and "Renvoie ta demande" in texte
    assert not reponse.json().get("confirmations")


@pytest.mark.asyncio
async def test_une_ancienne_carte_d_une_seule_recherche_passe_encore(client, monkeypatch):
    await _fil(client)
    modele = ModeleScenarise([[
        StreamEvent(type="text", content="L'aide est de 500 euros. [Source](https://exemple.fr/aide)"),
        StreamEvent(type="done", stop_reason="end_turn"),
    ]])
    recherche = _brancher(monkeypatch, modele)
    # Format d'avant la 0.91 : ni lot, ni liste des outils du tour.
    cid = register_pending("web_search", {
        "query": "aide 2026", "_provenance_documents": "sans_document", "_web_messages": MESSAGES_DIFFERES,
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["result"] == "L'aide est de 500 euros. [Source](https://exemple.fr/aide)"
    assert recherche.await_count == 1
    assert len(modele.appels) == 1
    assert [t["function"]["name"] for t in modele.appels[0]["tools"]] == ["generate_document"]


@pytest.mark.asyncio
async def test_un_lot_dont_toutes_les_recherches_sont_vides_ne_relance_pas_le_modele(client, monkeypatch):
    await _fil(client)
    modele = ModeleScenarise([[StreamEvent(type="text", content="Inventé."), StreamEvent(type="done")]])
    _brancher(monkeypatch, modele, resultats_web=lambda args: f"Aucun résultat trouvé pour: {args['query']}")
    cid = register_pending("web_search", {
        "recherches": [{"query": "zébu lunaire"}, {"query": "vache martienne"}],
        "_provenance_documents": "sans_document", "_web_messages": MESSAGES_DIFFERES,
        "_outils_du_tour": ["generate_document"],
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    assert "Inventé" not in reponse.json()["result"]
    assert "aucun résultat" in reponse.json()["result"].lower()
    assert modele.appels == []


@pytest.mark.asyncio
async def test_une_nouvelle_recherche_pendant_la_reprise_est_refusee_sans_carte(client, monkeypatch):
    """Pas de recherche en chaîne : chaque carte de recherche relancerait une reprise."""
    await _fil(client)
    relance = ToolCall(id="web000001", name="web_search", arguments={"query": "encore plus"})
    modele = ModeleScenarise([
        [StreamEvent(type="tool_call", tool_call=relance), StreamEvent(type="done", stop_reason="tool_calls")],
        [StreamEvent(type="text", content="Les résultats suffisent pour le plan."),
         StreamEvent(type="done", stop_reason="end_turn")],
    ])
    recherche = _brancher(monkeypatch, modele)
    cid = register_pending("web_search", {
        "query": "cheptel Brésil", "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES_DIFFERES, "_outils_du_tour": ["web_search", "generate_document"],
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["result"] == "Les résultats suffisent pour le plan."
    assert not reponse.json().get("confirmations")
    assert recherche.await_count == 1
    refus = modele.appels[1]["tool_results"][0]
    assert refus.is_error and "n'est pas disponible" in refus.result


@pytest.mark.asyncio
async def test_une_action_deja_en_carte_n_est_pas_reproposee(client, monkeypatch):
    await _fil(client)
    register_pending("create_task", {"title": "Relancer le fournisseur", "_provenance_documents": "sans_document"}, FIL)
    modele = ModeleScenarise([[StreamEvent(type="text", content="Voici."), StreamEvent(type="done")]])
    _brancher(monkeypatch, modele)
    cid = register_pending("web_search", {
        "query": "cheptel Brésil", "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES_DIFFERES, "_outils_du_tour": ["create_task", "generate_document"],
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    assert [t["function"]["name"] for t in modele.appels[0]["tools"]] == ["generate_document"]


@pytest.mark.asyncio
async def test_la_boucle_d_outils_de_la_reprise_reste_courte(client, monkeypatch):
    """Un modèle qui relit sans fin finit sur le message clair, en peu d'appels."""
    await _fil(client)
    lecture = ToolCall(id="lec000001", name="read_contact", arguments={"name": "Ferme Boa Vista"})
    modele = ModeleScenarise([[StreamEvent(type="tool_call", tool_call=lecture),
                               StreamEvent(type="done", stop_reason="tool_calls")]])
    _brancher(monkeypatch, modele)
    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    monkeypatch.setattr(chat, "execute_memory_tool", AsyncMock(return_value='{"found": false}'))
    cid = register_pending("web_search", {
        "query": "cheptel Brésil", "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES_DIFFERES, "_outils_du_tour": ["read_contact", "generate_document"],
    }, FIL)

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })

    assert reponse.status_code == 200, reponse.text
    assert "Renvoie ta demande" in reponse.json()["result"]
    # Deux essais, chacun : la suite sur les résultats puis trois tours d'outils au plus.
    assert len(modele.appels) <= 2 * (1 + chat._ITERATIONS_REPRISE)


@pytest_asyncio.fixture
async def registre_office(tmp_path, monkeypatch):
    from app.services import workspace_tools
    from app.services.skills import registry as registre_module

    monkeypatch.setattr(registre_module.settings, "data_dir", tmp_path)
    monkeypatch.setattr(registre_module, "_registry", None)
    await registre_module.init_skills()
    yield registre_module.get_skills_registry()
    workspace_tools.drain_generated_files()


@pytest.mark.asyncio
async def test_le_geste_de_ludo_va_jusqu_au_fichier(client, monkeypatch, registre_office):
    """« PPT sur l'élevage des vaches au Brésil », joué par l'API du chat.

    Premier tour : deux recherches. Une carte, un accord, une reprise qui
    prépare la présentation, une carte, un accord : le fichier existe.
    """
    contenu = (
        "# Élevage bovin au Brésil\n\n## Le premier troupeau du monde\n- Environ 230 millions de têtes\n"
        "- Le Mato Grosso en tête\n\n## Les enjeux\n- Pâturages et déforestation\n- Exportations de viande\n"
    )

    class Service:
        config = type("C", (), {"provider": type("P", (), {"value": "mistral"})(), "model": "mistral-large-4-0"})()

        def __init__(self):
            self.suites = 0

        def prepare_context(self, messages, system_prompt=None, memory_context=None):
            return ContextWindow(messages=messages, system_prompt=system_prompt or "")

        async def stream_response_with_tools(self, _context, _tools=None):
            yield StreamEvent(type="text", content="Je prépare le PowerPoint après une recherche.")
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="web000001", name="web_search", arguments={"query": "élevage bovin Brésil"}))
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="web000002", name="web_search", arguments={"query": "cheptel bovin Brésil 2025"}))
            yield StreamEvent(type="done", stop_reason="tool_calls")

        async def continue_with_tool_results(self, context, *args, **kwargs):
            self.suites += 1
            outils = kwargs.get("tools", args[3] if len(args) > 3 else None) or []
            noms = {o["function"]["name"] for o in outils}
            if self.suites == 1:
                yield StreamEvent(type="text", content=" Confirme les recherches pour que je continue.")
                yield StreamEvent(type="done", stop_reason="end_turn")
            elif self.suites == 2 and "generate_document" in noms:
                yield StreamEvent(type="tool_call", tool_call=ToolCall(
                    id="doc000001", name="generate_document",
                    arguments={"format": "pptx", "title": "Élevage bovin au Brésil", "content": contenu}))
                yield StreamEvent(type="done", stop_reason="tool_calls")
            else:
                yield StreamEvent(type="text", content="Le plan est prêt : confirme la carte pour créer la présentation.")
                yield StreamEvent(type="done", stop_reason="end_turn")

    service = Service()
    monkeypatch.setattr(chat, "get_llm_service", lambda: service)
    monkeypatch.setattr(chat, "filtrer_historique", lambda messages, config: (messages, None))
    recherche = AsyncMock(side_effect=lambda args: f"[Source: web]\nURL: https://exemple.fr/{len(args['query'])}\n"
                                                    "Le Brésil compte environ 230 millions de bovins.\n[End web]")
    monkeypatch.setattr(chat, "execute_web_search", recherche)

    reponse = await client.post("/api/chat/send", json={"message": QUESTION, "stream": True})
    assert reponse.status_code == 200, reponse.text
    evenements = _evenements(reponse.text.splitlines())
    cartes = [e["confirmation"] for e in evenements if e.get("type") == "confirmation_required"]
    assert len(cartes) == 1, evenements
    fil = next(e["conversation_id"] for e in evenements if e.get("conversation_id"))

    suite = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cartes[0]["confirmation_id"], "approved": True, "conversation_id": fil,
    })
    assert suite.status_code == 200, suite.text
    assert recherche.await_count == 2
    documents = suite.json()["confirmations"]
    assert [c["tool_name"] for c in documents] == ["generate_document"]

    fichier = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": documents[0]["confirmation_id"], "approved": True, "conversation_id": fil,
    })
    assert fichier.status_code == 200, fichier.text
    produits = fichier.json().get("skill_files") or []
    assert produits, fichier.json()
    assert produits[0]["format"] == "pptx", produits
    chemin = registre_office.get_file(produits[0]["file_id"]).file_path
    assert chemin.suffix == ".pptx" and chemin.stat().st_size > 0


@pytest.mark.asyncio
@pytest.mark.parametrize("nombre", [2, 4])
async def test_le_modele_apprend_que_les_recherches_attendent_un_seul_accord(nombre):
    class Modele:
        config = None

        async def continue_with_tool_results(self, contexte, texte, appels, resultats, *args, **kwargs):
            assert [r.tool_call_id for r in resultats] == [a.id for a in appels]
            groupe = all("une seule carte" in r.result and "en attente" in r.result for r in resultats)
            yield StreamEvent(type="text", content=(
                "Confirme la carte pour lancer les recherches." if groupe else "Valide les cartes affichées."
            ))
            yield StreamEvent(type="done", stop_reason="end_turn")

    appels = [ToolCall(id=f"r{i}", name="web_search", arguments={"query": f"Source {i}"})
              for i in range(nombre)]
    contexte = ContextWindow(messages=[Message(role="user", content=QUESTION)])
    chunks = [c async for c in chat._execute_tools_and_continue(
        Modele(), None, contexte, "", appels, [_outil("web_search")], FIL, 3, session=MagicMock(),
    )]
    evenements = _evenements(chunks)
    [carte] = [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"]
    assert len(carte["arguments"]["recherches"]) == nombre
    assert "".join(e["content"] for e in evenements if e["type"] == "text") == (
        "Confirme la carte pour lancer les recherches."
    )


@pytest.mark.parametrize("arguments", [
    {"query": "placeholder", "max_results": 0},
    {"query": "horaires", "max_results": -1},
    {"query": "horaires", "max_results": True},
    {"query": "horaires", "max_results": "0"},
    {"query": "  "},
    {},
])
async def test_recherche_inutilisable_sans_carte_ni_envoi(monkeypatch, arguments):
    from app.services import tool_confirmations

    question = "Pose-moi des questions, une à la fois, pour écrire mes consignes personnelles"
    modele = ModeleScenarise([[
        StreamEvent(type="text", content="Quel ton souhaites-tu ?"),
        StreamEvent(type="done", stop_reason="end_turn"),
    ]])
    recherche = _brancher(monkeypatch, modele)
    contexte = ContextWindow(messages=[Message(role="user", content=question)])
    appel = ToolCall(id="vide", name="web_search", arguments=arguments)
    chunks = [c async for c in chat._execute_tools_and_continue(
        modele, None, contexte, "", [appel], [_outil("web_search")], FIL, 3, session=MagicMock(),
    )]
    recherche.assert_not_awaited()
    assert not [e for e in _evenements(chunks) if e["type"] == "confirmation_required"]
    assert not tool_confirmations._pending
    [retour] = modele.appels[0]["tool_results"]
    assert retour.is_error and retour.tool_call_id == "vide"
    assert "recherche" in retour.result.lower()
    assert any(e.get("content") == "Quel ton souhaites-tu ?" for e in _evenements(chunks))


async def test_recherche_inutilisable_ecartee_sans_perdre_la_recherche_a_confirmer(monkeypatch):
    modele = ModeleScenarise([[StreamEvent(type="done", stop_reason="end_turn")]])
    recherche = _brancher(monkeypatch, modele)
    appels = [
        ToolCall(id="vide", name="web_search", arguments={"query": "placeholder", "max_results": 0}),
        ToolCall(id="utile", name="web_search", arguments={"query": "ateliers ouverts", "max_results": 1}),
    ]
    chunks = [c async for c in chat._execute_tools_and_continue(
        modele, None, ContextWindow(messages=[Message(role="user", content="Cherche les ateliers ouverts.")]),
        "", appels, [_outil("web_search")], FIL, 3, session=MagicMock(),
    )]
    recherche.assert_not_awaited()
    [carte] = [e["confirmation"] for e in _evenements(chunks) if e["type"] == "confirmation_required"]
    assert carte["arguments"]["query"] == "ateliers ouverts"
    assert carte["arguments"]["max_results"] == 1
    _, arguments, _ = pop_pending(carte["confirmation_id"], fil=FIL)
    assert arguments["query"] == "ateliers ouverts"
    assert "recherches" not in arguments
