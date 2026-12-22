"""0.93 (Plateau, passe 8) : « combien de ventes en décembre ? » sur un vrai Excel : zéro, donné comme un nombre exact, pour trois en vrai.

Les dates d'Excel se lisaient « 2026-12-05 00:00:00 ». « À Volx ou à Oraison » et « par mois » ne se comptaient pas non plus."""
from datetime import date

import pytest
from app.services.comptage_fichier import compter
from openpyxl import Workbook

VENTES = ((date(2026, 10, 30), "Volx", 100), (date(2026, 11, 3), "Oraison", 250), (date(2026, 11, 28), "Manosque", 80), (date(2026, 12, 1), "Volx", 40), (date(2026, 12, 5), "Oraison", 60), (date(2026, 12, 31), "Manosque", 500))


@pytest.fixture(params=["xlsx", "csv", "csv en lettres"])
def releve(request, tmp_path):
    if request.param == "xlsx":
        w = Workbook()
        w.active.append(["Date", "Commune", "Montant"])
        for ligne in VENTES:
            w.active.append(ligne)
        w.save(tmp_path / "ventes.xlsx")
        return tmp_path / "ventes.xlsx"
    mois = {10: "octobre", 11: "novembre", 12: "décembre"}
    lignes = [f"{f'{d.day} {mois[d.month]} {d.year}' if 'lettres' in request.param else f'{d:%d/%m/%Y}'};{c};{m}" for d, c, m in VENTES]
    (tmp_path / "ventes.csv").write_text("Date;Commune;Montant\n" + "\n".join(lignes) + "\n")
    return tmp_path / "ventes.csv"


def _nombre(chemin, *filtres, **reste):
    return compter(chemin, [{"libelle": "x", "filtres": [dict(zip(("colonne", "test", "valeur"), f, strict=False)) for f in filtres], **reste}])["comptes"][0]


@pytest.mark.parametrize(("test", "valeur", "attendu"), [
    ("contient", "décembre", 3), ("contient", "décembre 2026", 3), ("contient", "12/2026", 3), ("egal", "2026-12", 3), ("contient", "2026", 6), ("egal", "05/12/2026", 1),
    ("plus_grand", "30/11/2026", 3), ("plus_petit", "novembre 2026", 1), ("entre", "01/11/2026 et 30/11/2026", 2), ("entre", "novembre et décembre", 5), ("different", "décembre", 3)])
def test_une_periode_se_compte(releve, test, valeur, attendu):
    assert _nombre(releve, ("Date", test, valeur))["nombre"] == attendu


def test_par_mois_dans_l_ordre(releve):
    lu = _nombre(releve, par="Date", somme="Montant")
    assert [(g["valeur"], g["nombre"], g["somme"]) for g in lu["par"]] == [("octobre 2026", 1, "100"), ("novembre 2026", 2, "330"), ("décembre 2026", 3, "600")]
    assert [g["valeur"] for g in _nombre(releve, par="Date par trimestre")["par"]] == ["4e trimestre 2026"]


@pytest.mark.parametrize("valeur", ["Volx|Oraison", "Volx ou Oraison"])
def test_plusieurs_valeurs_au_choix(releve, valeur):
    assert _nombre(releve, ("Commune", "egal", valeur))["nombre"] == 4 and _nombre(releve, ("Commune", "different", valeur))["nombre"] == 2


def test_entre_deux_montants(releve):
    assert _nombre(releve, ("Montant", "entre", "60 et 250"))["nombre"] == 4


def test_un_filtre_muet_montre_ce_que_la_colonne_contient(releve):
    lu = _nombre(releve, ("Commune", "egal", "Volxe"))
    assert lu["nombre"] == 0 and "Volx" in lu["aucune_ligne_ne_correspond"]["valeurs_presentes"]["Commune"]
    assert "aucune_ligne_ne_correspond" not in _nombre(releve, ("Commune", "egal", "Volx"))


def test_un_mois_sur_deux_annees_demande_laquelle(tmp_path):
    (tmp_path / "v.csv").write_text("Date;Montant\n05/12/2025;10\n05/12/2026;20\n")
    assert "2025, 2026" in _nombre(tmp_path / "v.csv", ("Date", "contient", "décembre"))["error"]
    assert _nombre(tmp_path / "v.csv", ("Date", "contient", "décembre 2025"))["nombre"] == 1


def test_une_reference_n_est_pas_une_date(tmp_path):
    (tmp_path / "v.csv").write_text("Référence;Montant\nA-12;10\nB-12;20\nA-14;5\n")
    assert _nombre(tmp_path / "v.csv", ("Référence", "contient", "A"))["nombre"] == 2
