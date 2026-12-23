"""0.93 (Plateau, passe 10) : « c bon jé eu lémailleur » : la tâche ouverte ne se retrouvait pas. Vu à la mesure, corrigé après. Données inventées."""

import pytest
from app.services.taches_evoquees import evoque


@pytest.mark.parametrize(("message", "titre", "attendu"), [
    ("c bon jé eu lémailleur", "Appeler l'émailleur pour les deux jarres", True), ("jé rapelé larchitecte", "Rappeler l'architecte", True),
    ("la maison est livrée", "Commander l'aiguille", False), ("c bon pour demain", "Appeler l'émailleur", False)])
def test_l_article_colle_au_mot_s_entend(message, titre, attendu):
    assert evoque(message, titre) is attendu
