"""Karim, GLM. Un planning avec une variable à remplacer donne trois #NOM?."""

import json
from types import SimpleNamespace

import pytest
from app.routers import chat
from app.services.providers.base import StreamEvent, ToolCall
from app.services.skills.formules_tableur import verifier_classeur
from app.services.tool_confirmations import refus_de_document
from app.services.workspace_tools import GENERATE_DOCUMENT_TOOL
from openpyxl import Workbook

DEMANDE = (
    "Mets dans un classeur Excel un planning qui commence le 14 décembre 2026. Cadrage 2 jours ouvrés, "
    "audit 3 jours ouvrés, restitution 1 jour ouvré. Calcule les fins et les débuts au moyen de WORKDAY."
)
BRUT = """| Phase | Durée (jours ouvrés) | Date de début | Date de fin | Formule Excel |
|------|----------------------|---------------|-------------|---------------|
| Cadrage | 2 | 14/12/2026 | 16/12/2026 | =WORKDAY(DATE(2026;12;14); 2-1; ${jours_fériés}) |
| Audit | 3 | 17/12/2026 | 19/12/2026 | =WORKDAY(DATE(2026;12;17); 3-1; ${jours_fériés}) |
| Restitution | 1 | 20/12/2026 | 20/12/2026 | =WORKDAY(DATE(2026;12;20); 1-1; ${jours_fériés}) |

## Notes
- ${jours_fériés} représente la plage contenant les jours fériés de la période"""
REPRIS = """| Phase | Durée (jours ouvrés) | Date de début | Date de fin |
|------|----------------------|---------------|-------------|
| Cadrage | 2 | 14/12/2026 | =WORKDAY(C2,B2-1) |
| Audit | 3 | =WORKDAY(D2,1) | =WORKDAY(C3,B3-1) |
| Restitution | 1 | =WORKDAY(D3,1) | =WORKDAY(C4,B4-1) |"""


@pytest.mark.asyncio
async def test_seul_le_planning_sans_variable_arrive_a_la_confirmation(monkeypatch):
    cartes = []
    retours = []
    monkeypatch.setattr(chat, "register_pending", lambda nom, args, *a, **k: cartes.append(args) or "planning")

    def appel(contenu, identifiant):
        return ToolCall(id=identifiant, name="generate_document", arguments={
            "format": "xlsx", "title": "Planning", "content": contenu,
        })

    class Double:
        config = SimpleNamespace(provider=SimpleNamespace(value="synthetic"), model="faux")

        async def continue_with_tool_results(self, context, texte, appels, resultats, *args, **kwargs):
            if not retours:
                retours.extend(resultats)
                assert cartes == []
                yield StreamEvent(type="tool_call", tool_call=appel(REPRIS, "corrigé"))
                yield StreamEvent(type="done", stop_reason="tool_calls")
                return
            yield StreamEvent(type="done", stop_reason="end_turn")

    contexte = SimpleNamespace(
        config_effective=None, system_prompt="", messages=[SimpleNamespace(role="user", content=DEMANDE)],
    )
    evenements = [json.loads(e.removeprefix("data: ")) async for e in chat._execute_tools_and_continue(
        Double(), None, contexte, "", [appel(BRUT, "brut")], [GENERATE_DOCUMENT_TOOL], "planning", 3,
    )]
    assert retours[0].is_error and "WORKDAY" in retours[0].result
    confirmations = [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"]
    assert [c["arguments"]["content"] for c in confirmations] == [REPRIS]
    assert [c["content"] for c in cartes] == [REPRIS]
    assert "=WORKDAY(D5,1)" in cartes[0]["_apercu_ecran"]


def test_le_controle_du_fichier_repere_la_variable_dans_le_calcul(tmp_path):
    classeur = Workbook()
    feuille = classeur.active
    feuille["E4"] = "=WORKDAY(DATE(2026,12,14), 2-1, ${jours_fériés})"
    feuille["E5"] = '="${jours_fériés}"'
    feuille["E6"] = "=SUM({1,2})"
    classeur.save(tmp_path / "planning.xlsx")
    erreurs = verifier_classeur(tmp_path / "planning.xlsx")
    assert len(erreurs) == 1
    assert "E4" in erreurs[0] and "variable" in erreurs[0]


@pytest.mark.parametrize("valeur", ["=SUM(${postes})", "**=B2*${taux}**", "__=${taux}*C2__"])
def test_variable_dans_un_autre_calcul(valeur):
    contenu = f"Poste | Total\n--- | ---\nFrais | {valeur}"
    refus = refus_de_document({"format": "xlsx", "title": "Frais", "content": contenu})
    assert refus and "variable" in refus
    assert refus_de_document({"format": "docx", "title": "Méthode", "content": contenu}) is None


@pytest.mark.parametrize("valeur", [
    "=WORKDAY(C2,B2-1,$F$2:$F$10)", '=IF(A2="","", "${nom}")', "='Budget ${année}'!B2",
    "Exemple de variable ${taux}", "=SUM({1,2})",
])
def test_garder_les_plages_les_constantes_et_les_exemples(valeur):
    contenu = f"| Nom | Valeur |\n| --- | --- |\n| Exemple | {valeur} |\n\n## Note\n- Utiliser ${{nom}}"
    assert refus_de_document({"format": "xlsx", "title": "Méthode", "content": contenu}) is None
