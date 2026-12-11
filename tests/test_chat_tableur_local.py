"""BUG-130 : un tableau fourni peut devenir un classeur sans fournisseur."""

import json
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from app.routers import chat
from app.services.context import ContextWindow
from app.services.providers.base import StreamEvent
from openpyxl import load_workbook

from tests.test_chat_repli_tableur import DEMANDE as DEMANDE_SCORING
from tests.test_chat_repli_tableur import SCRIPT, TABLEAU, envoyer
from tests.test_chat_repli_tableur import sorties as repertoire_sorties

sorties = repertoire_sorties

DEMANDE = "Convertis ce tableau en Excel :"
CELLULES = [
    ("Modèle", "Qualité", "Coût", "Score"),
    ("Modèle A", 8, 3, "=B4/C4"),
    ('Modèle B {"headers": ["Autre"]}', 7, 2, "=B5/C5"),
]
TABLEAU_LOCAL = TABLEAU.replace("Modèle B", CELLULES[-1][0])


def evenements(reponse):
    return [
        json.loads(ligne.removeprefix("data: "))
        for ligne in reponse.text.splitlines() if ligne.startswith("data: ")
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [True, False])
async def test_convertit_le_tableau_fourni_sans_fournisseur(
    client, monkeypatch, sorties, stream,
):
    service = Mock(side_effect=RuntimeError("Fournisseur indisponible"))
    monkeypatch.setattr(chat, "get_llm_service", service)
    avant = set(sorties.glob("*.xlsx"))

    reponse = await client.post("/api/chat/send", json={
        "message": f"{DEMANDE}\n\n{TABLEAU_LOCAL}", "stream": stream,
    })
    assert reponse.status_code == 200
    if stream:
        flux = evenements(reponse)
        confirmations = [e["confirmation"] for e in flux if e["type"] == "confirmation_required"]
        assert flux[-1]["type"] == "done", flux
        assert not any(e["type"] in {"error", "skill_file"} for e in flux)
        fil = flux[-1]["conversation_id"]
    else:
        donnees = reponse.json()
        confirmations = donnees["confirmations"]
        fil = donnees["conversation_id"]
    confirmation, = confirmations
    assert confirmation["tool_name"] == "generate_document"
    assert confirmation["arguments"]["content"] == TABLEAU_LOCAL.strip()
    assert set(sorties.glob("*.xlsx")) == avant

    decision = {"confirmation_id": confirmation["confirmation_id"], "approved": True, "conversation_id": fil}
    resultat = await client.post("/api/chat/confirm-tool", json=decision)
    assert resultat.status_code == 200
    fichier, = resultat.json()["skill_files"]
    assert fichier["gabarit_standard"] is True
    contenu = await client.get(fichier["download_url"])
    assert contenu.status_code == 200
    classeur = load_workbook(BytesIO(contenu.content), read_only=True)
    try:
        assert classeur.sheetnames == ["Scores"]
        assert list(classeur["Scores"].values)[2:5] == CELLULES
    finally:
        classeur.close()
    doublon = await client.post("/api/chat/confirm-tool", json=decision)
    assert doublon.status_code == 404
    assert len(set(sorties.glob("*.xlsx")) - avant) == 1
    service.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("donnees", [
    "",
    "| Année | Score |\n| --- | --- |\n| 2026 |",
    "| Année | Score |\n| --- | --- |\n| - | - |",
    f"{TABLEAU}\nTrie les données.",
])
async def test_demande_un_tableau_complet_si_la_saisie_ne_convient_pas(
    client, monkeypatch, donnees,
):
    service = Mock(side_effect=RuntimeError("Fournisseur indisponible"))
    monkeypatch.setattr(chat, "get_llm_service", service)
    reponse = await client.post("/api/chat/send", json={"message": f"{DEMANDE}\n\n{donnees}"})
    assert reponse.status_code == 200
    flux = evenements(reponse)
    assert flux[-1]["type"] == "done"
    assert not any(e["type"] in {"confirmation_required", "error", "skill_file"} for e in flux)
    assert "Colle un seul tableau Markdown" in next(e["content"] for e in flux if e["type"] == "text")
    service.assert_not_called()


@pytest.mark.asyncio
async def test_refuser_la_conversion_ne_cree_pas_de_fichier(client, monkeypatch, sorties):
    service = Mock(side_effect=RuntimeError("Fournisseur indisponible"))
    monkeypatch.setattr(chat, "get_llm_service", service)
    avant = set(sorties.glob("*.xlsx"))
    reponse = await client.post("/api/chat/send", json={"message": f"{DEMANDE}\n\n{TABLEAU}"})
    proposition, = [e for e in evenements(reponse) if e["type"] == "confirmation_required"]
    resultat = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": proposition["confirmation"]["confirmation_id"], "approved": False,
        "conversation_id": proposition["conversation_id"],
    })
    assert resultat.status_code == 200
    assert resultat.json()["status"] == "cancelled"
    assert set(sorties.glob("*.xlsx")) == avant
    service.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("demande", "disable_tools"), [
    ("Convertis ce tableau en Excel et ajoute la colonne Total :", False),
    (DEMANDE, True),
])
async def test_conversion_locale_ne_remplace_pas_une_autre_demande(
    client, monkeypatch, demande, disable_tools,
):
    flux, appels = await envoyer(
        client, monkeypatch, f"{demande}\n\n{TABLEAU}",
        [("Je peux préparer les données.", "end_turn")], disable_tools=disable_tools,
    )
    assert len(appels) == 1
    assert not any(e["type"] == "confirmation_required" for e in flux)


@pytest.mark.asyncio
async def test_limite_fournisseur_indique_la_conversion_et_reste_relancable(client, monkeypatch):
    class Modele:
        config = SimpleNamespace(provider=SimpleNamespace(value="openrouter"), model="fictif")

        def prepare_context(self, messages, memory_context=None):
            return ContextWindow(messages=list(messages), system_prompt="")

        async def stream_response_with_tools(self, context, tools=None):
            yield StreamEvent(type="error", content="Trop de requêtes", retry_after_seconds=1)

    monkeypatch.setattr(chat, "get_llm_service", Modele)
    reponse = await client.post("/api/chat/send", json={
        "message": "Crée-moi un tableau Excel pour calculer un scoring des LLM",
        "include_memory": False,
    })
    assert reponse.status_code == 200
    flux = evenements(reponse)
    assert not any(e["type"] in {"confirmation_required", "skill_file"} for e in flux)
    erreur = flux[-1]
    assert erreur["type"] == "error"
    assert erreur["retry_after_seconds"] == 1
    assert erreur["message_id"]
    assert "Trop de requêtes" in erreur["content"]
    assert DEMANDE in erreur["content"]


@pytest.mark.asyncio
@pytest.mark.parametrize("issue", ["limite", "panne", "tableau"])
async def test_genere_le_fichier_reprend_le_classeur_apres_un_script(
    client, monkeypatch, sorties, issue,
):
    avant = set(sorties.glob("*.xlsx"))
    appels = []

    class Modele:
        config = SimpleNamespace(provider=SimpleNamespace(value="openrouter"), model="fictif")

        def prepare_context(self, messages, memory_context=None):
            return ContextWindow(messages=list(messages), system_prompt="")

        async def stream_response_with_tools(self, context, tools=None):
            appels.append((context.messages[-1].content, context.system_prompt, bool(tools)))
            if len(appels) == 1:
                yield StreamEvent(type="text", content=SCRIPT)
                yield StreamEvent(type="done", stop_reason="end_turn")
            elif len(appels) == 2 or issue == "limite":
                yield StreamEvent(type="error", content="Trop de requêtes", retry_after_seconds=1)
            elif issue == "panne":
                yield StreamEvent(type="error", content="Service temporairement indisponible")
            else:
                yield StreamEvent(type="text", content=TABLEAU)
                yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(chat, "get_llm_service", Modele)
    premiere = await client.post("/api/chat/send", json={
        "message": DEMANDE_SCORING, "include_memory": False,
    })
    assert premiere.status_code == 200
    tour = evenements(premiere)
    assert tour[-1]["type"] == "done"
    assert any("Aucun classeur" in e["content"] for e in tour if e["type"] == "text")
    assert not any(e["type"] in {"confirmation_required", "skill_file"} for e in tour)

    relance = await client.post("/api/chat/send", json={
        "conversation_id": tour[-1]["conversation_id"],
        "message": "génère le fichier", "include_memory": False,
    })

    assert relance.status_code == 200
    flux = evenements(relance)
    assert [(message, outils) for message, _, outils in appels] == [
        (DEMANDE_SCORING, True), (DEMANDE_SCORING, False), ("génère le fichier", True),
    ]
    assert set(sorties.glob("*.xlsx")) == avant
    assert not any(e["type"] == "skill_file" for e in flux)
    if issue != "tableau":
        erreur = flux[-1]
        assert erreur["type"] == "error"
        assert DEMANDE in erreur["content"]
        if issue == "limite":
            assert erreur["retry_after_seconds"] == 1
            assert erreur["message_id"]
        else:
            assert "Service temporairement indisponible" in erreur["content"]
        assert not any(e["type"] == "confirmation_required" for e in flux)
        return

    confirmation, = [e["confirmation"] for e in flux if e["type"] == "confirmation_required"]
    assert "fournis les données en tableaux Markdown" in appels[-1][1]
    assert flux[-1]["type"] == "done"
    decision = {
        "confirmation_id": confirmation["confirmation_id"], "approved": True,
        "conversation_id": flux[-1]["conversation_id"],
    }
    resultat = await client.post("/api/chat/confirm-tool", json=decision)
    assert resultat.status_code == 200
    fichier, = resultat.json()["skill_files"]
    contenu = await client.get(fichier["download_url"])
    assert contenu.status_code == 200
    classeur = load_workbook(BytesIO(contenu.content), read_only=True)
    try:
        assert list(classeur["Scores"].values)[2:5] == [
            ("Modèle", "Qualité", "Coût", "Score"),
            ("Modèle A", 8, 3, "=B4/C4"), ("Modèle B", 7, 2, "=B5/C5"),
        ]
    finally:
        classeur.close()
    doublon = await client.post("/api/chat/confirm-tool", json=decision)
    assert doublon.status_code == 404
    assert len(set(sorties.glob("*.xlsx")) - avant) == 1
    assert len(appels) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("avec_echange_intercale", [False, True])
async def test_genere_le_fichier_ne_suppose_pas_un_classeur_hors_contexte(
    client, monkeypatch, avec_echange_intercale,
):
    if avec_echange_intercale:
        tour, _ = await envoyer(client, monkeypatch, DEMANDE_SCORING, [
            (SCRIPT, "end_turn"), ("Trop de requêtes", "error"),
        ])
        intercale = await client.post("/api/chat/send", json={
            "conversation_id": tour[-1]["conversation_id"],
            "message": "Convertis le tableau précédent en Excel.",
        })
        assert intercale.status_code == 200
        assert DEMANDE in next(e["content"] for e in evenements(intercale) if e["type"] == "text")
    else:
        tour, _ = await envoyer(client, monkeypatch, "Montre un script Python.", [(SCRIPT, "end_turn")])

    class Modele:
        config = SimpleNamespace(provider=SimpleNamespace(value="openrouter"), model="fictif")

        def prepare_context(self, messages, memory_context=None):
            return ContextWindow(messages=list(messages), system_prompt="")

        async def stream_response_with_tools(self, context, tools=None):
            assert "fournis les données en tableaux Markdown" not in context.system_prompt
            yield StreamEvent(type="error", content="Trop de requêtes", retry_after_seconds=1)

    monkeypatch.setattr(chat, "get_llm_service", Modele)
    relance = await client.post("/api/chat/send", json={
        "conversation_id": tour[-1]["conversation_id"],
        "message": "génère le fichier", "include_memory": False,
    })

    assert relance.status_code == 200
    erreur = evenements(relance)[-1]
    assert erreur["type"] == "error"
    assert erreur["retry_after_seconds"] == 1
    assert DEMANDE not in erreur["content"]


DEMANDE_PRECEDENT = "Convertis le tableau précédent en Excel."


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [True, False])
async def test_convertit_le_tableau_de_la_derniere_reponse_sans_fournisseur(
    client, monkeypatch, sorties, stream,
):
    historique, _ = await envoyer(
        client, monkeypatch, "Présente les scores par modèle.",
        [(f"Voici les scores.\n\n{TABLEAU_LOCAL}\nLe résultat dépend du coût.", "end_turn")],
    )
    conversation_id = historique[0]["conversation_id"]
    service = Mock(side_effect=RuntimeError("Fournisseur indisponible"))
    monkeypatch.setattr(chat, "get_llm_service", service)
    avant = set(sorties.glob("*.xlsx"))

    reponse = await client.post("/api/chat/send", json={
        "message": DEMANDE_PRECEDENT, "conversation_id": conversation_id, "stream": stream,
    })

    assert reponse.status_code == 200
    if stream:
        flux = evenements(reponse)
        assert flux[-1]["type"] == "done", flux
        confirms = [e["confirmation"] for e in flux if e["type"] == "confirmation_required"]
    else:
        confirms = reponse.json()["confirmations"]
    confirmation, = confirms
    # La carte porte les cellules et les formules du classeur construit en mémoire.
    arguments = dict(confirmation["arguments"])
    assert "=B" in arguments.pop("_apercu_ecran")
    assert arguments.pop("_apercu_classeur") == {
        "feuilles": [{
            "onglet": None,
            "lignes": [
                ["Scores"],
                ["Modèle", "Qualité", "Coût", "Score"],
                ["Modèle A", "8", "3,00 €", "=B4/C4"],
                [CELLULES[2][0], "7", "2,00 €", "=B5/C5"],
                ["Rédigé avec l’IA de THÉRÈSE"],
            ],
        }],
        "tronque": False,
    }
    assert arguments == {"format": "xlsx", "content": TABLEAU_LOCAL.strip()}
    assert set(sorties.glob("*.xlsx")) == avant

    decision = {
        "confirmation_id": confirmation["confirmation_id"], "approved": True, "conversation_id": conversation_id,
    }
    resultat = await client.post("/api/chat/confirm-tool", json=decision)
    assert resultat.status_code == 200
    fichier, = resultat.json()["skill_files"]
    contenu = await client.get(fichier["download_url"])
    assert contenu.status_code == 200
    classeur = load_workbook(BytesIO(contenu.content), read_only=True)
    try:
        assert classeur.sheetnames == ["Scores"]
        assert list(classeur["Scores"].values)[2:5] == CELLULES
    finally:
        classeur.close()
    doublon = await client.post("/api/chat/confirm-tool", json=decision)
    assert doublon.status_code == 404
    assert len(set(sorties.glob("*.xlsx")) - avant) == 1
    service.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("reponse_precedente", "autre_conversation"), [
    ("Aucun score disponible.", False),
    (f"{TABLEAU}\n\n{TABLEAU.replace('Scores', 'Coûts')}", False),
    (f"~~~txt\n{TABLEAU}~~~", False),
    (f"Voici un brouillon :\n```txt\n{TABLEAU}", False),
    (TABLEAU.replace("| 8 | 3 |", "| 8 |"), False),
    (TABLEAU, True),
])
async def test_demande_de_coller_le_tableau_precedent_si_la_source_est_incertaine(
    client, monkeypatch, sorties, reponse_precedente, autre_conversation,
):
    historique, _ = await envoyer(
        client, monkeypatch, "Présente les scores par modèle.", [(reponse_precedente, "end_turn")],
    )
    service = Mock(side_effect=RuntimeError("Fournisseur indisponible"))
    monkeypatch.setattr(chat, "get_llm_service", service)
    avant = set(sorties.glob("*.xlsx"))
    demande = {"message": DEMANDE_PRECEDENT}
    if not autre_conversation:
        demande["conversation_id"] = historique[0]["conversation_id"]

    reponse = await client.post("/api/chat/send", json=demande)

    assert reponse.status_code == 200
    flux = evenements(reponse)
    assert flux[-1]["type"] == "done", flux
    assert not any(e["type"] in {"confirmation_required", "error", "skill_file"} for e in flux)
    assert DEMANDE in next(e["content"] for e in flux if e["type"] == "text")
    assert set(sorties.glob("*.xlsx")) == avant
    service.assert_not_called()
