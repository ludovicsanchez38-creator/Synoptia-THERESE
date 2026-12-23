"""0.93 (Plateau, passe 11) : prié de relire à voix haute, le modèle lisait encore « des gâteaux » dans « dé goché ». Il écrit sa lecture dans un champ, le
moteur compare les sons, et l'appel lui revient une fois quand un mot de la personne n'y a pas d'écho."""
import pytest
from app.services.oreille import (
    CLE_LECTURE,
    MARQUE_LECTURE,
    avec_la_lecture,
    lecture_a_revoir,
    mots_mal_lus,
)

OUTILS = [{"type": "function", "function": {"name": n, "parameters": {"type": "object", "properties": {"body": {"type": "string"}}, "required": ["body"]}}} for n in ("send_email", "read_emails")]


@pytest.mark.parametrize(("dit", "lu", "attendu"), [
    ("plu cour stp et demande si ya dé goché", "Plus court, stp, et demande s'il y a des gâteaux.", ["goché"]),
    ("demande si ya dé goché", "Demande s'il y a des gosses", ["goché"]),
    ("rapel moi de relancé la mairie pour lé zorère", "Rappelle-moi de relancer la mairie pour les arrêtés", ["zorère"]),
    ("fé moi 5 diapo gré daubagne trois game", "Fais-moi 5 diapos sur un hôtel d'Aubagne, trois gammes", ["gré"]),
    ("on lav lé zoutis", "On lave les autres", ["zoutis"]),
])
def test_un_mot_sans_echo_est_nomme(dit, lu, attendu):
    assert mots_mal_lus(dit, lu) == attendu
    assert (refus := lecture_a_revoir(dit, lu)) and refus.startswith(MARQUE_LECTURE) and f"« {attendu[0]} »" in refus


@pytest.mark.parametrize(("dit", "lu"), [
    ("plu cour stp et demande si ya dé goché", "Plus court, s'il te plaît, et demande s'il y a des gauchers."),
    ("rapel moi de relancé la mairie pour lé zorère", "Rappelle-moi de relancer la mairie pour les horaires"),
    ("jé un hotel a voir fé moi 5 diapo gré daubagne trois game tourné main", "J'ai un hôtel à voir, fais-moi 5 diapos : grès d'Aubagne, trois gammes, tourné main"),
    ("c bon jé eu lémailleur", "C'est bon, j'ai eu l'émailleur"), ("jé zapé la teyere 78 euro é met lé non dé piece en bleu", "J'ai zappé la théière, 78 euros, et mets les noms des pièces en bleu"),
    ("demande a la mediatek ya konbien denfan", "Demande à la médiathèque combien il y a d'enfants"), ("met en rouje ceu ki on pa payé", "Mets en rouge ceux qui n'ont pas payé"),
    ("lé kess de bol on été enpailé, ke el fasse gafe o fon dé kess", "Les caisses de bols ont été empaillées, qu'elle fasse gaffe au fond des caisses"),
    ("theodore brun sé plu le meme numero c 0600509906", "Théodore Brun, ce n'est plus le même numéro, c'est 0600509906"),
])
def test_une_lecture_juste_ne_retient_rien(dit, lu):
    assert mots_mal_lus(dit, lu) == [] and lecture_a_revoir(dit, lu) is None


def test_le_champ_ne_s_ajoute_qu_a_un_message_ecrit_au_son():
    assert avec_la_lecture(OUTILS, "Demande s'il y a des gauchers") is OUTILS
    mail, lecture = avec_la_lecture(OUTILS, "demande si ya dé goché")
    assert list(mail["function"]["parameters"]["properties"]) == [CLE_LECTURE, "body"] and mail["function"]["parameters"]["required"] == [CLE_LECTURE, "body"]
    assert lecture is OUTILS[1] and CLE_LECTURE not in OUTILS[0]["function"]["parameters"]["properties"]


def test_un_resume_ou_un_champ_vide_ne_bloque_pas():
    assert lecture_a_revoir("di lui ke cé bon pour mardi, porté lé gan é le kask, ranjé lé zoutis", "Confirme") is None
    assert lecture_a_revoir("ya dé goché", None) is None and lecture_a_revoir("ya dé goché", "") is None
