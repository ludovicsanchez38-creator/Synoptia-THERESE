"""Les heures données restent des heures et les tarifs horaires le disent."""
import pytest
from app.services.skills import init_skills
from app.services.tarifs import respecter_unites

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils

RETRAIT = "| Poste | Durée (h) | Déduction (h) | Net (h) |\n|---|---|---|---|\n| Four | 6 | 0.5 | =B2-C2 |"
HEURES = "| Poste | Durée (h) |\n|---|---|\n| Four | 6 |"
TARIF = "| Service | Coût |\n|---|---|\n| Tirage | 80 € |\n| Retouche | 50 € |"


@pytest.mark.parametrize("nom", ["broderie", "gravure", "retouche"])
def test_le_tarif_horaire_qui_suit_un_forfait(nom):
    demande = f"mes tarifs emballage vingt euros l'heure de {nom} cinquante euros"
    assert respecter_unites(f"Emballage : 20 €/h\n{nom} : 50 €/h", [demande]) == f"Emballage : 20 €\n{nom} : 50 €/h"


def _appel(contenu):
    return outils(("generate_document", {"format": "xlsx", "title": "Atelier", "content": contenu}))


@pytest.mark.parametrize(("demande", "erreur", "juste"), [
    ("Moins trente dehors, mes boulangers ont fait 6 h. Total dans Excel.", RETRAIT, HEURES),
    ("Il fait -8 au dépôt, total des heures des livreurs dans Excel, 6 h.", RETRAIT, HEURES),
    ("Mes tarifs photo dans Excel, tirage 80 euros et l’heure de retouche à 50 euros.", TARIF, TARIF.replace("50 €", "50 €/h")),
])
async def test_relecture_avant_la_carte(client, monkeypatch, demande, erreur, juste):
    await init_skills()
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [_appel(erreur), _appel(juste), flux_texte("Vérifiez.")])
    assert len(appels) >= 2 and any("DOCUMENT À REVOIR" in m["content"] for m in appels[1]["messages"] if m["role"] == "tool")
    args = cartes["generate_document"]["confirmation"]["arguments"]
    assert args["content"] == juste and "a_savoir" not in args


async def test_retenue_inexpliquée_dite_sur_la_carte(client, monkeypatch):
    await init_skills()
    _, cartes, _ = await _jouer(client, monkeypatch, "Totalise mes 6 heures dans Excel.", [_appel(RETRAIT), _appel(RETRAIT), flux_texte("Vérifiez.")])
    assert "déduction" in cartes["generate_document"]["confirmation"]["arguments"]["a_savoir"]


@pytest.mark.parametrize("demande", ["Enlève une pause de 30 min de mes 6 heures", "Six heures moins trente minutes", "Déduis une demi-heure"])
async def test_retenue_explicite_autorisee(client, monkeypatch, demande):
    await init_skills()
    _, cartes, _ = await _jouer(client, monkeypatch, "Excel. " + demande, [_appel(RETRAIT), flux_texte("Vérifiez.")])
    assert "a_savoir" not in cartes["generate_document"]["confirmation"]["arguments"]
