"""0.93 (Plateau, passe 9) : « mets-les d'une couleur qui se remarque » recolorait l'en-tête, pas les trois lignes. Vu à la mesure d'arrivée, corrigé après. Données inventées."""
import json
from datetime import datetime
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import poser_la_retouche
from app.services.skills.demande_de_document import poser_la_demande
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


async def test_d_une_couleur_qui_se_remarque_vise_trois_lignes(db_session, salon):
    message = "J'aimerais voir les gens qui me doivent leurs bouteilles, tu peux me les mettre d'une couleur qui se remarque, du rouge ?"
    await _joint(db_session, salon, message)
    contenu = "| Client | Montant TTC | Réglé |\n| --- | --- | --- |\n| Mme Caire | 103,68 | oui |\n| M. Dol | 207,36 | non |\n| M. Imbert | 144 | non |"
    arguments = {"format": "xlsx", "content": contenu, "reprise": "corriger", "style": "Surligne en rouge les lignes de « M. Dol » et « M. Imbert » : fond rouge clair et texte rouge foncé."}
    poser_la_demande(arguments, [message])
    await poser_la_retouche(arguments, db_session, "fil", message)
    assert "mis en valeur" in arguments["_retouche_ecran"]["bilan"] or "aspects" in arguments["_retouche_ecran"], arguments["_retouche_ecran"]
    assert "couleurs passées" not in arguments["_retouche_ecran"]["bilan"]
