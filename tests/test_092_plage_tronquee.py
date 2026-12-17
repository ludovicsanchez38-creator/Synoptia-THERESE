"""0.92, rejeu de D-04 sur la seconde passe : un résumé mensuel qui oublie
la dernière séance.

Constat (Kimi, rejeu provoqué) : feuille « Cours » de 64 séances (lignes 4
à 67), résumé mensuel en AVERAGEIFS, MAXIFS, MINIFS et LOOKUP sur
Cours!$B$4:$B$66. La dernière séance est hors de toutes les plages : le
plus haut et le dernier cours de décembre sont faux, sans aucune valeur
d'erreur à l'ouverture. Le contrôle n'y voyait rien : plage_decalee ne
regarde que les sommes d'une colonne de la même feuille.

Une plage qui commence en tête d'une série et ne s'arrête qu'une ligne
avant sa fin, dans une formule à critères, est refusée. Une plage qui
couvre la série, ou qui s'arrête au milieu (un mois voulu), passe.

Données inventées.
"""
from datetime import date, timedelta

from app.services.skills.formules_tableur import verifier_classeur
from openpyxl import Workbook

MOYENNE = '=AVERAGEIFS(Cours!$B$4:$B${fin},Cours!$A$4:$A${fin},">="&A4,Cours!$A$4:$A${fin},"<"&EDATE(A4,1))'
DERNIER = "=LOOKUP(2,1/((Cours!$A$4:$A${fin}>=A4)*(Cours!$A$4:$A${fin}<EDATE(A4,1))),Cours!$B$4:$B${fin})"


def _classeur(tmp_path, fin: int, formule: str = MOYENNE):
    classeur = Workbook()
    cours = classeur.active
    cours.title = "Cours"
    cours["A1"] = "Cours"
    cours.append([])
    cours.append(["Date", "Clôture"])
    jour = date(2026, 11, 2)
    for i in range(30):  # lignes 4 à 33
        cours.append([jour, 40 + i / 10])
        jour += timedelta(days=1)
    resume = classeur.create_sheet("Résumé mensuel")
    resume.append(["Mois", "Valeur"])
    resume.append([date(2026, 11, 1), formule.format(fin=fin)])
    chemin = tmp_path / "essai.xlsx"
    classeur.save(chemin)
    return chemin


def test_la_derniere_ligne_oubliee_est_refusee(tmp_path):
    erreurs = verifier_classeur(_classeur(tmp_path, 32))
    assert erreurs
    assert "A33" in erreurs[0] or "B33" in erreurs[0]
    assert "dernière ligne" in erreurs[0]


def test_le_dernier_cours_par_lookup_aussi(tmp_path):
    erreurs = verifier_classeur(_classeur(tmp_path, 32, DERNIER))
    assert erreurs and "dernière ligne" in erreurs[0]


def test_la_serie_entiere_passe(tmp_path):
    assert verifier_classeur(_classeur(tmp_path, 33)) == []


def test_une_plage_qui_s_arrete_au_milieu_passe(tmp_path):
    assert verifier_classeur(_classeur(tmp_path, 18)) == []
