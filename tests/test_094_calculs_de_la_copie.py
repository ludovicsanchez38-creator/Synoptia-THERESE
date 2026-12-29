"""Le résultat de la relecture du fichier arrive sur la carte et au modèle."""
from app.services.retouche.annonce import a_revoir, avis_des_montants
from app.services.retouche.commun import Bilan


def test_relecture_et_avis_avant_l_accord():
    bilan = Bilan(modifies=[("70 €", "90 €")])
    bilan.erreurs_de_calcul = ["Le cumul indique 100, ses lignes font 120"]
    for retour in (a_revoir([], bilan, "série.docx"), avis_des_montants([], bilan)):
        assert "100" in retour and "120" in retour
