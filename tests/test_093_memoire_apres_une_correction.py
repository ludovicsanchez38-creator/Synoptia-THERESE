"""0.93 : une seule correction retenue fermait la mémoire.

Après « le numéro de Mme Delorme a changé », « souviens-toi que mon tarif horaire est de 48 € » était
refusé, et toute autre fiche avec : la protection ne comparait que les dossiers et les contacts. Elle
vise maintenant ce qu'elle protège, une fiche qui contredirait la correction. Données inventées."""
import pytest
from app.models.entities import Contact, Conversation, Message
from app.services import memory_cards as service


async def dire(db_session, message, **fiche):
    fil = Conversation(title="Mémoire")
    db_session.add(fil)
    await db_session.commit()
    source = Message(conversation_id=fil.id, role="user", content=message)
    db_session.add(source)
    await db_session.commit()
    return await service.ecrire({"kind": "fait", "title": "Note"} | fiche if "id" not in fiche else fiche, automatique=True,
                                scope="global", scope_id=None, conversation_id=fil.id, message_id=source.id)


@pytest.fixture
async def delorme(db_session):
    contact = Contact(first_name="Martine", last_name="Delorme", phone="06 00 22 33 44")
    db_session.add(contact)
    await db_session.commit()
    fiche = await dire(db_session, "Le numéro de Mme Delorme a changé, c'est le 06 99 88 77 66", kind="correction", subject="Martine Delorme",
                       title="Changement de numéro de Mme Delorme", content="Le numéro de Mme Delorme est le 06 99 88 77 66", contact_id=contact.id)
    assert fiche["protected"]
    return contact.id


@pytest.mark.parametrize("message,sujet,titre,contenu", [
    ("Souviens-toi que mon tarif horaire est de 48 € HT", "tarif horaire", "Tarif horaire", "Mon tarif horaire est de 48 € HT"),
    ("Retiens que je commande chez Négoce Sud le lundi", "commandes", "Commandes", "Je commande chez Négoce Sud le lundi"),
])
async def test_une_fiche_sans_rapport_s_enregistre(db_session, delorme, message, sujet, titre, contenu):
    assert (await dire(db_session, message, subject=sujet, title=titre, content=contenu))["receipt"]["operation"] == "creation"


async def test_un_autre_fait_sur_la_meme_cliente_s_enregistre(db_session, delorme):
    fiche = await dire(db_session, "Retiens que Mme Delorme préfère les rendez-vous le matin", subject="Martine Delorme",
                       title="Rendez-vous le matin", content="Mme Delorme préfère les rendez-vous le matin", contact_id=delorme)
    assert fiche["receipt"]["operation"] == "creation"


async def test_une_fiche_qui_contredit_la_correction_reste_refusee(db_session, delorme):
    with pytest.raises(service.RefusMemoire, match="protégée par ta correction"):
        await dire(db_session, "Le numéro de Mme Delorme est le 06 00 22 33 44", subject="téléphone", title="Numéro",
                   content="Le numéro de Mme Delorme est le 06 00 22 33 44", contact_id=delorme)


async def test_la_personne_corrige_autant_de_fois_qu_elle_veut(db_session):
    fiche = await dire(db_session, "Souviens-toi que mon tarif horaire est de 48 € HT", subject="tarif horaire", title="Tarif horaire",
                       content="Mon tarif horaire est de 48 € HT")
    for version, prix in ((1, 52), (2, 55)):
        fiche = await dire(db_session, f"Finalement c'est {prix} €", id=fiche["id"], version=version,
                           content=f"Mon tarif horaire est de {prix} € HT")
    assert "55 €" in fiche["content"] and fiche["protected"] and fiche["version"] == 3


async def test_une_demande_en_passant_ne_touche_pas_a_la_correction(db_session):
    fiche = await dire(db_session, "En fait, retiens que je veux des listes", subject="rédaction", title="Rédaction", content="Je veux des listes")
    assert fiche["protected"]
    with pytest.raises(service.RefusMemoire, match="protégée"):
        await dire(db_session, "Écris ce mail en phrases courtes", id=fiche["id"], version=1, content="Phrases courtes")


async def test_deux_fiches_sur_soi_ne_se_genent_pas(db_session, monkeypatch):
    """Le modèle donne ton nom pour sujet à tout ce qui te concerne."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    monkeypatch.setattr("app.services.user_profile.get_user_profile", AsyncMock(return_value=SimpleNamespace(name="Julien Morel", company="Morel Électricité")))
    await dire(db_session, "En fait mon tarif horaire est de 50 € HT", subject="Julien Morel", title="Tarif horaire", content="Mon tarif horaire est de 50 € HT")
    fiche = await dire(db_session, "Je voudrais des réponses courtes", kind="preference", subject="Julien Morel", title="Réponses courtes",
                       content="Je voudrais des réponses courtes")
    assert fiche["receipt"]["operation"] == "creation"
