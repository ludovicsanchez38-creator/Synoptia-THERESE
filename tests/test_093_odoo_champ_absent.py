"""0.93, Plateau (passe 4) : « le téléphone de Garcia dans Odoo » quand cet Odoo n'a pas de champ « mobile ».

La lecture échouait sur « un champ n'existe pas, reformule ta demande avec d'autres mots » :
personne ne sait reformuler un champ. Données inventées."""
from types import SimpleNamespace

import pytest
from app.routers import chat
from app.services import mcp_odoo
from app.services.mcp_service import ToolCallResult

REFUS = "Error executing tool search_records: Invalid field 'mobile' on res.partner: it does not exist, or this user cannot see it"


@pytest.mark.parametrize(("outil", "champs", "trace", "attendu"), [
    ("search_records", ["name", "phone", "mobile"], REFUS, ["name", "phone"]),
    ("get_record", '["name", "mobile", "fax"]', REFUS.replace("'mobile'", "'mobile', 'fax'"), ["name"]),
    ("search_records", ["mobile"], REFUS, None), ("search_records", ["name", "phone"], REFUS, None),
    ("update_record", ["name", "mobile"], REFUS, None), ("search_records", ["name", "mobile"], "Access denied", None),
    ("search_records", None, REFUS, None),
])
def test_ce_qui_se_relit(outil, champs, trace, attendu):
    rendu = mcp_odoo.sans_les_champs_inconnus(outil, {"model": "res.partner", "fields": champs}, trace)
    assert (rendu["fields"] if rendu else None) == attendu


async def test_la_recherche_aboutit_sans_le_champ_absent(monkeypatch):
    appels = []

    async def appeler(_nom, arguments):
        appels.append(arguments["fields"])
        if "mobile" in arguments["fields"]:
            return ToolCallResult("search_records", "s", False, error=REFUS)
        return ToolCallResult("search_records", "s", True, result={"structuredContent": {
            "records": [{"id": 1, "name": "Garcia SARL", "phone": "04 92 00 00 00"}], "total": 1, "model": "res.partner"}})

    async def rien(*_a, **_k):
        return True

    monkeypatch.setattr(chat, "get_mcp_service", lambda: SimpleNamespace(
        execute_tool_call=appeler, servers={"s": SimpleNamespace(args=["mcp-server-odoo==0.9.0"], command="uvx")}))
    monkeypatch.setattr("app.services.action_journal.terminer", rien)
    monkeypatch.setattr(chat, "_ecrire_reponse", rien)
    rendu = await chat._executer_action_confirmee(
        "s__search_records", {"model": "res.partner", "fields": ["name", "phone", "mobile"]}, "fil", None, "trace")
    assert appels == [["name", "phone", "mobile"], ["name", "phone"]]
    assert rendu["status"] == "executed" and "04 92 00 00 00" in rendu["result"]


def test_la_liste_des_champs_ne_se_deverse_pas_a_l_ecran():
    texte = mcp_odoo.presenter_resultat("get_fields", {"structuredContent": {"model": "res.partner", "fields": [{"name": "active", "type": "boolean"}]}})
    assert "boolean" not in texte and "Repose ta question" in texte
    outil = SimpleNamespace(name="get_fields", description="Lists fields")
    mcp_odoo.outils_proposes([outil], False)
    mcp_odoo.outils_proposes([outil], False)
    assert outil.description.count(mcp_odoo.NOTE_CHAMPS) == 1 and outil.description.endswith("Lists fields")
