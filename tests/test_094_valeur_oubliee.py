"""Une mise en couleur ne donne aucun droit de vider le classeur."""

import pytest
from app.services.retouche.commun import permis
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook


def test_un_recit_sans_champ_de_retrait():
    assert not permis("Si je vire aujourd’hui, je dois combien ?").retrait
    assert not permis("On a vidé les fonds de rouleaux").vide


def test_le_prix_oublie_reste_dans_la_copie(tmp_path):
    _verifier(tmp_path, "On a vidé les fonds de rouleaux un week-end, mets les retards en rouge.")


def _verifier(tmp_path, message):
    w = Workbook()
    w.active.append(["Équipe", "Prix", "Réglé"])
    w.active.append(["Lilas", 17, "non"])
    w.active.append(["Glycine", 31, "oui"])
    chemin = tmp_path / "sortie.xlsx"
    w.save(chemin)
    sortie = tmp_path / "copie.xlsx"
    texte = "| Équipe | Prix | Réglé |\n| --- | --- | --- |\n| Lilas | | non |\n| Glycine | 31 | oui |"
    mot = {"texte": "Réglé : non", "colonne": "Réglé", "critere": "non", "couleur": "C2282D"}
    bilan = retoucher("xlsx", chemin, texte, sortie, message=message, passages=[mot],
                      comprise={"reprise": "corriger", "a_colorer": [{"colonne": "Réglé", "valeur": "non", "couleur": "rouge"}]})
    assert load_workbook(sortie).active["B2"].value == 17
    assert not bilan.retires and bilan.aspects == ["Lilas"]


@pytest.mark.parametrize("champs", [{"reprise": "corriger"}, {"a_colorer": [{"texte": "Lilas", "couleur": "rouge"}]}])
def test_un_champ_rempli_ne_se_contredit_pas(champs):
    p = permis("Vide la colonne Prix, vire la ligne Lilas, sans le prix, au lieu de 17 €", comprise=champs)
    assert not p.vide and not p.retrait and not p.retire("Lilas") and not p.sans("Prix") and not p.remplace("17 €")


def test_une_reprise_explicite_reste_possible():
    assert permis("", comprise={"reprise": "vider"}).vide
    p = permis("", comprise={"reprise": "corriger", "a_retirer": ["Lilas | 17 | non"]})
    assert p.retire("Lilas | 17 | non")
    assert not p.retire("Glycine | 31 | oui")


@pytest.mark.parametrize("recit", [
    "On vide les rayons en juin. En rouge les retards de paiement.",
    "Ils retirent leurs colis demain, je vire le prix du transport. Marque les impayés.",
    "Les articles sans le prix sur l'étiquette se vendent mieux. Colore les dettes.",
])
def test_la_couleur_ne_permet_pas_de_retrait(tmp_path, recit):
    _verifier(tmp_path, recit)
