"""0.93, Plateau (passe 3) : « … dans mes fiches [Fichiers... » servait de titre à la conversation."""
from app.models.entities import Conversation
from sqlmodel import select


async def test_le_titre_s_arrete_a_la_demande(client, db_session):
    for message in ("Ajoute ces clients\n\n[Fichiers joints: clients.xlsx]", "[Fichiers joints: clients.xlsx]"):
        await client.post("/api/chat/send", json={"message": message, "stream": False})
    titres = set((await db_session.execute(select(Conversation.title))).scalars().all())
    assert titres == {"Ajoute ces clients", "[Fichiers joints: clients.xlsx]"}
