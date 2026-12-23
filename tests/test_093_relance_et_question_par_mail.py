"""0.93 (Plateau, passe 11) : « fromagerie Coste, rappel facture » notait une tâche au lieu de la relance ; « Volonne, nombre d'agents ? » partait en recherche
web alors que seule la mairie le sait. Deux consignes, que l'analyse d'un dossier ne paie pas."""
from app.services.tool_capabilities import capacites_outils

OUTILS = ["send_email", "read_emails", "list_calendar_events", "web_search", "programmer", "create_task"]


def test_une_relance_et_une_question_se_font_par_mail():
    dit = capacites_outils(OUTILS)
    assert "rappel facture" in dit and "ni tâche ni rappel" in dit and "plutôt qu'une recherche web" in dit
    assert "avant de demander ou d'annoncer une date" in dit


def test_ni_sans_messagerie_ni_dans_un_dossier():
    assert "rappel facture" not in capacites_outils(["web_search", "create_task"]) and "rappel facture" not in capacites_outils(OUTILS, dossier=True)
