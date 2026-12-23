"""0.93 (Plateau, passe 9) : « mets mon mail » sortait en « ........ » : l'adresse du profil n'arrivait pas au modèle."""
from app.services.user_profile import UserProfile


def test_l_adresse_du_profil_est_donnee_au_modele():
    dit = UserProfile(name="Anne Vidal", company="Domaine des Tilleuls", email="anne@tilleuls.test").format_for_llm()
    assert "e-mail anne@tilleuls.test" in dit and "à reprendre telle quelle" in dit


def test_sans_adresse_rien_n_est_promis():
    assert "e-mail" not in UserProfile(name="Anne Vidal", siret="12345678900011").format_for_llm()
