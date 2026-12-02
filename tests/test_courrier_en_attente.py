"""Le rendez-vous du matin lit les boîtes fictives et ne leur écrit jamais."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest
from app.models.database import get_session_context
from app.models.entities import EmailAccount, Notification
from app.routers import email
from app.services import notification_service
from app.services.email.base_provider import EmailMessageDTO
from sqlmodel import select

CHEMIN = '/api/email/en-attente'
REGLES = {'actif': True, 'delai_jours': 3, 'heure': '09:15', 'alias': ['vente@example.test']}
CONTACT = 'client@example.test'
COMPTE = 'bureau@example.test'


def courrier(identifiant, *, expediteur=CONTACT, vers=COMPTE, age=5, fil=None, parent=None, objet=None):
    details = {'thread_id': fil} if fil else {}
    if parent:
        details['in_reply_to'] = f'<{parent}@example.test>'
    return EmailMessageDTO(
        id=identifiant, subject=objet or identifiant, from_email=expediteur, to_emails=[vers],
        date=datetime.now(UTC) - timedelta(days=age), **details,
    )


@pytest.fixture
async def boite(client, monkeypatch):
    async with get_session_context() as session:
        session.add(EmailAccount(id='bureau', email=COMPTE, provider='imap'))
    transport = MagicMock()
    transport.lire_en_tetes_suivi = AsyncMock(return_value=([], [], False))
    ouvrir = AsyncMock(return_value=transport)
    monkeypatch.setattr(email, '_provider_pieces_recues', ouvrir)
    return ouvrir, transport


async def activer(client):
    assert (await client.put(f'{CHEMIN}/reglages', json=REGLES)).status_code == 200


async def test_desactive_par_defaut_et_suspend_la_releve(client, boite):
    ouvrir, _ = boite
    reglages = await client.get(f'{CHEMIN}/reglages')
    assert reglages.status_code == 200
    assert reglages.json()['actif'] is False
    assert (await client.get(CHEMIN)).json()['envoyes'] == []
    ouvrir.assert_not_called()
    await activer(client)
    assert (await client.get(CHEMIN)).status_code == 200
    ouvrir.assert_awaited_once()
    assert (await client.put(f'{CHEMIN}/reglages', json=REGLES | {'actif': False})).status_code == 200
    assert (await client.get(CHEMIN)).json()['recus'] == []
    ouvrir.assert_awaited_once()


async def test_dernier_message_du_fil_et_reponse_arrivee_apres_la_premiere_releve(client, boite):
    _, provider = boite
    await activer(client)
    premier = courrier('devis', expediteur=COMPTE, vers=CONTACT, age=7, fil='pompes')
    relance = courrier('nouvel-envoi', expediteur=COMPTE, vers=CONTACT, fil='pompes')
    trop_tot = courrier('expedie-hier', expediteur=COMPTE, vers=CONTACT, age=1, fil='autre')
    recu = courrier('proposition', fil='contrat')
    resolu = courrier('ancien-recu', fil='livraison')
    par_alias = courrier('reponse-alias', expediteur='Vente@Example.test', vers=CONTACT, age=2, fil='livraison')
    provider.lire_en_tetes_suivi.return_value = ([recu, resolu, par_alias], [premier, relance, trop_tot], False)
    relever = await client.get(CHEMIN)
    assert relever.status_code == 200
    assert [ligne['objet'] for ligne in relever.json()['envoyes']] == ['nouvel-envoi']
    assert [ligne['objet'] for ligne in relever.json()['recus']] == ['proposition']
    reponse = courrier('reponse', vers='vente@example.test', age=1, fil='pompes')
    provider.lire_en_tetes_suivi.return_value[0].append(reponse)
    assert (await client.get(CHEMIN)).json()['envoyes'] == []
    provider.send_message.assert_not_called()
    provider.create_draft.assert_not_called()
    provider.modify_message.assert_not_called()


async def test_imap_rejoint_les_references_entre_deux_comptes_et_ne_confond_pas_les_objets(client, boite):
    ouvrir, provider = boite
    async with get_session_context() as session:
        session.add(EmailAccount(id='commercial', email='commercial@example.test', provider='imap'))
    await activer(client)
    envoi = courrier('Sent::7', expediteur=COMPTE, vers=CONTACT, objet='Devis')
    envoi.message_id = '<devis@example.test>'
    autre_envoi = courrier('Sent::8', expediteur=COMPTE, vers=CONTACT, objet='Devis')
    autre_envoi.message_id = '<autre-devis@example.test>'
    provider.lire_en_tetes_suivi.return_value = ([], [envoi, autre_envoi], False)
    reponse = courrier('7', vers='commercial@example.test', parent='devis', age=2, objet='Re: Devis')
    reponse.message_id = '<retour@example.test>'
    second = MagicMock()
    second.lire_en_tetes_suivi = AsyncMock(return_value=([reponse], [], False))
    ouvrir.side_effect = lambda compte, _session: second if compte == 'commercial' else provider
    resultat = (await client.get(CHEMIN)).json()
    assert [ligne['message_id'] for ligne in resultat['envoyes']] == ['Sent::8']
    assert [ligne['message_id'] for ligne in resultat['recus']] == ['7']


async def test_traite_reste_masque_mais_un_nouveau_message_revient(client, boite):
    _, provider = boite
    await activer(client)
    premier = courrier('a-rappeler', fil='suivi')
    provider.lire_en_tetes_suivi.return_value = ([premier], [], False)
    entree, = (await client.get(CHEMIN)).json()['recus']
    for _ in range(2):
        assert (await client.post(f'{CHEMIN}/traiter', json={'id': entree['id']})).status_code == 200
    assert (await client.get(CHEMIN)).json()['recus'] == []
    nouveau = courrier('nouveau-message', fil='suivi', age=0)
    provider.lire_en_tetes_suivi.return_value[0].append(nouveau)
    assert [ligne['objet'] for ligne in (await client.get(CHEMIN)).json()['recus']] == ['nouveau-message']


async def test_preparer_un_brouillon_local_reouvrable_sans_envoi_ni_doublon(client, boite):
    _, provider = boite
    await activer(client)
    envoi = courrier('Sent::42', expediteur=COMPTE, vers=CONTACT, objet='Visite atelier')
    provider.lire_en_tetes_suivi.return_value = ([], [envoi], False)
    entree, = (await client.get(CHEMIN)).json()['envoyes']
    brouillon = await client.post(f'{CHEMIN}/brouillon', json={'id': entree['id']})
    assert brouillon.status_code == 200
    details = brouillon.json()
    assert details['account_id'] == 'bureau'
    assert details['to_emails'] == [CONTACT]
    assert 'Visite atelier' in details['subject']
    assert (await client.post(f'{CHEMIN}/brouillon', json={'id': entree['id']})).json()['id'] == details['id']
    assert [d['id'] for d in (await client.get(f'{CHEMIN}/brouillons')).json()] == [details['id']]
    provider.create_draft.assert_not_called()
    provider.send_message.assert_not_called()


async def test_refuse_un_brouillon_si_une_reponse_est_arrivee(client, boite):
    _, provider = boite
    await activer(client)
    envoi = courrier('Sent::4', expediteur=COMPTE, vers=CONTACT, fil='devis')
    provider.lire_en_tetes_suivi.return_value = ([], [envoi], False)
    entree, = (await client.get(CHEMIN)).json()['envoyes']
    provider.lire_en_tetes_suivi.return_value[0].append(courrier('reponse', fil='devis', age=0))
    assert (await client.post(f'{CHEMIN}/brouillon', json={'id': entree['id']})).status_code == 409
    assert (await client.get(f'{CHEMIN}/brouillons')).json() == []


async def test_rappel_apres_heure_civile_une_fois_par_jour_et_desactive_par_defaut(client, boite):
    ouvrir, _ = boite
    toronto = ZoneInfo('America/Toronto')
    def locale(heure):
        return datetime(2026, 11, 1, heure, 30, tzinfo=toronto)

    async def rappel(instant):
        return await notification_service.verifier_rendez_vous_courrier(instant)

    assert await rappel(locale(11)) == 0
    await activer(client)
    assert await rappel(locale(8)) == 0
    assert await rappel(locale(11)) == 1
    assert await rappel(locale(14)) == 0
    assert await rappel(locale(11) + timedelta(days=1)) == 1
    async with get_session_context() as session:
        alertes = (await session.execute(select(Notification).where(Notification.source == 'courrier_attente'))).scalars().all()
    assert len(alertes) == 2
    assert all(alerte.action_label == 'Voir les mails en attente' for alerte in alertes)
    ouvrir.assert_not_called()


async def test_un_objet_identique_ne_suffit_pas_pour_deduire_une_reponse(client, boite):
    _, provider = boite
    await activer(client)
    envoi = courrier('Sent::9', expediteur=COMPTE, vers=CONTACT, objet='Visite')
    retour = courrier('10', age=2, objet='Re: Visite')
    provider.lire_en_tetes_suivi.return_value = ([retour], [envoi], False)
    resultat = (await client.get(CHEMIN)).json()
    assert [ligne['message_id'] for ligne in resultat['envoyes']] == ['Sent::9']
    assert [ligne['message_id'] for ligne in resultat['recus']] == ['10']


async def test_la_reference_departage_un_parent_et_sa_reponse_dates_a_la_meme_seconde(client, boite):
    _, provider = boite
    await activer(client)
    parent = courrier('recu', age=1)
    parent.message_id = '<question@example.test>'
    reponse = courrier('Sent::7', expediteur=COMPTE, vers=CONTACT, parent='question')
    reponse.date = parent.date
    provider.lire_en_tetes_suivi.return_value = ([parent], [reponse], False)
    resultat = (await client.get(CHEMIN)).json()
    assert resultat['recus'] == []
    assert resultat['envoyes'] == []


async def test_relance_pendant_une_purge_refusee_avant_de_joindre_le_fournisseur(client, boite):
    from app.services.memory_tools import creations_du_chat_suspendues

    ouvrir, _ = boite
    await activer(client)
    async with creations_du_chat_suspendues():
        assert (await client.get(CHEMIN)).status_code == 503
        assert await notification_service.verifier_rendez_vous_courrier() == 0
    ouvrir.assert_not_called()


async def test_brouillon_de_relance_modifiable_sur_le_poste_puis_envoye_par_la_route_habituelle(client, boite, monkeypatch):
    from uuid import uuid4

    _, provider = boite
    await activer(client)
    provider.lire_en_tetes_suivi.return_value = ([courrier('client-a-joindre')], [], False)
    entree, = (await client.get(CHEMIN)).json()['recus']
    brouillon = (await client.post(f'{CHEMIN}/brouillon', json={'id': entree['id']})).json()
    contenu = {'to': [CONTACT], 'subject': 'Rendez-vous mercredi', 'body': 'Je suis disponible à 10 h.'}
    envoyer = AsyncMock(return_value={'id': 'Sent::55', 'labelIds': ['SENT']})
    monkeypatch.setattr(email, '_envoyer_courriel', envoyer)
    cle = brouillon['id']
    sauvegarde = await client.post('/api/email/messages/draft', params={
        'account_id': 'bureau', 'source_message_id': cle,
    }, json=contenu)
    assert sauvegarde.status_code == 200
    assert (await client.get(f'{CHEMIN}/brouillons')).json()[0]['body_plain'] == contenu['body']
    assert (await client.post(f'{CHEMIN}/brouillon', json={'id': entree['id']})).json()['subject'] == contenu['subject']
    envoyer.assert_not_called()
    provider.create_draft.assert_not_called()
    demande = contenu | {'brouillon_relance_id': cle, 'tentative_id': str(uuid4())}
    reponse = await client.post('/api/email/messages', params={'account_id': 'bureau'}, json=demande)
    assert reponse.status_code == 200
    assert (await client.post('/api/email/messages', params={'account_id': 'bureau'}, json=demande)).status_code == 200
    envoyer.assert_awaited_once()
    assert (await client.get(f'{CHEMIN}/brouillons')).json() == []
    assert (await client.get(CHEMIN)).json()['recus'] == []


async def test_imap_examine_les_dossiers_et_ne_lit_que_les_entetes(monkeypatch):
    from types import SimpleNamespace

    from app.services.email.imap_smtp_provider import ImapSmtpProvider
    from imap_tools import MailMessage

    message = MailMessage.from_bytes(
        b'From: Client <client@example.test>\r\nTo: bureau@example.test\r\n'
        b'Subject: Visite\r\nMessage-ID: <retour@example.test>\r\n'
        b'In-Reply-To: <devis@example.test>\r\nDate: Tue, 1 Dec 2026 10:00:00 +0100\r\n\r\n'
    )
    boite = MagicMock()
    boite.__enter__.return_value = boite
    boite.folder.list.return_value = [
        SimpleNamespace(name='INBOX', delim='/', flags=()),
        SimpleNamespace(name='INBOX.Envoyés', delim='.', flags=(r'\Sent',)),
        SimpleNamespace(name='Archives', delim='/', flags=(r'\Archive',)),
    ]
    boite.fetch.side_effect = [[message], [], []]
    provider = object.__new__(ImapSmtpProvider)
    connexion = MagicMock(return_value=boite)
    monkeypatch.setattr(provider, '_connect_mailbox', connexion)
    recus, envoyes, partiel = await provider.lire_en_tetes_suivi(50, datetime(2026, 9, 3, tzinfo=UTC))
    connexion.assert_called_once_with(initial_folder=None)
    assert [appel.args for appel in boite.folder.set.call_args_list] == [('INBOX',), ('Archives',), ('INBOX.Envoyés',)]
    assert all(appel.kwargs == {'readonly': True} for appel in boite.folder.set.call_args_list)
    assert all(appel.kwargs['headers_only'] and not appel.kwargs['mark_seen'] for appel in boite.fetch.call_args_list)
    assert all('SINCE' in str(appel.args[0]) for appel in boite.fetch.call_args_list)
    assert recus[0].in_reply_to == '<devis@example.test>'
    assert recus[0].message_id == '<retour@example.test>'
    assert envoyes == [] and not partiel
    for methode in ('flag', 'append', 'delete', 'move'):
        getattr(boite, methode).assert_not_called()


async def test_gmail_lit_les_metadonnees_sans_corps_ni_ecriture(monkeypatch):
    from app.services.email.gmail_provider import GmailProvider
    from app.services.gmail_service import GmailService

    appels = []
    async def requete(_service, methode, endpoint, params=None, **options):
        assert methode == 'GET' and not options
        appels.append(endpoint)
        if endpoint == 'users/me/messages':
            envoye = 'labelIds' in params
            assert params['q'].startswith('after:')
            assert params.get('labelIds') == 'SENT' if envoye else '-in:drafts' in params['q']
            return {'messages': [{'id': 'sortant' if envoye else 'entrant'}]}
        assert params == {'format': 'metadata'}
        return {'threadId': 'fil', 'internalDate': '1796040000000', 'payload': {'headers': [
            {'name': 'From', 'value': 'Client <client@example.test>'},
            {'name': 'To', 'value': 'Bureau <bureau@example.test>'},
            {'name': 'Message-ID', 'value': '<gmail@example.test>'},
        ]}}
    monkeypatch.setattr(GmailService, '_request', requete)
    recus, envoyes, partiel = await GmailProvider('fictif').lire_en_tetes_suivi(50, datetime(2026, 9, 3, tzinfo=UTC))
    assert len(appels) == 4 and recus[0].date.tzinfo == UTC and not partiel
    assert recus[0].from_email == CONTACT and recus[0].body_plain is None
    assert envoyes[0].message_id == '<gmail@example.test>' and envoyes[0].thread_id == 'fil'


@pytest.mark.parametrize('adresse', ['outlook-pro@example.test', 'outlook-perso@example.test'])
async def test_outlook_lit_inbox_envoyes_et_archive_par_graph_en_get(monkeypatch, adresse):
    from app.services.email.microsoft_provider import MicrosoftEmailProvider
    from app.services.microsoft_graph import MicrosoftGraph

    appels = []
    async def requete(_graph, methode, endpoint, params, page):
        appels.append(endpoint)
        assert methode == 'GET' and page is None
        champs = params['$select'].split(',')
        assert 'internetMessageHeaders' in champs and 'body' not in champs and 'bodyPreview' not in champs
        if '/sentitems/' in endpoint:
            assert 'sentDateTime' in params['$orderby']
        if '/inbox/' not in endpoint:
            return {'value': []}
        return {'value': [{
            'id': 'microsoft-1', 'conversationId': 'fil-ms', 'internetMessageId': '<graph@example.test>',
            'receivedDateTime': '2026-12-01T22:00:00Z', 'subject': 'Dossier',
            'from': {'emailAddress': {'address': CONTACT}},
            'toRecipients': [{'emailAddress': {'address': adresse}}],
            'internetMessageHeaders': [{'name': 'References', 'value': '<parent@example.test>'}],
        }]}
    monkeypatch.setattr(MicrosoftGraph, 'objet', requete)
    recus, envoyes, partiel = await MicrosoftEmailProvider('fictif', adresse).lire_en_tetes_suivi(
        50, datetime(2026, 9, 3, tzinfo=UTC),
    )
    assert [appel.split('/')[3] for appel in appels] == ['inbox', 'sentitems', 'archive']
    assert recus[0].references == '<parent@example.test>' and recus[0].to_emails == [adresse]
    assert envoyes == [] and not partiel
