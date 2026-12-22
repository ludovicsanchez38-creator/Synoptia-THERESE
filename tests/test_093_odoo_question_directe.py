"""0.93 : « l'adresse de l'Hôtel des Remparts dans Odoo » échouait dès qu'un champ manquait, et « qui me doit
de l'argent ? » finissait par « j'ai lu les champs, repose ta question ».

La seconde lecture reprenait les clés internes de la carte : le serveur la refusait (« Unknown argument »).
Données inventées."""
from types import SimpleNamespace

import pytest
from app.routers import chat
from app.services import mcp_odoo
from app.services.mcp_service import ToolCallResult
from app.services.tool_confirmations import ArgumentsConfirmes

REFUS = "Error executing tool search_records: Invalid field 'country_id', 'street2' on res.partner: it does not exist, or this user cannot see it"


async def test_la_seconde_lecture_ne_porte_que_les_arguments_du_serveur(monkeypatch):
    appels = []

    async def appeler(_nom, arguments):
        publics = getattr(arguments, "publics", arguments)
        appels.append(publics)
        if inconnus := set(publics) - {"model", "domain", "fields", "limit"}:
            return ToolCallResult("search_records", "s", False, error=f"Unknown argument(s) for search_records: {inconnus}")
        if "street2" in publics["fields"]:
            return ToolCallResult("search_records", "s", False, error=REFUS)
        return ToolCallResult("search_records", "s", True, result={"structuredContent": {
            "records": [{"id": 6, "name": "Hôtel des Remparts", "street": "6 rue du Marché"}], "total": 1, "model": "res.partner"}})

    async def rien(*_a, **_k):
        return True

    monkeypatch.setattr(chat, "get_mcp_service", lambda: SimpleNamespace(
        execute_tool_call=appeler, servers={"s": SimpleNamespace(args=["mcp-server-odoo==0.9.0"], command="uvx")}))
    monkeypatch.setattr("app.services.action_journal.terminer", rien)
    monkeypatch.setattr(chat, "_ecrire_reponse", rien)
    publics = {"model": "res.partner", "fields": ["name", "street", "street2", "country_id"], "limit": 10}
    carte = ArgumentsConfirmes({**publics, "_provenance_documents": "sans_document", "_resume_ecran": "Chercher un contact"}, publics)
    rendu = await chat._executer_action_confirmee("s__search_records", carte, "fil", None, "trace")
    assert rendu["status"] == "executed" and "6 rue du Marché" in rendu["result"]
    assert appels[1] == {"model": "res.partner", "fields": ["name", "street"], "limit": 10}


@pytest.mark.parametrize(("outil", "modele", "demande", "raccourci"), [
    ("get_fields", "account.move", "Qui me doit de l'argent d'après Odoo ?", "amount_residual"),
    ("get_fields", "sale.order", "Quels devis Odoo attendent une réponse ?", "sent : devis envoyé"),
    ("get_fields", "account.move", "Quels champs a une facture dans Odoo ?", None),
    ("get_fields", "x_chantier", "Combien de chantiers dans Odoo ?", None),
    ("list_models", "", "Quel est mon plus gros client dans Odoo cette année ?", "account.move (factures"),
    ("get_current_context", "", "Quel est mon plus gros client dans Odoo cette année ?", "date"),
    ("list_models", "", "À quelles données d'Odoo as-tu accès ?", None),
    ("get_current_context", "", "Avec quel utilisateur es-tu connectée à Odoo ?", None),
    ("search_records", "account.move", "Qui me doit de l'argent ?", None)])
def test_la_liste_des_champs_ne_remplace_pas_la_reponse(outil, modele, demande, raccourci):
    rendu = mcp_odoo.au_lieu_de_l_inventaire(outil, {"model": modele}, demande)
    assert (raccourci in rendu) if raccourci else rendu is None


def test_une_liste_de_factures_dit_le_reste_du_et_l_echeance():
    def facture(numero, client, total, reste, echeance):
        return {"id": 1, "name": numero, "partner_id": [1, client], "amount_total": total, "payment_state": "partial",
                "amount_residual": reste, "invoice_date_due": echeance}
    texte = mcp_odoo.presenter_resultat("search_records", {"structuredContent": {"model": "account.move", "total": 2, "records": [
        facture("FAC/2026/0044", "Bâti Durance", 4800.0, 1300.0, "2026-12-12"), facture("FAC/2026/0041", "Garage Rossi", 1800.0, 1800.0, "2026-11-30")]}})
    lignes = texte.split("\n")
    assert lignes[1].endswith("reste 1 300,00 · échéance 12/12/2026")
    assert "reste" not in lignes[2] and lignes[2].endswith("échéance 30/11/2026")


def test_le_stock_se_dit_en_francais():
    texte = mcp_odoo.presenter_resultat("search_records", {"structuredContent": {
        "model": "product.product", "total": 1, "records": [{"id": 42, "name": "Tableau 3 rangées", "qty_available": 2.0}]}})
    assert "- En stock : 2,00" in texte and "qty" not in texte


def test_les_lectures_disent_qu_il_n_y_en_a_qu_une():
    """« Bâti Durance m'a payé ? » s'arrêtait sur la fiche du client, sans une facture."""
    outils = [SimpleNamespace(name=n, description="Search.") for n in ("search_records", "aggregate_records", "get_record")]
    rendus = mcp_odoo.outils_proposes(mcp_odoo.outils_proposes(outils, True), True)
    assert [o.description.count("UNE seule lecture") for o in rendus] == [1, 1, 0]
    assert "['partner_id', 'ilike', 'Nom']" in rendus[0].description
