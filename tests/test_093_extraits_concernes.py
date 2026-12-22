"""0.93 (Plateau, passe 8) : « Bloque-moi jeudi », dans une conversation neuve : « Informations tirées de salon-clients.csv ». Données inventées."""
import pytest
from app.models.entities import Contact
from app.routers import chat
from app.services import origines_documentaires as od
from app.services.fiches_concernees import extrait_concerne

CLIENTS = "Prénom;Nom;Société;Mail\nÉlodie;Garnier;Bar des Halles;elodie@exemple.test"


@pytest.mark.parametrize("ordre", ["Bloque-moi jeudi 7 janvier de 14 h à 16 h pour l'inventaire du chai", "Rappelle-moi lundi de commander les bouchons", "Tu peux me bloquer jeudi ?", "bonjour"])
def test_un_ordre_sans_rapport_n_emporte_pas_le_fichier(ordre):
    assert not extrait_concerne(ordre, CLIENTS, "salon-clients.csv", 0.62)


@pytest.mark.parametrize("demande", ["Écris à Élodie Garnier", "Ajoute les personnes du Bar des Halles", "Qu'est-ce que je dois payer ?", "Crée une tâche d'après ce document", "Reprends le salon"])
def test_un_rapport_ou_une_question_le_garde(demande):
    assert extrait_concerne(demande, CLIENTS, "salon-clients.csv", 0.62)


def test_une_vraie_ressemblance_suffit():
    assert extrait_concerne("Rappelle-moi lundi", CLIENTS, "salon-clients.csv", 0.8)


async def test_la_conversation_neuve_reste_sans_document(db_session, monkeypatch):
    class Index:
        async def async_search(self, **_):
            return [{"type": "file", "entity_id": "f1", "text": CLIENTS, "score": 0.6, "metadata": {"name": "salon-clients.csv", "chunk_index": 0, "total_chunks": 1}}]

    monkeypatch.setattr(chat, "get_qdrant_service", Index)
    od.masquer(False)
    await chat._get_memory_context("Bloque-moi jeudi de 14 h à 16 h pour l'inventaire", session=db_session, inclure_fichiers=True)
    assert await od.documents_du_fil(db_session, None) == []


@pytest.mark.parametrize(("ordre", "suivie"), [("Bloque-moi vendredi de 9 h à 11 h pour ranger la réserve", False), ("Rappelle-moi vendredi d'appeler Élodie Garnier", True)])
async def test_la_fiche_nee_d_un_tableau_suit_la_meme_regle(db_session, monkeypatch, ordre, suivie):
    fiche = Contact(first_name="Élodie", last_name="Garnier")
    db_session.add(fiche)
    await db_session.commit()

    class Index:
        async def async_search(self, **_):
            return [{"type": "contact", "entity_id": fiche.id, "text": "Contact: Élodie Garnier", "score": 0.6, "metadata": {"name": "Élodie Garnier"}}]

    async def nee_d_un_tableau(session, genre, ids):
        return set(ids) if genre == "contact" else set()

    monkeypatch.setattr(chat, "get_qdrant_service", Index)
    monkeypatch.setattr(od, "ids_documentaires", nee_d_un_tableau)
    contexte = await chat._get_memory_context(ordre, session=db_session, inclure_fichiers=True)
    assert ("Élodie Garnier" in (contexte or "")) is suivie
