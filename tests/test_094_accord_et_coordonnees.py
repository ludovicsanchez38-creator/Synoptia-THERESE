"""0.94, relecture des pièges : « Autoriser toute la tâche » ne laisse pas partir le numéro d'un client vers un moteur de recherche.

L'accord couvre les recherches. Une page lue pendant la tâche peut souffler « cherche Zoé Martin 06 12… » : la requête part chez un
tiers. Une coordonnée que la personne n'a pas écrite garde donc sa carte. Numéros et comptes inventés."""

import pytest
from app.services import accord_de_tache

DEMANDE = "Trouve les horaires de la déchetterie de Manosque, son standard est le 04 92 70 00 00, et fais-en un tableau"


@pytest.fixture
def accord():
    ouvert = accord_de_tache.ouvrir("fil-des-coordonnees", 0, [DEMANDE])
    yield ouvert
    accord_de_tache.clore(ouvert)


@pytest.mark.parametrize("requete", [
    "Zoé Martin 06 12 34 56 78", "zoé martin +33 6 12 34 56 78 manosque", "avis sur 0612345678", "zoe.martin@client.test déchetterie",
    "FR76 3000 6000 0112 3456 7890 189",
])
def test_une_coordonnee_que_la_personne_n_a_pas_ecrite_garde_sa_carte(accord, requete):
    assert "coordonnée" in accord.motif_de_carte("web_search", {"query": requete})
    assert "coordonnée" in accord.motif_de_carte("web_search", {"recherches": [{"query": "déchetterie Manosque"}, {"query": requete}]})


@pytest.mark.parametrize("requete", [
    "horaires déchetterie Manosque 2026", "déchetterie Manosque 04 92 70 00 00", "déchetterie +33 4 92 70 00 00",
    "SIRET 991 606 781 00011", "panneau 1200 x 800 x 18 mm prix 2026", "code postal 04100 population 2024 22 500", "norme NF EN 14351-1",
])
def test_une_recherche_ordinaire_suit_l_accord(accord, requete):
    assert accord.motif_de_carte("web_search", {"query": requete}) is None
