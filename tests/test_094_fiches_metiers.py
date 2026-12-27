"""j-integration-001. Les mots des collectivités ne décrivent pas une personne."""

from uuid import uuid4

import pytest
from app.models.entities import Contact, Conversation, MemoryCard, Message, Project
from app.services.memory_card_security import message_refus, motif_sensible
from app.services.memory_card_tools import executer_outil
from sqlmodel import select


@pytest.mark.parametrize('texte', [
    'Réunion du syndicat mixte de la vallée. Le syndicat gère le réseau.',
    'Appeler le syndicat intercommunal des eaux.',
    'Visite au syndicat d’initiative de la commune.',
    'Coordonner les syndics de copropriété du centre.',
    "La station de traitement de l'eau appartient à la commune.",
    'Diagnostic du réseau de la commune demain.',
    'La politique de l’eau relève du bassin.',
    'smba-synthese-echanges-2026-12-24',
    'compte_rendu_travaux_20261224.pdf',
    '202612-bilan-distribution-eau.xlsx',
    'bilan-annuel-des-eaux-2024-02-29',
])
def test_lexique_de_la_commune(texte):
    assert motif_sensible(texte) is None
    assert message_refus(['Organisation', texte]) is None


@pytest.mark.parametrize(('texte', 'categorie'), [
    ('Paul est délégué syndical au syndicat mixte.', 'syndicale'),
    ('Paul est adhérent CGT au syndicat intercommunal.', 'syndicale'),
    ('Le syndicat mixte reçoit Paul. Il adhère au syndicat.', 'syndicale'),
    ('Le syndicat mixte reçoit le syndicat CGT.', 'syndicale'),
    ('Le syndicat se réunit demain.', 'syndicale'),
    ('Le syndic de copropriété est syndiqué.', 'syndicale'),
    ('Diagnostic du réseau puis diagnostic de Paul.', 'santé'),
    ("Station de traitement de l’eau. Paul suit un traitement.", 'santé'),
    ("La politique de l'eau et ses opinions politiques.", 'politique'),
    ('Station de traitement de l’eau BE68 5390 0754 7034', 'IBAN'),
    ('smba-synthese-echanges-2026-12-24 sk-factice1234567890', 'secret'),
    ('smba-synthese-echanges-2026-02-29', 'secret'),
    ('smba-synthese-echanges-202613', 'secret'),
    ('smba-synthese-echanges-1234-202612', 'secret'),
    ('abcdefghijklmnopqrstuvwx20261224', 'secret'),
    ('abcd1234efghijklmnopqrstuv-20261224.pdf', 'secret'),
])
def test_le_reste_du_texte_est_toujours_controle(texte, categorie):
    refus = message_refus(texte)
    assert refus and categorie in refus
    assert texte not in refus


@pytest.mark.parametrize('portee', ['global', 'project'])
@pytest.mark.parametrize('cas', [
    'projet', 'contact', 'identifiant dans la fiche', 'fichier daté', 'commune',
    'inconnu', 'peu de chiffres', 'autre conversation', 'autre dossier', 'deux dont un inconnu',
    'identifiant prolongé', 'clé à côté', 'iban à côté',
])
async def test_demande_et_fiche_dans_le_perimetre_du_fil(db_session, portee, cas):
    projet = Project(id='abc312af-11ab-4dfb-80de-a21c1bdea236', name='Bassin')
    contact = Contact(id='b1c7bbbc-cdef-47bb-a54e-a21c1bdea239', first_name='Ninon')
    fil = Conversation(title='Travaux', project_id=projet.id if portee == 'project' else None)
    prive = Contact(first_name='Solène', scope='conversation', scope_id=str(uuid4()))
    autre = Project(name='Autre', scope='project', scope_id=str(uuid4()))
    db_session.add_all([projet, contact, fil, prive, autre])
    await db_session.commit()
    contenu = 'La commune gère les travaux.'
    admis = {
        'projet': f'dans le projet {projet.id}',
        'contact': f'pour le contact {contact.id}',
        'identifiant dans la fiche': '',
        'fichier daté': 'pour smba-synthese-echanges-2026-12-24',
        'commune': '',
    }
    refuses = {
        'inconnu': f'projet {uuid4()}',
        'peu de chiffres': 'projet aaaaaaaa-bbbb-4ccc-addd-eeeeeeeeeeee',
        'autre conversation': f'contact {prive.id}',
        'autre dossier': f'projet {autre.id}',
        'deux dont un inconnu': f'projet {projet.id} et {uuid4()}',
        'identifiant prolongé': f'projet {projet.id}-suite',
        'clé à côté': f'projet {projet.id} sk-factice1234567890',
        'iban à côté': f'contact {contact.id} BE68 5390 0754 7034',
    }
    if cas == 'identifiant dans la fiche':
        contenu = f'La commune gère le projet {projet.id}.'
    elif cas == 'commune':
        contenu = 'Le syndicat mixte gère la station de traitement de l’eau.'
    demande = f'Retiens {admis.get(cas, refuses.get(cas))} que {contenu}'
    db_session.add(Message(conversation_id=fil.id, role='user', content=demande))
    await db_session.commit()

    resultat = await executer_outil(
        {'kind': 'fait', 'title': 'Travaux', 'subject': 'eau', 'content': contenu},
        scope=portee, scope_id=fil.project_id, conversation_id=fil.id, contient_documents=False,
    )
    fiches = (await db_session.execute(select(MemoryCard))).scalars().all()
    if cas in admis:
        assert resultat['success'], resultat
        assert len(fiches) == 1
        assert fiches[0].id == resultat['receipt']['id']
        assert fiches[0].content == contenu
        assert (fiches[0].scope, fiches[0].scope_id) == (portee, fil.project_id)
    else:
        assert resultat['success'] is False
        assert 'sensible' in resultat['message']
        assert refuses[cas] not in str(resultat)
        assert not fiches
