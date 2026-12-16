"""0.92, vague de personas du 16/12 (rejeu du défaut D-01) : trente relevés
téléchargés sous un seul accord, dont les dix premiers étaient oubliés.

Constat : une fois l'accord de tâche étendu aux cartes sœurs, les trente
téléchargements passent, mais le service ne gardait que les vingt derniers
dépôts. Le modèle lisait « relevés 01 à 09 et 30 manquants », les
retéléchargeait et épuisait ses étapes avant le classeur.

Données inventées.
"""
import pytest
from app.services import telechargement_web as tw


@pytest.fixture(autouse=True)
def _depots_vides():
    tw.vider_les_depots()
    yield
    tw.vider_les_depots()


def _tableau(n: int) -> tw.Tableau:
    return tw.Tableau(colonnes=["Date", "Ventes"], lignes=[[f"2026-11-{j:02d}", str(n * 100 + j)] for j in range(1, 31)],
                      genre="csv")


def test_trente_releves_du_meme_fil_restent_disponibles():
    adresses = [f"http://releves.exemple.test/magasin-{n:02d}.csv" for n in range(1, 31)]
    for n, url in enumerate(adresses, start=1):
        tw.garder("fil-a", [url], _tableau(n), url)
    manquants = [url for url in adresses if tw.retrouver("fil-a", url) is None]
    assert manquants == []
    assert tw.retrouver("fil-a", adresses[0]).tableau.lignes[0][1] == "101"


def test_la_memoire_reste_bornee_par_les_cellules(monkeypatch):
    monkeypatch.setattr(tw, "_CELLULES_GARDEES", 200)
    for n in range(1, 6):
        tw.garder("fil-b", [f"http://releves.exemple.test/{n}.csv"], _tableau(n), "source")
    # 60 cellules par relevé : trois relevés, les plus récents, tiennent.
    gardes = [n for n in range(1, 6) if tw.retrouver("fil-b", f"http://releves.exemple.test/{n}.csv")]
    assert gardes == [3, 4, 5]
