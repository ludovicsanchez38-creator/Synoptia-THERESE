"""Un mot d'introduction ne change ni l'ordre ni le contenu de la trame."""
import json

import pytest
from app.services.document_orchestrator import parse_outline_response

PLAN = [{"title": "Le besoin [Zoé]", "brief": "Portail", "depth": 0},
        {"title": "Le prix", "brief": "Total et acompte", "depth": 1}]
TABLEAU = json.dumps(PLAN)


@pytest.mark.parametrize("texte", [f"Voici le plan proposé.\n{TABLEAU}", f"{TABLEAU}\nIl reste à préciser le prix.",
                                   json.dumps({"sections": PLAN})])
def test_le_plan_est_entier(texte):
    assert parse_outline_response(texte) == PLAN


@pytest.mark.parametrize("texte", [TABLEAU + "\nOu bien\n" + TABLEAU, '{"sections": ' + TABLEAU,
                                   json.dumps({"exemple": PLAN}), TABLEAU[:-1], "[42]"])
def test_aucun_choix_entre_deux_plans_ou_extrait_incomplet(texte):
    with pytest.raises(ValueError, match="trame illisible"):
        parse_outline_response(texte)
