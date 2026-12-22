"""0.93 (Plateau, passe 1) : « Combien j'ai de clients dans Odoo ? »

La carte acceptée rendait « Groups : ; Model : res.partner; Aggregates :
__count; Has more : non; Next hint : non renseigné. ». Chiffres inventés."""

import pytest
from app.services import mcp_odoo
from app.services.mcp_service import MCPServerStatus
from app.services.tool_capabilities import note_des_connecteurs_en_panne


def _calcul(groupes, *, modele="res.partner", par=(), calculs=("__count",), suite=False):
    return {"structuredContent": {"groups": groupes, "model": modele, "groupby": list(par), "aggregates": list(calculs),
                                  "has_more": suite, "next_hint": None}}


@pytest.mark.parametrize(("groupes", "attendu"), [
    ([{"__count": 1342}], "1 342 contacts dans Odoo."), ([{"__count": 1}], "1 contact dans Odoo."),
    ([{"__count": 0}], "Aucune fiche ne correspond dans Odoo (contacts)."), ([], "Aucune fiche ne correspond dans Odoo (contacts)."),
])
def test_un_comptage_est_un_nombre(groupes, attendu):
    assert mcp_odoo.presenter_resultat("aggregate_records", _calcul(groupes)) == attendu


def test_un_total_se_lit():
    texte = mcp_odoo.presenter_resultat("aggregate_records", _calcul(
        [{"__count": 12, "amount_total:sum": 15230.5, "amount_total:avg": 1269.21}], modele="sale.order",
        calculs=["__count", "amount_total:sum", "amount_total:avg"]))
    assert texte.splitlines()[0].startswith("12 ") and "- Montant total : 15 230,50" in texte
    assert "- Montant total (moyenne) : 1 269,21" in texte


def test_un_regroupement_se_lit_ligne_par_ligne():
    texte = mcp_odoo.presenter_resultat("aggregate_records", _calcul(
        [{"country_id": [75, "France"], "__count": 30}, {"country_id": False, "__count": 2, "__extra_domain": [["x", "=", 1]]}],
        par=["country_id"], suite=True))
    assert texte == "Dans Odoo, contacts par pays, les premiers résultats :\n- France : 30 contacts\n- Non renseigné : 2 contacts"


class _Serveur:
    def __init__(self, nom, etat):
        self.name, self.status = nom, MCPServerStatus(etat)


@pytest.mark.parametrize(("etat", "message", "dit"), [
    ("error", "Combien j'ai de clients dans Odoo ?", True), ("stopped", "cherche Garcia dans ODOO", True),
    ("running", "Combien j'ai de clients dans Odoo ?", False), ("error", "Combien j'ai de clients ?", False),
    ("error", "les odoorats du jardin", False),
])
def test_un_connecteur_en_panne_se_dit(etat, message, dit):
    service = type("Service", (), {"servers": {"s": _Serveur("Odoo", etat), "f": _Serveur("Fichiers", "running")}})()
    note = note_des_connecteurs_en_panne(service, [message])
    assert bool(note) is dit and ("« Odoo »" in note) is dit
