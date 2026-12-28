"""Relecture du 28/12/2026. Des suites de gestes tirées au hasard (graine fixe) sur devis, acomptes, soldes, avoirs, versements,
corrections, annulations et changement d'année. Après chaque geste, la fiche, la liste, l'accueil, la conversation et le papier
sont comparés à un registre en centimes tenu à part (tests/argent_094/registre.py), qui n'appelle pas l'application.

Pour chercher plus loin : ajouter des graines à la liste."""
import pytest
from app.models.entities import Contact

from tests.argent_094 import horloge
from tests.argent_094.fabrique import Fabrique
from tests.argent_094.gestes import poste
from tests.test_093_changer_depuis_la_conversation import ranger


@pytest.mark.parametrize("graine", [3, 8, 14, 32, 38, 56])
async def test_le_registre_et_l_application_disent_la_meme_chose(client, monkeypatch, tmp_path, graine):
    poste(monkeypatch, tmp_path)
    horloge.regler(2026, 12, 1 + graine % 24, 9 + graine % 9)
    fabrique = Fabrique(client, graine, tmp_path)
    fabrique.clients = await ranger(
        Contact(first_name="Zoé", last_name="Vidal", address="2 rue des Essais, Manosque", email="zoe@exemple.test"),
        Contact(first_name="Sean", last_name="O'Brien", address="4 rue des Essais, Manosque", email="sean@exemple.test"),
        Contact(first_name="", last_name="", company="L'Atelier d'Émilie", address="6 rue des Essais, Manosque", email="emilie@exemple.test"))
    fabrique.noms = dict(zip(fabrique.clients, ("Zoé Vidal", "Sean O'Brien", "L'Atelier d'Émilie"), strict=True))
    await fabrique.derouler(40)
    assert not fabrique.ecarts, "\n".join(fabrique.ecarts)
