"""Une formule cassée rend le classeur illisible pour Excel ; un onglet mal cité, une année en titre, le faisaient refuser. Données inventées."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import mal_ecrite, valeurs_des_formules, verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from app.services.tool_confirmations import refus_de_document

HYP = "## Hypothèses\n| Hypothèse | Valeur |\n|---|---|\n| Prix (€) | 40 |\n\n## Calcul\n| Mois | Ventes | CA (€) |\n|---|---|---|\n| Mai | 10 | =B2*{o}!$B$2 |\n| Juin | 5 | =B3*{o}!$B$2 |\n| Total | =SUM(B2:B3) | =SUM(C2:C3) |"
VENTES = "## {titre}\n| Mois | CA (€) |\n|---|---|\n| Mai | 400 |\n| Juin | 200 |\n\n## Bilan\n| Poste | Montant (€) |\n|---|---|\n| CA | =SUM({cite}!B2:B3) |"


def _wb(tmp_path, contenu):
    return XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Suivi", content=contenu))


@pytest.mark.parametrize(("ecrite", "posee"), [
    ("=SUM(B2:B3", "=SUM(B4:B5)"), ("=(B2+B3", "=(B4+B5)"), ("=SUM(B2:B3))", "=SUM(B4:B5)"), ("==B2+B3", "=B4+B5"), ("=B2×B3", "=B4*B5"), ("=B2 x B3", "=B4*B5"),
    ("=SOMME(B2:B3", "=SUM(B4:B5)"), ("=SUM(B2:B3) €", "=SUM(B4:B5)"), ("`=B2−B3`", "=B4-B5"), ("=IF(B2>0,\"3 x 4\",B3)", "=IF(B4>0,\"3 x 4\",B5)")])
def test_une_seule_lecture_possible_s_ecrit(tmp_path, ecrite, posee):
    wb = _wb(tmp_path, f"| Poste | Montant |\n|---|---|\n| A | 12 |\n| B | 3 |\n| Résultat | {ecrite} |")
    assert wb.active["B6"].value == posee and verifier_classeur(wb) == []


@pytest.mark.parametrize("formule", ["=B2+", "=B2 B3", "=SUM(B2:B3)B2", "=IF(B2>0,\"oui,B2)", "=\"a\"&B2&", "=SUM('Autre!B2:B3)", "=SUM B2:B3", "=IF(SUM(B2:B3>10,1,2)", "=ROUND(SUM(B2:B3", "=SUM(B2:B3))+B2"])
def test_les_autres_reviennent_au_modele(tmp_path, formule):
    """Le fichier était annoncé créé ; Excel proposait de le réparer et retirait le calcul."""
    assert mal_ecrite(formule)
    assert verifier_classeur(_wb(tmp_path, f"| Poste | Montant |\n|---|---|\n| A | 12 |\n| B | 3 |\n| Résultat | {formule} |"))


@pytest.mark.parametrize("formule", [
    "=TODAY()", "=-B2", "=+B2+B3", "=B2%*B3", "=IF(B2=\"\",\"\",B2-B3)", "=SUM(B2:B3,C2)", "=IF(OR(B2=\"\",C2=\"\"),0,(C2-B2)*24)", "=INDEX(A2:A4,MATCH(MAX(B2:B4),B2:B4,0))",
    "='Chiffre d''affaires'!B4*2", "=SUM(B2:B3)>=100", "=B2&\" € \"&B3", "=SUMPRODUCT((A2:A9=\"x\")*(B2:B9))", "=IF(B2,,3)", "=ROUND(B2*1.2,2)-ROUND(B2,2)", "=SUM({1,2;3,4})", "=SUM(INDEX(B:B,2):INDEX(B:B,5))", "=SUM(OFFSET(B2,0,0):B5)", "=SUM(B2:INDEX(B:B,5))", "=--(B2>0)", "=(B2+B3)*(1-C2)/B2^2"])
def test_une_formule_juste_n_est_jamais_cassee(formule):
    assert not mal_ecrite(formule)


def test_un_nom_de_colonne_entre_crochets_se_corrige_avant_la_carte():
    refus = refus_de_document({"format": "xlsx", "title": "Suivi", "content": "| Quantité | Prix | Total |\n|---|---|---|\n| 2 | 3 | =[@Quantité]*[@Prix] |"})
    assert refus is not None and "=B2*C2" in refus


@pytest.mark.parametrize("cite", ["Hypotheses", "'Hypotheses'", "hypothèses", "Hypothèses", "Hypothèse"])
def test_l_onglet_presque_bien_cite_est_le_bon(tmp_path, cite):
    wb = _wb(tmp_path, HYP.format(o=cite))
    assert verifier_classeur(wb) == [] and valeurs_des_formules(wb)["Calcul", 6, 3] == 600


@pytest.mark.parametrize(("titre", "cite"), [
    ("Chiffre d'affaires", "'Chiffre d'affaires'"), ("Chiffre d'affaires", "'Chiffre d''affaires'"), ("Chiffre d’affaires", "'Chiffre d'affaires'"),
    ("Recettes / Dépenses", "'Recettes / Dépenses'"), ("Prévisionnel mensuel détaillé de l'atelier 2027", "'Prévisionnel mensuel détaillé de l''atelier 2027'"),
    ("\U0001f4ca Ventes", "Ventes"), ("1. Ventes", "'1. Ventes'"), ("Onglet 1 : Ventes", "Ventes")])
def test_l_apostrophe_la_barre_et_le_titre_trop_long(tmp_path, titre, cite):
    """« 'Chiffre d'affaires'!B4 », l'apostrophe non doublée : le fichier s'annonçait créé et ne s'ouvrait pas."""
    wb = _wb(tmp_path, VENTES.format(titre=titre, cite=cite))
    assert verifier_classeur(wb) == [] and valeurs_des_formules(wb)["Bilan", 4, 2] == 600


def test_un_onglet_inconnu_se_dit_toujours(tmp_path):
    assert "n'existent pas" in verifier_classeur(_wb(tmp_path, VENTES.format(titre="Ventes", cite="Achats")))[0]


@pytest.mark.parametrize(("cite", "montant"), [("Lot 12", 900), ("lot 1.2", 240), ("LOT 1-2", 160), ("Lot12", None)])
def test_trois_lots_aux_noms_voisins_nechangent_pas_leurs_prix(tmp_path, cite, montant):
    contenu = "".join(
        f"## {lot}\n| Poste | Prix |\n|---|---|\n| Pose | {prix} |\n\n"
        for lot, prix in [("Lot 12", 900), ("Lot 1.2", 240), ("Lot 1-2", 160)]
    )
    wb = _wb(tmp_path, contenu + f"## Bilan\n| Poste | Montant |\n|---|---|\n| Pose | ='{cite}'!B2 |")
    if montant is None:
        assert "n'existent pas" in verifier_classeur(wb)[0]
    else:
        assert verifier_classeur(wb) == []
        assert valeurs_des_formules(wb)["Bilan", 4, 2] == montant


def test_deux_annees_en_titre_ne_sont_pas_des_montants(tmp_path):
    """« Mois | 2025 | 2026 » : le total de l'année était refusé après l'accord, « oublie la ligne 3 (« Mois ») »."""
    wb = _wb(tmp_path, "| Mois | 2025 | 2026 | Évolution |\n|---|---|---|---|\n| Mai | 100 | 120 | =(C2-B2)/B2 |\n| Juin | 80 | 60 | =(C3-B3)/B3 |\n| Total | =SUM(B2:B3) | =SUM(C2:C3) | =(C4-B4)/B4 |")
    assert verifier_classeur(wb) == [] and valeurs_des_formules(wb)["Données", 6, 2] == 180
