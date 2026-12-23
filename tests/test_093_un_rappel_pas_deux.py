"""0.93 (Plateau, passe 10) : « lundi 8h15 », puis « non 9h15 » : deux rappels. Vu à la mesure, corrigé après. Données inventées."""
from datetime import UTC, date, datetime, timedelta

from app.models.entities import Programmation
from app.services.programmations import rappel_deja_pose


async def test_non_9_h_15_ne_pose_pas_un_second_rappel(db_session):
    """« Lundi 8 h 15 », puis « non 9 h 15 » : les deux rappels sonnaient."""
    lundi = (date.today() + timedelta(days=5)).isoformat()
    db_session.add(Programmation(genre="rappel", texte="Commander l’émail blanc", heure="08:15", le=lundi, derniere_echeance="2026-01-01T00:00"))
    db_session.add(Programmation(genre="rappel", texte="Appeler la banque", heure="10:00", le=lundi, derniere_echeance="2026-01-01T00:00", created_at=datetime.now(UTC) - timedelta(days=2)))
    await db_session.commit()
    note = await rappel_deja_pose(db_session, {"type": "rappel", "date": lundi, "heure": "09:15", "texte": "Commander l'émail blanc"})
    assert note is not None and "8 h 15" in note.replace("\u00a0", " ") and "modifier_ou_annuler" in note
    for autre in ({"type": "rappel", "texte": "Commander des étiquettes"}, {"type": "rappel", "texte": "Appeler la banque"}, {"type": "point"}):
        assert await rappel_deja_pose(db_session, {"date": lundi, "heure": "09:15", **autre}) is None
