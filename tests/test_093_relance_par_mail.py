"""0.93 (Plateau, passe 11) : « fromagerie Coste, rappel facture » notait une tâche au lieu de la relance ; une absence s'annonçait à tous les clients sans que
l'agenda soit lu. Deux consignes, que l'analyse d'un dossier ne paie pas."""
from app.services.tool_capabilities import capacites_outils

OUTILS = ["send_email", "read_emails", "list_calendar_events", "programmer", "create_task"]


def test_un_rappel_de_facture_est_un_mail_et_une_absence_se_lit_dans_l_agenda():
    dit = capacites_outils(OUTILS)
    assert "rappel facture" in dit and "ni tâche ni rappel" in dit and "avant d'annoncer une absence à ses clients" in dit


def test_ni_sans_messagerie_ni_dans_un_dossier():
    assert "rappel facture" not in capacites_outils(["create_task"]) and "rappel facture" not in capacites_outils(OUTILS, dossier=True)
