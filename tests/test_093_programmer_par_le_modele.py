"""Les mêmes réglages quand la demande est dite autrement et passe par le modèle."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, EmailAccount
from app.routers import email
from app.services import workspace_tools
from app.services.civil_time import date_civile_paris
from app.services.email.base_provider import EmailMessageDTO
from app.services.tool_confirmations import requires_confirmation
from app.services.workspace_tools import WORKSPACE_TOOLS, execute_workspace_tool

COMPTE, CLIENTE = 'atelier@example.test', 'l.garcia@example.test'


def dans(jours):
    return (date_civile_paris() + timedelta(days=jours)).isoformat()


@pytest.fixture
async def boite(client, monkeypatch):
    async with get_session_context() as session:
        session.add(EmailAccount(id='atelier', email=COMPTE, provider='imap', imap_host='i.test', smtp_host='s.test'))
        session.add(Contact(first_name='Lucie', last_name='Garcia', email=CLIENTE))
    fournisseur = MagicMock()
    fournisseur.send_message = AsyncMock(return_value='Sent::1')
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], [EmailMessageDTO(
        id='Sent::1', subject='Devis', from_email=COMPTE, to_emails=[CLIENTE], date=datetime.now(UTC),
        message_id='<d@example.test>',
    )], False))
    monkeypatch.setattr(email, '_provider_pieces_recues', AsyncMock(return_value=fournisseur))
    monkeypatch.setattr(workspace_tools, '_get_email_provider', AsyncMock(return_value=(fournisseur, None)))
    return fournisseur


async def executer(nom, arguments):
    async with get_session_context() as session:
        return await execute_workspace_tool(nom, arguments, session)


def test_l_outil_est_offert_et_garde_sa_carte():
    noms = {o['function']['name'] for o in WORKSPACE_TOOLS}
    assert 'programmer' in noms and requires_confirmation('programmer')


async def test_programmer_un_point_puis_un_rappel(client):
    point = json.loads(await executer('programmer', {'type': 'point', 'heure': '08:00', 'jours': '12345'}))
    assert point['success'] and 'du lundi au vendredi' in point['message']
    rappel = json.loads(await executer('programmer', {
        'type': 'rappel', 'date': dans(1), 'heure': '10:00', 'texte': 'Appeler Lucie'}))
    assert rappel['success'] and 'demain à 10\u00a0h' in rappel['message']
    assert {p['genre'] for p in (await client.get('/api/programmations')).json()} == {'point', 'rappel'}


@pytest.mark.parametrize('arguments', [
    {'type': 'rappel', 'heure': '10:00', 'texte': 'Sans date'}, {'type': 'point', 'heure': 'huit heures'},
    {'type': 'veille'}, {'type': 'rappel', 'date': '2020-01-01', 'heure': '10:00', 'texte': 'Passé'},
])
async def test_un_reglage_impossible_ne_programme_rien(client, arguments):
    assert json.loads(await executer('programmer', arguments))['success'] is False
    assert (await client.get('/api/programmations')).json() == []


async def test_surveiller_la_reponse_d_une_personne_nommee(client, boite):
    recu = json.loads(await executer('programmer', {
        'type': 'alerte_sans_reponse', 'destinataire': 'Mme Garcia', 'date': dans(4)}))
    assert recu['success'] and '« Devis »' in recu['message'] and CLIENTE in recu['message']
    suivi, = (await client.get('/api/email/suivis')).json()
    assert suivi['echeance'] == dans(4)


@pytest.mark.parametrize('qui', ['M. Dupond', 'le exemple', '', 'inconnu@example.test'])
async def test_personne_inconnue_rien_n_est_surveille(client, boite, qui):
    recu = json.loads(await executer('programmer', {
        'type': 'alerte_sans_reponse', 'destinataire': qui, 'date': dans(4)}))
    assert recu['success'] is False and 'aucun mail' in recu['message']
    assert (await client.get('/api/email/suivis')).json() == []


async def test_un_mail_envoye_depuis_la_conversation_est_constate_et_suivi(client, boite):
    recu = await executer('send_email', {
        'to': CLIENTE, 'subject': 'Devis', 'body': 'Bonjour', 'prevenir_sans_reponse_le': dans(4)})
    assert 'Retrouvé dans les messages envoyés' in recu and 'Réponse surveillée' in recu
    assert len((await client.get('/api/email/suivis')).json()) == 1


async def test_la_copie_en_retard_est_attendue_avant_de_renoncer(client, boite, monkeypatch):
    monkeypatch.setattr(workspace_tools, 'ATTENTES_DE_LA_COPIE_S', (0, 0))
    trouve = boite.lire_en_tetes_suivi.return_value
    boite.lire_en_tetes_suivi.side_effect = [([], [], False), ([], [], False), trouve]
    recu = await executer('send_email', {
        'to': CLIENTE, 'subject': 'Devis', 'body': 'Bonjour', 'prevenir_sans_reponse_le': dans(4)})
    assert 'Réponse surveillée' in recu


async def test_une_verification_en_panne_ne_transforme_pas_l_envoi_en_erreur(client, boite):
    boite.lire_en_tetes_suivi.side_effect = TimeoutError
    recu = await executer('send_email', {
        'to': CLIENTE, 'subject': 'Devis', 'body': 'Bonjour', 'prevenir_sans_reponse_le': dans(4)})
    assert recu.startswith('Email envoye avec succes') and "n'est pas surveillée" in recu
