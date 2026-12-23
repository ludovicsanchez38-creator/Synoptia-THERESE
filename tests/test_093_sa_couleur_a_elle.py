"""0.93 (Plateau, passe 11) : « ouh la non remé mon ver », après un essai en orange. Son papier est vert : elle retrouve le sien, pas un vert de catalogue."""
import pytest
from app.services.file_parser import extract_text
from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.couleurs import meme_teinte
from app.services.retouche.geste import CLE_D_AVANT

from tests.test_093_la_couleur_d_apres import ORANGE, VERT, _copie, _fil, _ordre


@pytest.fixture
def ordre(tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    return _ordre(tmp_path)  # Ses titres sont orange.


def test_une_teinte_se_reconnait_a_travers_ses_nuances():
    assert meme_teinte("2F5D3A", VERT) and meme_teinte(ORANGE, "D9680F") and not meme_teinte("684E3A", VERT) and not meme_teinte("6B7280", "3B6C94")


async def _rejouer(session, source, dit, couleur):
    copie, fait = _copie(source, "ordre_essai.docx")
    await _fil(session, source, ("assistant", "Voilà", fait), ("user", dit, {}))
    arguments = {"format": "docx", "content": extract_text(copie), "_style_demande": {"accents": [couleur]}, "_demande_comprise": {"couleur": "couleur", "reprise": "corriger"}}
    await poser_la_retouche(arguments, session, "fil", dit)
    return arguments


async def test_redemander_sa_couleur_rend_son_fichier(db_session, ordre):
    arguments = await _rejouer(db_session, ordre, "ah non, remets-le en orange", "D9680F")
    assert arguments[CLE_RETOUCHE]["chemin"] == str(ordre) and arguments[CLE_RETOUCHE][CLE_D_AVANT] == "ses couleurs d'origine"


async def test_une_autre_couleur_reste_une_autre_couleur(db_session, ordre):
    arguments = await _rejouer(db_session, ordre, "mets-le plutôt en bleu", "1F5FBF")
    assert CLE_D_AVANT not in arguments[CLE_RETOUCHE] and "bleu" in arguments["_retouche_ecran"]["bilan"]
