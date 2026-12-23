"""0.93 (Plateau, passe 9) : « non payées, nb et montant » : 32 commandes pour 33, comptées à l'œil. Vu à la mesure d'arrivée, corrigé après. Données inventées."""
import json
from datetime import datetime
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.comptage_fichier import COMPTER, outils_de_comptage
from openpyxl import Workbook


@pytest.fixture
def salon(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    w = Workbook()
    for ligne in (["Client", "Montant TTC", "Réglé"], ["Mme Caire", 103.68, "oui"], ["M. Dol", 207.36, "non"], ["M. Imbert", 144, "non"]):
        w.active.append(ligne)
    from openpyxl.styles import Font, PatternFill

    for case in w.active[1]:
        case.fill, case.font = PatternFill("solid", fgColor="7B1E3A"), Font(color="FFFFFF", bold=True)
    w.save(tmp_path / "salon.xlsx")
    return tmp_path / "salon.xlsx"


async def _joint(session, chemin: Path, message: str) -> None:
    session.add(Conversation(id="fil", title="Salon"))
    session.add(Message(conversation_id="fil", role="user", content=message, created_at=datetime(2027, 1, 4, 9), extra_data=json.dumps({"attachments": [{"path": str(chemin)}]})))
    await session.commit()


@pytest.mark.parametrize(("message", "offert"), [
    ("non payées, nb et montant", True), ("ki na pa payé", True), ("fais ressortir ceux qui doivent", True), ("mets-le en vert", False), ("tout en vert svp", False)])
async def test_un_tableau_joint_suffit_pour_compter_sur_ses_lignes(db_session, salon, message, offert):
    """« Non payées, nb et montant » : 32 commandes pour 33, comptées à l'œil, faute de l'outil."""
    await _joint(db_session, salon, message)
    assert [o["function"]["name"] for o in await outils_de_comptage(db_session, "fil", [message])] == ([COMPTER] if offert else [])
