"""0.93, Plateau (passe 5) : « un Excel de mon chiffre d'affaires par mois, avec un graphique ». L'axe des barres
partait de 2 950 € : 3 080 € à côté de 3 335 € semblait un effondrement. Et « juillet » s'écrivait « 01/07/2026 »."""
import pytest

from tests.test_093_classeur_habille import _classeur


def _demande(montants, graphique="barres"):
    lignes = "\n".join(f"| 01/{mois:02d}/2026 | {montant} | =B{rang}*2 |" for rang, (mois, montant) in enumerate(zip(range(7, 13), montants, strict=False), 2))
    return f"## CA mensuel\n| Mois | CA HT (€) | Double (€) |\n| --- | --- | --- |\n{lignes}\n\nGraphique : {graphique} ; X = Mois ; Y = CA HT (€), Double (€)"


@pytest.mark.parametrize("montants,graphique,plancher", [
    ((3335, 3335, 3080, 3335), "barres", 0), ((3335, -400, 3080, 3335), "barres", None), ((3335, 3335, 3080, 3335), "courbe", None)])
async def test_les_barres_partent_de_zero(tmp_path, montants, graphique, plancher):
    # openpyxl ne relit pas l'échelle d'un graphique posé par la feuille : lire l'objet avant l'enregistrement.
    _, classeur = await _classeur(tmp_path, _demande(montants, graphique))
    trace = classeur.worksheets[0]._charts[0]
    assert trace.y_axis.scaling.min == plancher


async def test_les_mois_s_ecrivent_en_toutes_lettres(tmp_path):
    feuille = (await _classeur(tmp_path, _demande((3335, 3335, 3080, 3335))))[1].worksheets[0]
    mois = [c for rangee in feuille.iter_rows(max_col=1) for c in rangee if c.is_date]
    assert [c.number_format for c in mois] == ["mmmm yyyy"] * 4
    assert feuille.column_dimensions["A"].width >= len("septembre 2026") + 2


async def test_des_dates_ordinaires_restent_des_dates(tmp_path):
    contenu = "## Suivi\n| Mois | Heures |\n| --- | --- |\n| 01/07/2026 | 12 |\n| 14/07/2026 | 9 |"
    feuille = (await _classeur(tmp_path, contenu))[1].worksheets[0]
    assert {c.number_format.lower() for rangee in feuille.iter_rows(max_col=1) for c in rangee if c.is_date} == {"dd/mm/yyyy"}
