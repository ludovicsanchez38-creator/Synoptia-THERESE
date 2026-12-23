"""0.93 (Plateau, passe 9) : « DOMAINE SAUVIRE » en lettres de cinq centimètres, sur l'affiche du Domaine Sauvaire. Données inventées."""
import pytest
from app.services.noms_ecorches import document_a_revoir
from app.services.user_profile import UserProfile

DEMANDE = "Prépare-moi une feuille que je scotche à la porte : c'est fermé, mets mon mail"


@pytest.fixture(autouse=True)
def profil(monkeypatch):
    monkeypatch.setattr("app.services.user_profile._cached_profile", UserProfile(name="Apolline Sauvaire", company="Domaine Sauvaire", email="apolline@domaine-sauvaire.test"))


def test_le_nom_de_l_entreprise_ecorche_repart_au_modele():
    motif = document_a_revoir(DEMANDE, "Fermeture du caveau", "# DOMAINE SAUVIRE\n\n## FERMÉ\n\napolline@domaine-sauvaire.test")
    assert motif is not None and "« Sauvaire »" in motif and "« SAUVIRE »" in motif


@pytest.mark.parametrize("contenu", [
    "# DOMAINE SAUVAIRE\n\n## FERMÉ", "Entre le Domaine Sauvaire et M. Sauvage", "# Fermé pour les fêtes\n\napolline@domaine-sauvaire.test", "Contrat pour Mme Apollon"])
def test_un_nom_juste_absent_ou_voisin_passe(contenu):
    assert document_a_revoir(DEMANDE, "Affiche", contenu) is None


def test_sans_profil_rien_ne_se_compare(monkeypatch):
    monkeypatch.setattr("app.services.user_profile._cached_profile", None)
    assert document_a_revoir(DEMANDE, "Affiche", "# DOMAINE SAUVIRE") is None
