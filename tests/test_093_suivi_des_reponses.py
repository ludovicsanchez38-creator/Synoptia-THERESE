"""« Préviens-moi si je n'ai pas de réponse vendredi », sur des boîtes fictives en mémoire."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.models.database import get_session_context
from app.models.entities import EmailAccount, EmailFollowUp, Notification
from app.routers import email
from app.services import suivi_reponses
from app.services.civil_time import date_civile_paris
from app.services.email.base_provider import EmailMessageDTO
from sqlmodel import select

COMPTE, CLIENTE = 'atelier@example.test', 'mme.garcia@example.test'
OBJET, RFC = 'Devis pour le buffet', '<devis-1@example.test>'
ENVOI = {'to': [CLIENTE], 'subject': OBJET, 'body': 'Bonjour, voici le devis.'}


def mail(identifiant, *, de=CLIENTE, vers=COMPTE, il_y_a=timedelta(0), objet=OBJET, rfc=None, parent=None, **champs):
    dto = EmailMessageDTO(id=identifiant, subject=objet, from_email=de, to_emails=[vers],
                          date=datetime.now(UTC) - il_y_a, message_id=rfc, in_reply_to=parent)
    for nom, valeur in champs.items():
        setattr(dto, nom, valeur)
    return dto


@pytest.fixture
async def boite(client, monkeypatch):
    async with get_session_context() as session:
        session.add(EmailAccount(
            id='atelier', email=COMPTE, provider='imap', imap_host='imap.example.test', smtp_host='smtp.example.test',
        ))
    fournisseur = MagicMock()
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], [], False))
    fournisseur.messages_apres_envoi = AsyncMock(return_value=[])
    fournisseur.get_message = AsyncMock(side_effect=ValueError('non lu'))
    fournisseur.send_message = AsyncMock()
    monkeypatch.setattr(email, '_provider_pieces_recues', AsyncMock(return_value=fournisseur))
    return fournisseur


async def verifier(client, **options):
    reponse = await client.post('/api/email/envois/verifier', json={
        'account_id': 'atelier', 'to': [CLIENTE], 'subject': OBJET, **options,
    })
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


async def suivre(client, boite, jours=4):
    boite.lire_en_tetes_suivi.return_value = ([], [mail('Sent::1', de=COMPTE, vers=CLIENTE, rfc=RFC)], False)
    envoi = (await verifier(client, message_id='Sent::1'))['message']
    reponse = await client.post('/api/email/suivis', json={
        'account_id': 'atelier', 'message_id': envoi['message_id'], 'message_rfc': envoi['message_rfc'],
        'echeance': (date_civile_paris() + timedelta(days=jours)).isoformat(),
    })
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def dans(jours, heure=9, minute=5):
    jour = date_civile_paris() + timedelta(days=jours)
    return datetime(jour.year, jour.month, jour.day, heure, minute).astimezone()


async def alertes():
    async with get_session_context() as session:
        return (await session.execute(
            select(Notification).where(Notification.source == suivi_reponses.SOURCE_SUIVI)
        )).scalars().all()


# --- Le mail est bien parti ------------------------------------------------


async def test_l_envoi_est_retrouve_dans_les_messages_envoyes(client, boite):
    ancien = mail('Sent::1', de=COMPTE, vers=CLIENTE, il_y_a=timedelta(days=2), rfc='<vieux@example.test>')
    nouveau = mail('Sent::2', de=COMPTE, vers=CLIENTE, rfc=RFC)
    boite.lire_en_tetes_suivi.return_value = ([], [ancien, nouveau], False)
    constat = await verifier(client)
    assert constat['etat'] == 'retrouve'
    assert (constat['message']['message_id'], constat['message']['message_rfc']) == ('Sent::2', RFC)


async def test_un_envoi_absent_ne_se_dit_pas_parti(client, boite):
    ancien = mail('Sent::1', de=COMPTE, vers=CLIENTE, il_y_a=timedelta(days=2))
    autre = mail('Sent::2', de=COMPTE, vers='autre@example.test')
    boite.lire_en_tetes_suivi.return_value = ([], [ancien, autre], False)
    assert (await verifier(client)) == {'etat': 'absent', 'message': None}


async def test_une_boite_injoignable_ne_conclut_rien(client, boite):
    boite.lire_en_tetes_suivi.side_effect = TimeoutError
    assert (await verifier(client))['etat'] == 'indisponible'


async def test_un_retour_de_remise_immediat_se_dit(client, boite):
    avis = mail('9', de='MAILER-DAEMON@example.test', objet='Undelivered', parent=RFC, automatique=True)
    boite.lire_en_tetes_suivi.return_value = ([avis], [mail('Sent::1', de=COMPTE, vers=CLIENTE, rfc=RFC)], False)
    assert (await verifier(client))['etat'] == 'non_remis'


# --- Le suivi ---------------------------------------------------------------


async def test_suivre_un_mail_puis_changer_la_date_garde_un_seul_suivi(client, boite):
    suivi = await suivre(client, boite)
    assert suivi['objet'] == OBJET and suivi['destinataires'] == [CLIENTE]
    assert suivi['echeance_en_clair'].endswith('à 9\u00a0h')
    report = await suivre(client, boite, jours=6)
    assert report['id'] == suivi['id'] and report['echeance'] != suivi['echeance']
    assert [s['id'] for s in (await client.get('/api/email/suivis')).json()] == [suivi['id']]


@pytest.mark.parametrize('decalage', [-3, 0, 400])
async def test_une_date_passee_ou_trop_lointaine_est_refusee(client, boite, decalage):
    suivi = await suivre(client, boite)
    reponse = await client.put(f'/api/email/suivis/{suivi["id"]}', json={
        'echeance': (date_civile_paris() + timedelta(days=decalage)).isoformat(),
    })
    assert reponse.status_code == 422


async def test_rien_ne_se_passe_avant_la_date(client, boite):
    await suivre(client, boite)
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4, heure=8, minute=59)) == 0
    boite.messages_apres_envoi.assert_not_called()


async def test_sans_reponse_a_la_date_une_seule_alerte(client, boite):
    suivi = await suivre(client, boite)
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4)) == 1
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4, minute=6)) == 0
    assert await suivi_reponses.verifier_les_echeances(instant=dans(9)) == 0
    alerte, = await alertes()
    assert alerte.title == 'Pas de réponse à ton mail'
    assert CLIENTE in alerte.message and f'«\u00a0{OBJET}\u00a0»' in alerte.message
    assert alerte.action_url == f'/email/suivis/{suivi["id"]}'
    etat, = (await client.get('/api/email/suivis')).json()
    assert (etat['statut'], etat['issue']) == ('pending', 'sans_reponse')
    boite.send_message.assert_not_called()


async def test_une_fois_le_constat_fait_la_boite_n_est_plus_relue_chaque_minute(client, boite):
    await suivre(client, boite)
    for minute in range(5, 9):
        await suivi_reponses.verifier_les_echeances(instant=dans(4, minute=minute))
    assert boite.messages_apres_envoi.await_count == 1


async def test_arreter_le_suivi_pendant_la_lecture_de_la_boite_ne_previent_pas(client, boite):
    suivi = await suivre(client, boite)

    async def lire(**_recherche):
        assert (await client.delete(f'/api/email/suivis/{suivi["id"]}')).status_code == 200
        return []
    boite.messages_apres_envoi.side_effect = lire
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4)) == 0
    assert await alertes() == []
    assert (await client.get('/api/email/suivis')).json() == []


async def test_une_reponse_arrivee_clot_le_suivi_sans_alerte(client, boite):
    await suivre(client, boite)
    boite.messages_apres_envoi.return_value = [mail('12', parent=RFC, objet='Re: Devis', from_name='Mme Garcia')]
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4)) == 0
    assert await alertes() == []
    etat, = (await client.get('/api/email/suivis')).json()
    assert (etat['statut'], etat['issue']) == ('done', 'repondu')
    assert 'Mme Garcia t’a répondu' in etat['detail']


async def test_un_message_dans_un_autre_fil_ou_une_absence_n_est_pas_une_reponse(client, boite):
    await suivre(client, boite)
    boite.messages_apres_envoi.return_value = [
        mail('13', objet='Horaires de samedi'), mail('14', parent=RFC, automatique=True, objet='Absence'),
    ]
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4)) == 1
    alerte, = await alertes()
    assert 'dans un autre fil, « Horaires de samedi »' in alerte.message


async def test_un_mail_refuse_par_le_serveur_se_dit_non_remis(client, boite):
    await suivre(client, boite)
    boite.messages_apres_envoi.return_value = [
        mail('15', de='mailer-daemon@example.test', parent=RFC, automatique=True, objet='Mail delivery failed'),
    ]
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4)) == 1
    assert (await alertes())[0].title == 'Ton mail n’a pas été remis'


async def test_boite_injoignable_reessaie_avant_de_deranger_puis_conclut(client, boite):
    await suivre(client, boite)
    boite.messages_apres_envoi.side_effect = TimeoutError
    # Réseau pas encore là au démarrage : aucune alerte, un nouvel essai dix minutes plus tard.
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4)) == 0
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4, minute=10)) == 0
    assert boite.messages_apres_envoi.await_count == 1
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4, minute=16)) == 1
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4, minute=30)) == 0
    boite.messages_apres_envoi.side_effect = None
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4, heure=10)) == 1
    assert {a.title for a in await alertes()} == {'Je n’ai pas pu regarder ta boîte', 'Pas de réponse à ton mail'}


async def test_le_fil_gmail_porte_l_identifiant_de_son_premier_message(client, boite):
    async with get_session_context() as session:
        (await session.get(EmailAccount, 'atelier')).provider = 'gmail'
    envoye = mail('g-1', de=COMPTE, vers=CLIENTE, rfc=RFC, thread_id='g-1')
    boite.lire_en_tetes_suivi.return_value = ([], [envoye], False)
    envoi = (await verifier(client, message_id='g-1'))['message']
    await client.post('/api/email/suivis', json={
        'account_id': 'atelier', 'message_id': 'g-1', 'message_rfc': envoi['message_rfc'],
        'echeance': (date_civile_paris() + timedelta(days=4)).isoformat()})
    # Une collègue répond depuis une autre adresse, sans en-tête de réponse.
    boite.messages_apres_envoi.return_value = [mail('g-2', de='collegue@example.test', thread_id='g-1')]
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4)) == 0
    assert boite.messages_apres_envoi.await_args.kwargs['fil'] == 'g-1'
    assert (await client.get('/api/email/suivis')).json()[0]['issue'] == 'repondu'


async def test_une_reponse_datee_par_une_horloge_en_retard_compte(client, boite):
    await suivre(client, boite)
    boite.messages_apres_envoi.return_value = [mail('17', parent=RFC, il_y_a=timedelta(minutes=20))]
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4)) == 0


async def test_un_suivi_arrete_ne_regarde_plus_la_boite(client, boite):
    suivi = await suivre(client, boite)
    assert (await client.delete(f'/api/email/suivis/{suivi["id"]}')).status_code == 200
    assert await suivi_reponses.verifier_les_echeances(instant=dans(4)) == 0
    assert (await client.get('/api/email/suivis')).json() == []


async def test_aucune_lecture_pendant_une_purge(client, boite):
    from app.services.memory_tools import creations_du_chat_suspendues

    await suivre(client, boite)
    async with creations_du_chat_suspendues():
        assert await suivi_reponses.verifier_les_echeances(instant=dans(4)) == 0
    boite.messages_apres_envoi.assert_not_called()


async def test_debrancher_la_boite_retire_ses_suivis(client, boite):
    await suivre(client, boite)
    assert (await client.delete('/api/email/auth/disconnect/atelier')).status_code == 200
    async with get_session_context() as session:
        assert (await session.execute(select(EmailFollowUp))).scalars().all() == []


# --- La relance -------------------------------------------------------------


async def test_la_relance_se_relit_puis_part_dans_le_fil_et_clot_le_suivi(client, boite, monkeypatch):
    suivi = await suivre(client, boite)
    boite.get_message = AsyncMock(return_value=mail('Sent::1', de=COMPTE, vers=CLIENTE, body_plain='Voici le devis.'))
    brouillon = (await client.post(f'/api/email/suivis/{suivi["id"]}/relance')).json()
    assert brouillon['subject'] == f'Re: {OBJET}' and brouillon['to_emails'] == [CLIENTE]
    assert f'« {OBJET} »' in brouillon['body_plain'] and '> Voici le devis.' in brouillon['body_plain']
    assert (await client.post(f'/api/email/suivis/{suivi["id"]}/relance')).json()['id'] == brouillon['id']
    boite.send_message.assert_not_called()

    demandes = []

    async def envoyer(demande, _compte, _session):
        demandes.append(demande)
        return {'id': 'Sent::2', 'labelIds': ['SENT']}
    monkeypatch.setattr(email, '_envoyer_courriel', envoyer)
    parti = await client.post('/api/email/messages', params={'account_id': 'atelier'}, json={
        **ENVOI, 'brouillon_relance_id': brouillon['id'], 'tentative_id': str(uuid4()),
    })
    assert parti.status_code == 200, parti.text
    assert demandes[0].in_reply_to == demandes[0].references == RFC
    etat, = (await client.get('/api/email/suivis')).json()
    assert (etat['statut'], etat['issue']) == ('done', 'relance')


async def test_pas_de_relance_si_la_reponse_vient_d_arriver(client, boite):
    suivi = await suivre(client, boite)
    boite.messages_apres_envoi.return_value = [mail('16', parent=RFC)]
    refus = await client.post(f'/api/email/suivis/{suivi["id"]}/relance')
    assert refus.status_code == 409 and 'répondu' in refus.text
    etat, = (await client.get('/api/email/suivis')).json()
    assert etat['statut'] == 'done'


async def test_une_reponse_ecrite_dans_therese_porte_les_en_tetes_du_fil(client, boite, monkeypatch):
    from app.services.email.imap_smtp_provider import ImapSmtpProvider

    boite.entetes_du_message = AsyncMock(return_value=mail('7', rfc='<question@example.test>', references='<premier@example.test>'))
    partis = []

    async def envoyer(_self, demande):
        partis.append(demande)
        return 'Sent::8'
    monkeypatch.setattr(ImapSmtpProvider, 'send_message', envoyer)
    monkeypatch.setattr(email, 'decrypt_value', lambda _valeur: 'fictif')
    reponse = await client.post('/api/email/messages', params={'account_id': 'atelier'}, json={**ENVOI, 'en_reponse_a': '7'})
    assert reponse.status_code == 200, reponse.text
    assert partis[0].in_reply_to == '<question@example.test>'
    assert partis[0].references == '<premier@example.test> <question@example.test>'


async def test_un_message_d_origine_illisible_n_empeche_pas_l_envoi(client, boite, monkeypatch):
    from app.services.email.imap_smtp_provider import ImapSmtpProvider

    boite.entetes_du_message = AsyncMock(side_effect=ValueError)
    monkeypatch.setattr(ImapSmtpProvider, 'send_message', AsyncMock(return_value='Sent::8'))
    monkeypatch.setattr(email, 'decrypt_value', lambda _valeur: 'fictif')
    reponse = await client.post('/api/email/messages', params={'account_id': 'atelier'}, json={**ENVOI, 'en_reponse_a': '7'})
    assert reponse.status_code == 200


# --- L'accueil et « Relances et alertes » -----------------------------------


async def test_l_accueil_ne_montre_le_suivi_qu_une_fois_la_boite_regardee(client, boite):
    suivi = await suivre(client, boite, jours=1)
    assert (await client.get('/api/dashboard/today')).json()['due_follow_ups'] == []
    await suivi_reponses.verifier_les_echeances(instant=dans(1))
    relance, = (await client.get('/api/dashboard/today')).json()['due_follow_ups']
    assert (relance['id'], relance['issue'], relance['destinataires']) == (suivi['id'], 'sans_reponse', [CLIENTE])


async def test_relances_et_alertes_nomme_le_destinataire_et_reporter_relance_le_regard(client, boite):
    suivi = await suivre(client, boite, jours=1)
    await suivi_reponses.verifier_les_echeances(instant=dans(1))
    ligne, = (await client.get('/api/follow-ups')).json()
    assert ligne['email_from'] == f'À {CLIENTE}' and ligne['note'] == 'Pas de réponse.'
    await client.put(f'/api/follow-ups/{suivi["id"]}', json={'due_date': (date_civile_paris() + timedelta(days=3)).isoformat()})
    assert await suivi_reponses.verifier_les_echeances(instant=dans(2)) == 0
    assert await suivi_reponses.verifier_les_echeances(instant=dans(3)) == 1


async def test_choisir_un_mail_dans_la_liste_des_derniers_envoyes(client, boite):
    envoye = mail('Sent::4', de=COMPTE, vers=CLIENTE, rfc=RFC)
    boite.lire_en_tetes_suivi.return_value = ([], [envoye, mail('Sent::3', de=COMPTE, vers='autre@example.test', il_y_a=timedelta(hours=1))], False)
    boite.entetes_du_message = AsyncMock(return_value=envoye)
    recents = (await client.get('/api/email/envois/recents')).json()
    assert recents['branche'] and [e['message_id'] for e in recents['envois']] == ['Sent::4', 'Sent::3']
    choisi = recents['envois'][0]
    suivi = await client.post('/api/email/suivis', json={
        'account_id': choisi['account_id'], 'message_id': choisi['message_id'], 'message_rfc': choisi['message_rfc'],
        'echeance': (date_civile_paris() + timedelta(days=2)).isoformat()})
    assert suivi.status_code == 200 and suivi.json()['destinataires'] == [CLIENTE]


async def test_sans_boite_la_liste_le_dit(client):
    assert (await client.get('/api/email/envois/recents')).json() == {'branche': False, 'envois': [], 'indisponibles': []}


async def test_anonymiser_la_personne_retire_ses_suivis_et_leurs_alertes(client, boite):
    from app.models.entities import Contact, EmailMessage

    await suivre(client, boite, jours=1)
    async with get_session_context() as session:
        session.add(Contact(id='c-garcia', first_name='Lucie', last_name='Garcia', email=CLIENTE))
    await suivi_reponses.verifier_les_echeances(instant=dans(1))
    assert len(await alertes()) == 1
    assert (await client.post('/api/rgpd/anonymize/c-garcia', json={'reason': 'Demande'})).status_code == 200
    assert await alertes() == []
    async with get_session_context() as session:
        for modele in (EmailFollowUp, EmailMessage):
            assert (await session.execute(select(modele))).scalars().all() == []


async def test_la_carte_du_fil_retrouve_le_suivi_meme_apres_report_et_arret(client, boite):
    import json

    from app.models.entities import Conversation, Message
    from app.services.programmations import relire_la_carte

    async with get_session_context() as session:
        session.add(Conversation(id='fil', title='Buffet'))
        await session.flush()
        session.add(Message(id='carte', conversation_id='fil', role='assistant', model='action-deterministe',
                            content='Choisis le mail.', extra_data=json.dumps({'carte_locale': {'type': 'suivi'}})))
    suivi = await suivre(client, boite)
    jour = (date_civile_paris() + timedelta(days=6)).isoformat()
    demande = {'account_id': 'atelier', 'message_id': 'Sent::1', 'echeance': jour, 'carte_message_id': 'carte'}
    reponse = await client.post('/api/email/suivis', json=demande)
    assert reponse.status_code == 200 and reponse.json()['id'] == suivi['id']
    async with get_session_context() as session:
        bulle = await session.get(Message, 'carte')
        carte = json.loads(bulle.extra_data)['carte_locale']
        assert carte == {'type': 'suivi', 'suivi_id': suivi['id']}
        trace = await relire_la_carte(session, bulle, carte)
        assert 'en cours' in trace and jour in trace and CLIENTE not in trace and OBJET not in trace
    await client.delete(f'/api/email/suivis/{suivi["id"]}')
    async with get_session_context() as session:
        assert 'arrêté' in await relire_la_carte(session, bulle, carte)


async def test_les_programmations_comptent_les_reponses_attendues_sans_diffuser_le_mail(client, boite):
    from app.services.outils_metier import _programme

    suivi = await suivre(client, boite)
    async with get_session_context() as session:
        etat = await _programme(session, None)
        assert etat['reponses_attendues']['echeances'] == [suivi['echeance']]
        assert 'En attente' in str(etat) and CLIENTE not in str(etat) and OBJET not in str(etat)
        assert 'reponses_attendues' not in await _programme(session, 'done')
    await client.delete(f'/api/email/suivis/{suivi["id"]}')
    async with get_session_context() as session:
        assert 'reponses_attendues' not in await _programme(session, None)


@pytest.mark.parametrize('demande', [
    'Qu’est-ce qui est programmé ?',
    'Tu dois vérifier quoi pour moi ces prochains jours ?',
    'Montre mes tâches et les réponses qu’on attend encore.',
    'J’ai des suivis de mails en cours ?',
])
async def test_le_fil_recoit_la_date_du_suivi_sans_les_coordonnees(client, boite, monkeypatch, demande):
    from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
    from tests.test_093_changer_depuis_la_conversation import outils

    suivi = await suivre(client, boite)
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(('list_tasks', {})), flux_texte('Une réponse à surveiller.'),
    ])
    assert not cartes
    assert any(o['function']['name'] == 'list_tasks' for o in appels[0]['tools'])
    retour = str(appels[1]['messages'])
    assert 'reponses_attendues' in retour and suivi['echeance'] in retour
    assert CLIENTE not in retour and OBJET not in retour
    boite.send_message.assert_not_called()


async def test_une_mauvaise_carte_ne_reporte_pas_la_verification(client, boite):
    suivi = await suivre(client, boite)
    rep = await client.post('/api/email/suivis', json={
        'account_id': 'atelier', 'message_id': 'Sent::1', 'echeance': (date_civile_paris() + timedelta(days=7)).isoformat(),
        'carte_message_id': 'inconnue',
    })
    assert rep.status_code == 404
    assert (await client.get('/api/email/suivis')).json()[0]['echeance'] == suivi['echeance']
