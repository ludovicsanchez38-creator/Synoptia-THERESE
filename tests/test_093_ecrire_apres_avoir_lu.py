"""0.93, Plateau (passe 5) : « Écris à la mairie pour avoir le cahier des charges » demandait de quelle
consultation il s'agissait, alors que le message de la mairie, reçu l'avant-veille, le disait."""
from app.services.tool_capabilities import capacites_outils


def test_la_consigne_du_mail_renvoie_a_la_boite():
    dites = capacites_outils(["send_email", "read_emails"])
    assert "lis d'abord le dernier message de cette personne" in dites and "pas un texte à recopier" in dites


def test_sans_lecture_de_la_boite_rien_n_est_promis():
    dites = capacites_outils(["send_email"])
    assert "dernier message" not in dites and "send_email" in dites
