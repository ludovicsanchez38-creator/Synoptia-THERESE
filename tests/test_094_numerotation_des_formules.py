"""Un modèle compte ses lignes à sa façon : le titre, la ligne vide entre deux tableaux. Chaque formule lit quand même la sienne."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import valeurs_des_formules, verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill


def _wb(tmp_path, contenu):
    return XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Suivi", content=contenu))


@pytest.mark.parametrize("entete", [1, 2, 3])
def test_l_en_tete_en_ligne_1_2_ou_3(tmp_path, entete):
    """En ligne 2 (le titre compté), « Coupe » valait le montant de « Retouche », et le total en perdait une."""
    a, b, c = entete + 1, entete + 2, entete + 3
    wb = _wb(tmp_path, f"## Suivi\n| Poste | Quantité | Prix (€) | TVA | Total HT (€) | TVA (€) |\n|---|---|---|---|---|---|\n| Coupe | 10 | 4 | 10 % | =B{a}*C{a} | =E{a}*D{a} |\n"
                       f"| Retouche | 3 | 542 | 20 % | =B{b}*C{b} | =E{b}*D{b} |\n| Total | | | | =SUM(E{a}:E{b}) | =SUM(F{a}:F{b}) |\n| Total TTC | | | | | =E{c}+F{c} |")
    assert verifier_classeur(wb) == []
    v = valeurs_des_formules(wb)
    assert [v["Suivi", r, 5] for r in (4, 5, 6)] == [40, 1626, 1666] and v["Suivi", 7, 6] == pytest.approx(1666 + 4 + 325.2)


@pytest.mark.parametrize(("titre", "vides"), [("", 0), ("", 1), ("### Dépenses\n\n", 0), ("### Dépenses\n\n", 1), ("### Dépenses\n\n", 2), ("### Dépenses\n\n", 3)])
def test_deux_tableaux_quel_que_soit_le_compte_des_lignes_vides(tmp_path, titre, vides):
    d = 5 + vides  # l'en-tête du second tableau, tel que le modèle le compte
    wb = _wb(tmp_path, f"## Caisse\n| Recettes | Montant (€) |\n|---|---|\n| Marché | 900 |\n| Boutique | 450 |\n| Total recettes | =SUM(B2:B3) |\n\n{titre}| Dépenses | Montant (€) |\n|---|---|\n"
                       f"| Loyer | 300 |\n| Farine | 125 |\n| Total dépenses | =SUM(B{d + 1}:B{d + 2}) |\n| Solde | =B4-B{d + 3} |")
    assert verifier_classeur(wb) == []
    assert sorted(valeurs_des_formules(wb).values()) == [425, 925, 1350]


def test_net_plus_tva_apres_une_remise_n_oublie_rien(tmp_path):
    """« Total TTC =SUM(net:TVA) » était refusé après l'accord : « oublie la ligne Remise »."""
    wb = _wb(tmp_path, "| Poste | Total (€) |\n|---|---|\n| Bois | 100 |\n| Pose | 300 |\n| Total HT | =SUM(B2:B3) |\n| Remise 10 % | =-B4*10% |\n| Net HT | =B4+B5 |\n| TVA 20 % | =B6*20% |\n| Total TTC | =SUM(B6:B7) |")
    assert verifier_classeur(wb) == [] and valeurs_des_formules(wb)["Données", 10, 2] == 432
