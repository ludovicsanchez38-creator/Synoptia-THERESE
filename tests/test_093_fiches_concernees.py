"""0.93 (décision de Ludo du 22/12) : une fiche mémoire n'accompagne un message que si elle le concerne.

Au bout de deux heures, le numéro d'une cliente et un tarif partaient avec chaque message, et
s'affichaient sous chaque réponse. Données inventées, reprises des fiches qu'une journée laisse.
"""
import pytest
from app.models.entities import Contact, Project
from app.services import memory_cards as service

FICHES = {
    "mercredi": ("preference", "ada fictive", "Disponibilité du mercredi", "Je ne travaille jamais le mercredi après-midi.", None),
    "surnom": ("preference", "appellation", "Surnom", "Je veux que tu m'appelles Dada", None),
    "tarif": ("preference", "tarif horaire", "Tarif horaire d'Ada", "Mon tarif horaire est de 50 € HT.", None),
    "vacances": ("fait", "ada fictive", "Vacances du 1er au 15 août", "Je pars en vacances du 1er au 15 août", None),
    "matin": ("preference", "mme delorme", "Rendez-vous de Mme Delorme", "Mme Delorme préfère les rendez-vous le matin", None),
    "numero": ("correction", "martine delorme", "Changement de numéro", "Le numéro de Mme Delorme a changé, c'est le 06 00 88 77 66", "delorme"),
    "stage": ("fait", "lucas petit", "Stage du 2 mars", "Stage du 2 mars, six semaines", "petit"),
}
TOUJOURS = {"surnom"}


@pytest.fixture
async def journee(db_session):
    contacts = {"delorme": Contact(first_name="Martine", last_name="Delorme", company="Fleurs du Cours"),
                "petit": Contact(first_name="Lucas", last_name="Petit")}
    db_session.add_all(contacts.values())
    await db_session.commit()
    noms = {}
    for nom, (genre, sujet, titre, contenu, client) in FICHES.items():
        fiche = await service.ecrire({"kind": genre, "subject": sujet, "title": titre, "content": contenu,
                                      **({"contact_id": contacts[client].id} if client else {})})
        noms[fiche["id"]] = nom
    return noms, contacts


async def _parties(journee, requete, *suite, scope="global", scope_id=None):
    return {journee[0][f["id"]] for f in await service.lire_pour_chat(requete, scope, scope_id, None, *suite)}


@pytest.mark.parametrize(("demande", "en_plus"), [
    ("Quel temps de séchage pour cette peinture ?", set()),
    ("Résume ce contrat en trois points", set()),
    ("Rédige 2 lignes pour remercier l'équipe", set()),
    ("Prépare un petit mot d'excuse", set()),
    ("Rappelle-moi le numéro de Mme Delorme", {"numero", "matin"}),
    # 0.94 : « Mme Delorme préfère les rendez-vous le matin » n'est liée à aucune fiche client, mais c'est la fleuriste.
    ("Propose un créneau aux Fleurs du Cours", {"numero", "matin", "vacances", "mercredi"}),
    ("Fais une attestation pour M. Petit", {"stage"}),
    ("Qui est en stage en mars ?", {"stage", "vacances"}),
    ("Fais un devis de trois heures pour Paul Rossi", {"tarif"}),
    ("Combien je facture une demi-journée ?", {"tarif"}),
    ("Est-ce que je suis libre en août ?", {"vacances", "mercredi"}),
    ("Cale une visite chez Paul Rossi", {"vacances", "mercredi"}),
    ("Fais le bilan du chiffre d'affaires par mois", {"tarif"}),
])
async def test_seules_les_fiches_concernees_partent(journee, demande, en_plus):
    parties = await _parties(journee, demande)
    assert parties >= TOUJOURS, "ce qui dit comment répondre vaut pour chaque message"
    if demande.startswith("Qui est en stage"):
        assert "stage" in parties and "numero" not in parties
    else:
        assert parties - TOUJOURS == en_plus


async def test_envoie_lui_trouve_sa_personne_dans_la_reponse_precedente(journee):
    precedente = "Mme Delorme attend ta réponse depuis mardi."
    assert "numero" in await _parties(journee, "Donne-moi son numéro", precedente)
    assert "numero" not in await _parties(journee, "Merci, c'est parfait", precedente)


async def test_la_fiche_du_contact_que_l_outil_vient_de_lire(journee):
    client = journee[1]["delorme"].id
    assert "numero" in await _parties(journee, "Écris à la fleuriste", "", f'{{"contacts": [{{"id": "{client}"}}]}}')


async def test_dans_le_projet_d_un_client_ses_fiches_sont_toujours_la(db_session, journee):
    projet = Project(name="Vitrine", contact_id=journee[1]["delorme"].id)
    db_session.add(projet)
    await db_session.commit()
    parties = await _parties(journee, "Où en est-on ?", scope="project", scope_id=projet.id)
    assert "numero" in parties and "stage" not in parties


async def test_une_fiche_ecrite_par_ce_message_le_concerne(db_session, journee):
    from app.models.entities import Conversation, Message

    fil = Conversation(title="Fil")
    db_session.add(fil)
    await db_session.commit()
    message = Message(conversation_id=fil.id, role="user", content="Elle préfère le chèque")
    db_session.add(message)
    await db_session.commit()
    fiche = await service.ecrire({"kind": "fait", "subject": "règlement", "title": "Chèque", "content": "Elle préfère le chèque",
                                  "contact_id": journee[1]["delorme"].id, "conversation_id": fil.id, "message_id": message.id})
    lues = {f["id"] for f in await service.lire_pour_chat("C'est noté ?", "global", None, fil.id, "", "", message.id)}
    assert fiche["id"] in lues
