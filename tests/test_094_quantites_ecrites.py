"""« 42 kg », « 48 €/h », « 08:00 », « 3h30 » dans une case : le calcul les lit, l'écran garde l'unité. Données inventées."""
import pytest
from app.services.skills.apercu_classeur import valeur_affichee
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import (
    lire_nombre,
    valeurs_des_formules,
    verifier_classeur,
)
from app.services.skills.xlsx_generator import XlsxSkill


def _lu(tmp_path, contenu):
    wb = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Suivi", content=contenu))
    return wb, {(c, r): v for (_, r, c), v in valeurs_des_formules(wb).items()}


def _affiche(wb, adresse, valeurs):
    case = wb.active[adresse]
    return valeur_affichee(valeurs.get((case.column, case.row), case.value), case.number_format)


def test_une_recolte_en_kilos_n_a_plus_un_total_de_zero(tmp_path):
    wb, v = _lu(tmp_path, "| Rucher | Lavande | Châtaignier | Total |\n|---|---|---|---|\n| Tilleuls | 42 kg | 18,5 kg | =SUM(B2:C2) |\n| Lac | 27 kg | - | =SUM(B3:C3) |\n"
                          "| Total | =SUM(B2:B3) | =SUM(C2:C3) | =SUM(D2:D3) |\n| Prix au kilo | 14,50 € | 13 € | |\n| Valeur | =B4*B5 | =C4*C5 | =SUM(B6:C6) |")
    assert verifier_classeur(wb) == []
    assert [v[4, r] for r in (4, 5, 6, 8)] == [60.5, 27, 87.5, 69 * 14.5 + 18.5 * 13]
    assert _affiche(wb, "B4", v) == "42 kg" and _affiche(wb, "C4", v) == "18,5 kg" and _affiche(wb, "D4", v) == "60,5 kg"


def test_un_planning_en_heures_se_compte(tmp_path):
    wb, v = _lu(tmp_path, "| Jour | Début | Fin | Heures |\n|---|---|---|---|\n| Lundi | 08:00 | 16:30 | =(C2-B2)*24-1 |\n| Mardi | 8h | 12h | =(C3-B3)*24 |\n| Mercredi | | | =IF(OR(B4=\"\",C4=\"\"),0,(C4-B4)*24) |\n| Total | | | =SUM(D2:D4) |")
    assert verifier_classeur(wb) == []
    assert [round(v[4, r], 6) for r in (4, 5, 6, 7)] == [7.5, 4, 0, 11.5]
    assert wb.active["B4"].number_format == "hh:mm"


def test_l_ecart_de_deux_heures_reste_une_duree(tmp_path):
    wb, _ = _lu(tmp_path, "| Jour | Début | Fin | Durée |\n|---|---|---|---|\n| Lundi | 08:00 | 16:30 | =C2-B2 |\n| Mardi | 08:00 | 12:00 | =C3-B3 |\n| Total | | | =SUM(D2:D3) |")
    assert verifier_classeur(wb) == [] and {wb.active[a].number_format for a in ("D4", "D5", "D6")} == {"[h]:mm"}


def test_une_duree_dite_se_multiplie_par_un_taux(tmp_path):
    wb, v = _lu(tmp_path, "| Client | Durée | Taux | Montant |\n|---|---|---|---|\n| Aubert | 3h30 | 55 €/h | =B2*C2 |\n| Roche | 2h | 55 €/h | =B3*C3 |\n| Total | =SUM(B2:B3) | | =SUM(D2:D3) |")
    assert verifier_classeur(wb) == [] and (v[2, 6], v[4, 6]) == (5.5, 302.5)
    assert _affiche(wb, "B4", v) == "3,5 h" and _affiche(wb, "C4", v) == "55 €/h" and _affiche(wb, "D6", v) == "302,50 €"


@pytest.mark.parametrize("contenu", [
    "| Poste | Poids |\n|---|---|\n| Farine | 500 g |\n| Sucre | 1,2 kg |\n| Total | =SUM(B2:B3) |",
    "| Poste | Heures |\n|---|---|\n| Pose | 3 à 4 h |\n| Finition | 2 |\n| Total | =SUM(B2:B3) |",
    "| Jour | Début | Fin | Paie |\n|---|---|---|---|\n| Lundi | 08:00 | 16:00 | =(C2-B2)*14 |\n| Mardi | 08:00 | 12:00 | =(C3-B3)*14 |",
], ids=["deux unités", "fourchette", "heures sans 24"])
def test_ce_qui_ne_se_calcule_pas_se_dit(tmp_path, contenu):
    """Un total de zéro, ou une paie divisée par 24, ne passe plus pour juste."""
    wb, _ = _lu(tmp_path, contenu)
    assert verifier_classeur(wb)


def test_les_textes_qu_aucun_calcul_ne_lit_restent(tmp_path):
    wb, _ = _lu(tmp_path, "| Logement | Taille | Prix (€) |\n|---|---|---|\n| Gîte | 3 chambres | 90 |\n| Studio | 1 pièce | 45 |\n| Total | | =SUM(C2:C3) |\n| Gîtes | =COUNTIF(B2:B3,\"3 chambres\") | |")
    assert wb.active["B4"].value == "3 chambres" and verifier_classeur(wb) == []


@pytest.mark.parametrize(("texte", "valeur"), [
    ("- 50 €", -50), ("\u221250,00 €", -50), ("\u2013 12,5", -12.5), ("1.250,00 €", 1250), ("1,250.50", 1250.5), ("1.250.000", 1250000), ("1.25", 1.25), ("1,250", 1.25)])
def test_les_montants_ecrits_autrement(texte, valeur):
    assert lire_nombre(texte).valeur == valeur


@pytest.mark.parametrize("texte", ["-", "\u2013", "3-4", "12/03", "04100", "- 04100"])
def test_ce_qui_n_est_pas_un_montant_reste_un_texte(texte):
    assert lire_nombre(texte) is None
