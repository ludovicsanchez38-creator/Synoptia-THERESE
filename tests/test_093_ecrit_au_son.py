"""0.93 (Plateau, passe 11) : « demande si ya dé goché » devenait « si des gâteaux sont prévus », « gré daubagne » un hôtel à Aubagne, « met lé non en
violé » un seul nom en violet, « pour lé zorère » disparaissait d'un rappel. Le modèle est prié de relire à voix haute, seulement quand le message est
écrit au son."""
import pytest
from app.services.oreille import NOTE_AU_SON, note_de_lecture


@pytest.mark.parametrize("dit", [
    "plu cour stp et demande si ya dé goché", "met lé non en violé", "jé un hotel a voir fé moi 5 diapo", "le stage é fini", "di lui ke cé bon",
    "c koi la date limite", "rapel moi lundi 9h de relancé la mairie pour lé zorère", "konbien dinscription pa réglé", "Kan c prè di le moi",
])
def test_un_message_ecrit_au_son_demande_une_relecture(dit):
    assert note_de_lecture([dit]) == NOTE_AU_SON


@pytest.mark.parametrize("dit", [
    "Peux-tu répondre à Yvette que c'est d'accord pour mardi ?", "affiche fermé vitrine, réouverture 4 janvier", "Mon fils est né lundi, décale mes rendez-vous",
    "Un café et un thé pour la réunion", "J'ai été à Forcalquier, le client a été réglé", "qui me doit de l'argent", "devis kiosque", "",
    "Un dossier clé en main", "le kit et le kilo",
])
def test_un_message_bien_ecrit_ne_paie_pas_la_consigne(dit):
    assert note_de_lecture([dit]) == ""


def test_la_relecture_vaut_encore_au_message_suivant():
    assert note_de_lecture(["oui", "di lui ke cé bon"]) == NOTE_AU_SON and note_de_lecture([]) == ""
