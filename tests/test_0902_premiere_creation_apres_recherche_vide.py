"""0.90.2 (lot premiere, Camille, paquet installable du 08/12, point A).

Profil neuf, première demande « Crée un classeur Excel de mes notes de frais
de novembre… » : le modèle cherchait d'abord dans les fichiers, la recherche
revenait vide et THÉRÈSE clôturait le tour sur « Je n'ai trouvé aucun fichier
pour cette recherche. » (garde B-1799), sans classeur ni carte. Une demande de
création se suffit à elle-même : le modèle est relancé une fois, prévenu qu'il
crée sans source. Les demandes de lecture gardent la clôture mot pour mot.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services.context import ContextWindow
from app.services.providers.base import Message, StreamEvent, ToolCall
from app.services.skills.intent_detector import demande_explicite_de_creation

CAMILLE = (
    "Crée un classeur Excel de mes notes de frais de novembre : cinq lignes (date, libellé, "
    "montant HT, TVA (%), montant TTC), avec des taux à 20 %, 10 % et 5,5 % selon les lignes, "
    "et une ligne de total."
)
WORD = "Prépare-moi un document Word de compte rendu de la réunion d'équipe de lundi."
PRESENTATION = "Fais une présentation de mes services pour le salon des artisans."

LECTURES = [
    "Résume mon contrat Dupont.",
    "Que dit mon contrat Dupont sur la résiliation ?",
    "Retrouve le devis Martin.",
    "Ouvre mon fichier de notes de frais.",
    "Lis le compte rendu de la réunion.",
    "Relis mon courrier à la mairie.",
    "Reprends le fichier des notes de frais.",
]
DOUTEUSES = [
    "Fais-moi un résumé de mon contrat.",
    "Prépare un compte rendu à partir de mon fichier de réunion.",
    "Crée un tableau d'après mes notes de frais de novembre.",
]

VIDE = '{"found": false, "total": 0, "documents": []}'
CONTENU = (
    "| Date | Libellé | Montant HT | TVA (%) | Montant TTC |\n"
    "|---|---|---|---|---|\n"
    "| 03/11/2026 | Train (exemple) | 100 | 0,1 | =C2*(1+D2) |\n"
)
FORMATS = {CAMILLE: "xlsx", WORD: "docx", PRESENTATION: "pptx"}


class ModeleQuiCree:
    """Cherche d'abord (tour joué par l'appelant), puis pose la carte du document."""

    config = SimpleNamespace(provider=SimpleNamespace(value="mistral"), model="faux")

    def __init__(self, fmt: str):
        self.fmt = fmt
        self.continuations = 0
        self.resultats_lus: list[str] = []

    async def continue_with_tool_results(self, *args, **kwargs):
        self.continuations += 1
        resultats = kwargs.get("tool_results") or next(
            (a for a in args if isinstance(a, list) and a and hasattr(a[0], "tool_call_id")), [])
        self.resultats_lus.extend(str(r.result) for r in resultats)
        if self.continuations == 1:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="creation", name="generate_document",
                arguments={"format": self.fmt, "title": "Notes de frais de novembre", "content": CONTENU}))
            yield StreamEvent(type="done", stop_reason="tool_use")
            return
        yield StreamEvent(type="done", stop_reason="end_turn")


async def _tour(monkeypatch, demande: str, modele) -> tuple[list[dict], list[dict]]:
    cartes: list[dict] = []
    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    monkeypatch.setattr(chat, "execute_memory_tool", AsyncMock(return_value=VIDE))
    monkeypatch.setattr(chat, "register_pending",
                        lambda nom, args, *a, **k: cartes.append({"outil": nom, **dict(args)}) or "carte-1")
    appel = ToolCall(id="recherche", name="search_files", arguments={"query": "notes de frais novembre"})
    outils = [{"type": "function", "function": {"name": n}} for n in ("search_files", "generate_document")]
    contexte = ContextWindow(messages=[Message(role="user", content=demande)])
    evenements = [json.loads(bloc.removeprefix("data: ")) async for bloc in
                  chat._execute_tools_and_continue(
                      modele, None, contexte, "Je regarde d'abord si tes notes de frais sont déjà là.",
                      [appel], outils, "c-premiere", 4, session=object(),
                  )]
    return evenements, cartes


def _texte(evenements: list[dict]) -> str:
    return " ".join(e.get("content") or "" for e in evenements if e.get("type") == "text")


@pytest.mark.asyncio
@pytest.mark.parametrize("demande", [CAMILLE, WORD, PRESENTATION])
async def test_creation_relancee_apres_recherche_vide_et_carte_posee(monkeypatch, demande):
    modele = ModeleQuiCree(FORMATS[demande])
    evenements, cartes = await _tour(monkeypatch, demande, modele)

    assert chat._RECHERCHE_DE_FICHIERS_VIDE not in _texte(evenements)
    assert modele.continuations >= 1
    assert len(cartes) == 1 and cartes[0]["outil"] == "generate_document"
    assert cartes[0]["format"] == FORMATS[demande]
    assert any("confirmation_required" in json.dumps(e) for e in evenements)
    # Le modèle relancé lit qu'il n'y a aucune source et qu'il crée à partir de la demande.
    lu = " ".join(modele.resultats_lus)
    assert "n'en cite aucun" in lu and "exemples" in lu


class ModeleInventeur:
    config = None

    def __init__(self):
        self.continuations = 0

    async def continue_with_tool_results(self, *args, **kwargs):
        self.continuations += 1
        yield StreamEvent(type="text", content="Le contrat Dupont prévoit un préavis imaginaire.")
        yield StreamEvent(type="done", stop_reason="end_turn")


@pytest.mark.asyncio
@pytest.mark.parametrize("demande", LECTURES + DOUTEUSES)
async def test_lecture_et_demande_douteuse_gardent_la_cloture(monkeypatch, demande):
    modele = ModeleInventeur()
    evenements, cartes = await _tour(monkeypatch, demande, modele)

    assert _texte(evenements).strip().endswith(chat._RECHERCHE_DE_FICHIERS_VIDE)
    assert "imaginaire" not in _texte(evenements)
    assert modele.continuations == 0 and cartes == []


def _noms_d_outils(args, kwargs) -> list[str]:
    outils = kwargs.get("tools") or (args[4] if len(args) > 4 else [])
    return [o["function"]["name"] for o in outils]


@pytest.mark.asyncio
async def test_mistral_qui_cherche_trois_fois_n_a_plus_la_recherche(monkeypatch):
    """Rejeu du 08/12 (Mistral Large 4.0) : relancé, il cherchait encore deux fois
    et le tour finissait sur « aucun fichier ». Après la première recherche vide,
    la recherche de fichiers lui est retirée ; s'il s'entête, le repli est utile."""

    class ModeleQuiRecherche:
        config = SimpleNamespace(provider=SimpleNamespace(value="mistral"), model="faux")

        def __init__(self):
            self.outils_recus: list[list[str]] = []

        async def continue_with_tool_results(self, *args, **kwargs):
            self.outils_recus.append(_noms_d_outils(args, kwargs))
            n = len(self.outils_recus)
            if n <= 2:
                yield StreamEvent(type="tool_call", tool_call=ToolCall(
                    id=f"r{n}", name="search_files", arguments={"query": "frais"}))
                yield StreamEvent(type="done", stop_reason="tool_use")
                return
            yield StreamEvent(type="done", stop_reason="end_turn")

    modele = ModeleQuiRecherche()
    evenements, cartes = await _tour(monkeypatch, CAMILLE, modele)
    texte = _texte(evenements)

    assert modele.outils_recus and all("search_files" not in noms for noms in modele.outils_recus)
    assert all("generate_document" in noms for noms in modele.outils_recus)
    assert chat._RECHERCHE_DE_FICHIERS_VIDE not in texte
    assert "avec des exemples" in texte and "le classeur" in texte
    assert cartes == []


@pytest.mark.asyncio
async def test_relance_muette_donne_le_repli_utile(monkeypatch):
    class ModeleMuet:
        config = SimpleNamespace(provider=SimpleNamespace(value="mistral"), model="faux")

        async def continue_with_tool_results(self, *args, **kwargs):
            yield StreamEvent(type="done", stop_reason="end_turn")

    evenements, cartes = await _tour(monkeypatch, WORD, ModeleMuet())
    texte = _texte(evenements)

    assert chat._RECHERCHE_DE_FICHIERS_VIDE not in texte
    assert texte.strip().startswith("Je n'ai rien trouvé dans tes fichiers qui corresponde.")
    assert "le document avec des exemples" in texte


@pytest.mark.asyncio
async def test_la_relance_qui_cree_ne_recoit_plus_la_recherche(monkeypatch):
    outils_recus: list[list[str]] = []

    class ModeleQuiCreeEtNote(ModeleQuiCree):
        async def continue_with_tool_results(self, *args, **kwargs):
            outils_recus.append(_noms_d_outils(args, kwargs))
            async for e in super().continue_with_tool_results(*args, **kwargs):
                yield e

    modele = ModeleQuiCreeEtNote("xlsx")
    _, cartes = await _tour(monkeypatch, CAMILLE, modele)
    assert len(cartes) == 1
    assert outils_recus and "search_files" not in outils_recus[0]
    assert "inutile de chercher de nouveau" in " ".join(modele.resultats_lus)


@pytest.mark.asyncio
async def test_hors_creation_la_recherche_reste_proposee(monkeypatch):
    """Un résultat trouvé ne retire rien : la liste d'outils du tour suivant est intacte."""
    outils_recus: list[list[str]] = []

    class Modele:
        config = None

        async def continue_with_tool_results(self, *args, **kwargs):
            outils_recus.append(_noms_d_outils(args, kwargs))
            yield StreamEvent(type="text", content="Voici le fichier.")
            yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    monkeypatch.setattr(chat, "execute_memory_tool", AsyncMock(
        return_value='{"found": true, "total": 1, "documents": [{"nom": "frais.xlsx"}]}'))
    appel = ToolCall(id="recherche", name="search_files", arguments={"query": "frais"})
    outils = [{"type": "function", "function": {"name": n}} for n in ("search_files", "generate_document")]
    async for _ in chat._execute_tools_and_continue(
            Modele(), None, ContextWindow(messages=[Message(role="user", content=CAMILLE)]), "",
            [appel], outils, "c-premiere", 4, session=object()):
        pass
    assert outils_recus == [["search_files", "generate_document"]]


def test_reconnaissance_des_demandes():
    for demande in (CAMILLE, WORD, PRESENTATION, "Génère un tableau de suivi des chantiers.",
                    "Rédige un courrier de relance pour un client."):
        assert demande_explicite_de_creation(demande), demande
    for demande in LECTURES + DOUTEUSES + ["Crée un classeur pour plus tard.", "Bonjour", ""]:
        assert not demande_explicite_de_creation(demande), demande


# Tournures courantes d'une gérante : la politesse ne doit pas refermer le tour.
@pytest.mark.parametrize("message", [
    "Peux-tu me créer un classeur Excel de mes notes de frais ?",
    "Bonjour, crée un classeur Excel avec mes ventes du mois",
    "Je voudrais un tableau Excel de suivi de mes chantiers",
    "Tu peux me faire un document Word pour relancer un client ?",
    "J'ai besoin d'un courrier de relance pour M. Martin",
    "J’aimerais que tu me prépares une présentation sur la TVA",
    "Bonjour ! Pourrais-tu rédiger une note aux associés, s'il te plaît ?",
    "Il me faudrait un rapport d'activité du mois",
])
def test_les_tournures_polies_sont_des_demandes_de_creation(message):
    from app.services.skills.intent_detector import demande_explicite_de_creation
    assert demande_explicite_de_creation(message)


@pytest.mark.parametrize("message", [
    "Peux-tu me résumer mon contrat Dupont ?",
    "Bonjour, peux-tu retrouver le classeur de novembre ?",
    "Je voudrais un tableau à partir de mon fichier ventes.xlsx",
    "Tu peux me faire un résumé de mon contrat ?",
    "Peux-tu ouvrir le fichier devis ?",
    "Je voudrais savoir ce que dit mon bail",
    "J'ai besoin d'un conseil sur ma trésorerie",
    "Peux-tu me dire où est le document envoyé hier ?",
])
def test_les_tournures_polies_de_lecture_gardent_la_cloture(message):
    from app.services.skills.intent_detector import demande_explicite_de_creation
    assert not demande_explicite_de_creation(message)
