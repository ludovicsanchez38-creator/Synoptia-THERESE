"""BUG-130 : produire un classeur quand le modèle répond hors outil."""

import json
from io import BytesIO
from types import SimpleNamespace

import pytest
from app.services.context import ContextWindow
from app.services.providers.base import StreamEvent
from app.services.skills import close_skills, get_skills_registry, init_skills
from openpyxl import load_workbook

DEMANDE = "Crée-moi un tableau Excel pour calculer un scoring des LLM"
SCRIPT = "Voici le script.\n\n```python\n# Modèle de classeur\n```"
TABLEAU = """## Scores
| Modèle | Qualité | Coût | Score |
| --- | --- | --- | --- |
| Modèle A | 8 | 3 | =B4/C4 |
| Modèle B | 7 | 2 | =B5/C5 |
"""


@pytest.fixture
async def sorties():
    await init_skills()
    try:
        yield get_skills_registry().output_dir
    finally:
        await close_skills()


async def envoyer(client, monkeypatch, demande, reponses, *, disable_tools=False):
    appels = []

    class Modele:
        config = SimpleNamespace(provider=SimpleNamespace(value="openrouter"), model="fictif")

        def prepare_context(self, messages, memory_context=None):
            return ContextWindow(messages=list(messages), system_prompt="")

        async def stream_response_with_tools(self, context, tools=None):
            index = len(appels)
            # La réserve Mémoire reconstruit le système à partir de sa base.
            if index == 0:
                context.memory_base_system = context.system_prompt
            else:
                context.system_prompt = context.memory_base_system
            appels.append((context.system_prompt, tools))
            contenu, motif = reponses[index]
            if motif == "error":
                yield StreamEvent(type="error", content=contenu, retry_after_seconds=1)
                return
            yield StreamEvent(type="text", content=contenu)
            yield StreamEvent(type="done", stop_reason=motif)

    monkeypatch.setattr("app.routers.chat.get_llm_service", Modele)
    reponse = await client.post(
        "/api/chat/send",
        json={"message": demande, "stream": True, "include_memory": False,
              "disable_tools": disable_tools},
    )
    assert reponse.status_code == 200
    evenements = [
        json.loads(ligne.removeprefix("data: "))
        for ligne in reponse.text.splitlines() if ligne.startswith("data: ")
    ]
    assert evenements[-1]["type"] == "done", evenements
    return evenements, appels


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "premiere_reponse", [SCRIPT, TABLEAU, f"{SCRIPT}\n\n{TABLEAU}"],
    ids=["script", "tableau", "script-et-tableau"],
)
async def test_propose_le_tableur_puis_le_produit_localement(
    client, monkeypatch, sorties, premiere_reponse,
):
    avant = set(sorties.glob("*.xlsx"))
    evenements, appels = await envoyer(
        client, monkeypatch, DEMANDE,
        [(premiere_reponse, "end_turn"), (f"```markdown\n{TABLEAU}```", "end_turn")],
    )
    confirmations = [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"]
    assert len(confirmations) == 1
    confirmation = confirmations[0]
    assert confirmation["tool_name"] == "generate_document"
    assert confirmation["arguments"]["format"] == "xlsx"
    assert "Modèle A" in confirmation["arguments"]["content"]
    assert "```python" not in confirmation["arguments"]["content"]
    assert set(sorties.glob("*.xlsx")) == avant

    nombre_appels = 2 if premiere_reponse == SCRIPT else 1
    assert len(appels) == nombre_appels
    if premiere_reponse == SCRIPT:
        assert not appels[-1][1]
        assert "rédige directement les données en tableaux Markdown" in appels[-1][0]
    decision = {
        "confirmation_id": confirmation["confirmation_id"],
        "approved": True,
        "conversation_id": evenements[-1]["conversation_id"],
    }
    reponse = await client.post(
        "/api/chat/confirm-tool",
        json=decision,
    )
    assert reponse.status_code == 200
    carte, = reponse.json()["skill_files"]
    fichier = await client.get(carte["download_url"])
    assert fichier.status_code == 200
    classeur = load_workbook(BytesIO(fichier.content), read_only=True)
    try:
        assert list(classeur["Scores"].values)[2:5] == [
            ("Modèle", "Qualité", "Coût", "Score"),
            ("Modèle A", 8, 3, "=B4/C4"),
            ("Modèle B", 7, 2, "=B5/C5"),
        ]
    finally:
        classeur.close()
    assert len(appels) == nombre_appels
    assert len(set(sorties.glob("*.xlsx")) - avant) == 1
    deja_confirmee = await client.post(
        "/api/chat/confirm-tool",
        json=decision,
    )
    assert deja_confirmee.status_code == 404
    assert len(set(sorties.glob("*.xlsx")) - avant) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("suite", "texte_attendu"),
    [
        (("Quel barème souhaites-tu ?", "end_turn"), "barème"),
        (("Trop de requêtes", "error"), "relance la demande"),
        ((TABLEAU, "length"), "relance la demande"),
    ],
)
async def test_un_script_reste_sans_classeur_si_le_repli_ne_donne_pas_de_tableau(
    client, monkeypatch, sorties, suite, texte_attendu,
):
    avant = set(sorties.glob("*.xlsx"))
    evenements, appels = await envoyer(
        client, monkeypatch, DEMANDE,
        [(SCRIPT, "end_turn"), suite],
    )
    assert len(appels) == 2
    assert not any(e["type"] == "confirmation_required" for e in evenements)
    texte = "".join(e["content"] for e in evenements if e["type"] == "text")
    assert "Aucun classeur" in texte
    assert texte_attendu in texte
    assert set(sorties.glob("*.xlsx")) == avant


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("demande", "motif", "disable_tools"),
    [
        ("Appelle le futur classeur Excel « Scoring des LLM ».", "end_turn", False),
        ("Explique comment créer un tableau Excel.", "end_turn", False),
        ("Crée un fichier nommé « Scoring.xlsx » pour plus tard.", "end_turn", False),
        (DEMANDE, "max_tokens", False),
        (DEMANDE, "end_turn", True),
    ],
)
async def test_pas_de_repli_hors_demande_explicite_autorisee(
    client, monkeypatch, demande, motif, disable_tools,
):
    evenements, appels = await envoyer(
        client, monkeypatch, demande, [(SCRIPT, motif)], disable_tools=disable_tools,
    )
    assert len(appels) == 1
    assert not any(e["type"] == "confirmation_required" for e in evenements)
