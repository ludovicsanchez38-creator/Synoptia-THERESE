"""0.92, seconde vague de personas (défaut N-03) : des formules vers des
onglets devinés, refusées trois fois sans que le modèle apprenne les vrais
noms.

Constat (Kimi) : un onglet par relevé, et une synthèse
« =SUM('magasin-01'!B4:B33) ». Le générateur nomme les onglets d'après le
titre de chaque tableau ; le modèle ne connaît pas ces noms et en devine
d'autres (« magasin-01 », puis « Magasin 01 », puis « magasin_01 »). Le
refus disait « donne #REF! (référence hors du classeur) », trente fois,
sans jamais donner les onglets présents.

Le refus reste un refus : le classeur n'est pas créé. Seule la phrase
change, pour donner au modèle les noms exacts.

Données inventées.
"""
from app.services.skills.formules_tableur import verifier_classeur
from openpyxl import Workbook


def _classeur(tmp_path, cible: str):
    classeur = Workbook()
    synthese = classeur.active
    synthese.title = "Synthèse"
    synthese.append(["Magasin", "Total"])
    for i in range(1, 4):
        feuille = classeur.create_sheet(f"Relevé magasin {i:02d}")
        feuille.append(["Jour", "Ventes"])
        for jour in range(1, 6):
            feuille.append([jour, 100 * i + jour])
        synthese.append([f"Magasin {i:02d}", f"=SUM('{cible.format(i=i)}'!B2:B6)"])
    chemin = tmp_path / "essai.xlsx"
    classeur.save(chemin)
    return chemin


def test_un_onglet_devine_est_refuse_avec_les_vrais_noms(tmp_path):
    erreurs = verifier_classeur(_classeur(tmp_path, "magasin-{i:02d}"))
    assert erreurs, "le refus reste un refus"
    texte = " ".join(erreurs)
    assert "« magasin-01 »" in texte
    for nom in ("Relevé magasin 01", "Relevé magasin 02", "Relevé magasin 03", "Synthèse"):
        assert f"« {nom} »" in texte
    # Une phrase pour toutes les formules en cause, pas trois #REF! bruts.
    assert "référence hors du classeur" not in texte
    assert len(erreurs) == 1


def test_les_bons_noms_passent(tmp_path):
    assert verifier_classeur(_classeur(tmp_path, "Relevé magasin {i:02d}")) == []
