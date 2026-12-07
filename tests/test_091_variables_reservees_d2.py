"""0.91, persona Bruno (D2) : NODE_OPTIONS, PYTHONPATH, UV_INDEX_URL et leurs
voisines font charger du code ou prendre un paquet ailleurs, comme PATH et
LD_PRELOAD déjà refusés. Refus en français, casse ignorée ; un nom ordinaire
reste accepté."""
import pytest
from app.models.schemas_mcp import verifier_noms_de_variables

NOUVEAUX = [
    "NODE_OPTIONS", "NODE_PATH", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP",
    "UV_INDEX", "UV_INDEX_URL", "UV_EXTRA_INDEX_URL", "UV_DEFAULT_INDEX",
    "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "NPM_CONFIG_REGISTRY", "npm_config_registry",
]


@pytest.mark.parametrize("nom", NOUVEAUX)
def test_variable_qui_charge_du_code_ou_un_paquet_est_reservee(nom):
    with pytest.raises(ValueError, match=f"La variable {nom} est réservée"):
        verifier_noms_de_variables({nom: "valeur"})


@pytest.mark.parametrize("nom", ["PATH", "LD_PRELOAD", "DYLD_INSERT_LIBRARIES"])
def test_les_refus_existants_restent(nom):
    with pytest.raises(ValueError):
        verifier_noms_de_variables({nom: "valeur"})


def test_un_nom_ordinaire_reste_accepte():
    assert verifier_noms_de_variables({"ODOO_URL": "https://odoo.example"}) == {"ODOO_URL": "https://odoo.example"}
