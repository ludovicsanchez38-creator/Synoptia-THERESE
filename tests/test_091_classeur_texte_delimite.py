"""Deux accords pour les classeurs de Karim, après les sorties brutes de GLM."""

import json
from types import SimpleNamespace

import pytest
from app.routers import chat
from app.services.providers.base import StreamEvent, ToolCall
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import _Evaluateur
from app.services.skills.xlsx_generator import XlsxSkill
from app.services.workspace_tools import GENERATE_DOCUMENT_TOOL
from openpyxl import load_workbook

DEMANDE = (
    "Crée deux classeurs Excel : suivi du temps passé (Cadrage 5 h, Audit 12 h, total par formule) "
    "et budget de frais (Train 95 €, Hôtel 128 €, Repas 42 €, part de chaque poste en % du total avec formules)."
)
TITRES = ("Suivi du temps", "Budget de frais")
CSV = (
    "Poste,Heures\nCadrage,5\nAudit,12\nTotal,SUM(B2:B3)",
    "Poste,Montant,%\nTrain,95,SUM(C2:C4)/SUM(B2:B4)*100\n"
    "Hôtel,128,SUM(C2:C4)/SUM(B2:B4)*100\nRepas,42,SUM(C2:C4)/SUM(B2:B4)*100\nTotal,SUM(B2:B4),100",
)
TABULATIONS = (
    "Activité\tHours\nCadrage\t5\nAudit\t12\nTotal\t=SUM(B2:B3)",
    "Expense\tCost (€)\tPercentage of Total\nTrain\t95\t=B2/SUM(B$2:B$4)\n"
    "Hôtel\t128\t=B3/SUM(B$2:B$4)\nRepas\t42\t=B4/SUM(B$2:B$4)\nTotal\t=SUM(B2:B4)\t100",
)
LISTES = (
    "- Cadrage : 5 h\n- Audit : 12 h",
    "# Frais\n* Train : 95 €\n* Hôtel : 128 €\n* Repas : 42 €",
)
MARKDOWN = (
    "| Poste | Heures |\n| --- | --- |\n| Cadrage | 5 |\n| Audit | 12 |\n| Total | =SUM(B2:B3) |",
    "| Poste | Montant (€) | Part (%) |\n| --- | --- | --- |\n"
    "| Train | 95 | =B2/$B$5 |\n| Hôtel | 128 | =B3/$B$5 |\n"
    "| Repas | 42 | =B4/$B$5 |\n| Total | =SUM(B2:B4) | =SUM(C2:C4) |",
)


def _appels(contenus, prefixe):
    return [
        ToolCall(id=f"{prefixe}-{i}", name="generate_document", arguments={
            "format": "xlsx", "title": titre, "content": contenu,
        })
        for i, (titre, contenu) in enumerate(zip(TITRES, contenus, strict=True))
    ]


@pytest.mark.parametrize("bruts", [CSV, TABULATIONS, LISTES], ids=["csv", "tabulations", "listes"])
async def test_deux_classeurs_repris_avant_les_accords(monkeypatch, tmp_path, bruts):
    cartes_enregistrees = []

    def enregistrer(nom, arguments, *args, **kwargs):
        cartes_enregistrees.append(arguments)
        return f"classeur-{len(cartes_enregistrees)}"

    monkeypatch.setattr(chat, "register_pending", enregistrer)
    resultats_du_premier_tour = []

    class Double:
        config = SimpleNamespace(provider=SimpleNamespace(value="synthetic"), model="faux")

        async def continue_with_tool_results(self, context, texte, appels, resultats, *args, **kwargs):
            if not resultats_du_premier_tour:
                resultats_du_premier_tour.extend(resultats)
                assert cartes_enregistrees == []
                for appel in _appels(MARKDOWN, "corrigé"):
                    yield StreamEvent(type="tool_call", tool_call=appel)
                yield StreamEvent(type="done", stop_reason="tool_calls")
                return
            yield StreamEvent(type="done", stop_reason="end_turn")

    contexte = SimpleNamespace(
        config_effective=None, system_prompt="", messages=[SimpleNamespace(role="user", content=DEMANDE)],
    )
    evenements = [json.loads(e.removeprefix("data: ")) async for e in chat._execute_tools_and_continue(
        Double(), None, contexte, "", _appels(bruts, "brut"), [GENERATE_DOCUMENT_TOOL], "karim", 3,
    )]

    assert len(resultats_du_premier_tour) == 2
    assert all(r.is_error and "Markdown" in r.result for r in resultats_du_premier_tour)
    cartes = [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"]
    assert [c["arguments"]["title"] for c in cartes] == list(TITRES)
    assert [c["arguments"]["content"] for c in cartes] == list(MARKDOWN)
    assert not list(tmp_path.iterdir())

    for arguments, total_attendu in zip(cartes_enregistrees, (17, 265), strict=True):
        resultat = await XlsxSkill(tmp_path).execute(SkillParams(
            title=arguments["title"], content=arguments["content"],
        ))
        classeur = load_workbook(resultat.file_path)
        feuille = classeur.active
        total = next(cell for cell in feuille["A"] if cell.value == "Total")
        assert feuille.cell(total.row, 2).data_type == "f"
        evaluateur = _Evaluateur(classeur)
        assert evaluateur.cellule(feuille, total.row, 2) == total_attendu
        if total_attendu == 265:
            assert [evaluateur.cellule(feuille, i, 3) for i in range(total.row - 3, total.row)] == pytest.approx(
                [95 / 265, 128 / 265, 42 / 265],
            )


@pytest.mark.parametrize("symbole", ["-", "*", "+", "•"])
def test_redemander_le_planning_en_tableau_avant_accord(symbole):
    from app.services.tool_confirmations import refus_de_document

    contenu = (
        "- Date de début : 2026-12-14\n- Cadrage : 2 jours ouvrés (du 14 au 15)\n"
        "- Audit : 3 jours ouvrés (du 16 au 18)\n- Restitution : 1 jour ouvré (le 19)"
    ).replace("- ", symbole + " ")
    arguments = {"format": "xlsx", "title": "Planning", "content": contenu}
    refus = refus_de_document(arguments)
    assert refus and "tableau Markdown" in refus and "aucune carte" in refus
    assert refus_de_document({**arguments, "format": "docx"}) is None
    assert refus_de_document({**arguments, "content": contenu + "\n\n" + MARKDOWN[0]}) is None
