"""Le matin et le vendredi, du réglage à la relecture du fil. Données inventées."""

import asyncio
import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from app.main import app
from app.models.database import get_session_context
from app.models.entities import Conversation, Message, Notification
from app.services import changements, programmations
from app.services.tool_selection import domaines_demandes
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, confirmer, outils, preparer
from tests.test_093_corriger_un_rappel_du_poste import _local, _relu
from tests.test_093_rappels_relus import executer
from tests.test_chat_tool_confirmation import _parse_chunks

BASE = '/api/programmations'
MATIN = {'heure': '07:30', 'jours': '1234567'}
VENDREDI = {'heure': '17:00', 'jours': '5'}


async def regler(client, reglage, **champs):
    reponse = await client.put(f'{BASE}/point', json={**reglage, **champs})
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


async def lister(client):
    return (await client.get(BASE)).json()


async def deux(client):
    return await regler(client, MATIN), await regler(client, VENDREDI)


async def maintenant(client, identifiant):
    return await client.post(f'{BASE}/point/maintenant', params={'programmation_id': identifiant})


async def test_ajouter_modifier_arreter_seulement_le_vendredi(client):
    matin, vendredi = await deux(client)
    assert matin['id'] != vendredi['id']
    assert await lister(client) == [matin, vendredi]
    change = await regler(client, VENDREDI, id=vendredi['id'], heure='18:15', jours='554')
    assert (change['id'], change['jours'], change['heure']) == (vendredi['id'], '45', '18:15')
    assert await lister(client) == [matin, change]
    assert (await client.delete(f"{BASE}/{vendredi['id']}")).status_code == 200
    assert (await client.put(f'{BASE}/point', json={**VENDREDI, 'id': vendredi['id']})).status_code == 404
    assert await lister(client) == [matin]


async def test_meme_reglage_deux_fois_ne_rearme_pas_le_point(client):
    matin, vendredi = await deux(client)
    assert await regler(client, MATIN, jours='7654321') == matin
    assert (await client.put(f'{BASE}/point', json={**MATIN, 'id': vendredi['id']})).status_code == 409
    assert await lister(client) == [matin, vendredi]


async def test_deux_clics_simultanes_ne_font_qu_un_ajout(client):
    # Le client de la suite enveloppe un client synchrone. Deux appels vraiment simultanés ici.
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver') as ecran:
        points = await asyncio.gather(regler(ecran, MATIN), regler(ecran, MATIN))
    assert points[0] == points[1]
    assert await lister(client) == [points[0]]


async def test_pas_de_point_sur_un_rappel(client):
    reponse = await client.post(f'{BASE}/rappels', json={'texte': 'Confirmer', 'le': '2099-12-01', 'heure': '16:00'})
    rappel = reponse.json()
    assert (await client.put(f'{BASE}/point', json={**MATIN, 'id': rappel['id']})).status_code == 404
    assert (await maintenant(client, rappel['id'])).status_code == 404
    assert await lister(client) == [rappel]


async def test_voir_maintenant_et_reprendre_le_bon_fil(client):
    matin, vendredi = await deux(client)
    with patch('app.routers.programmations.composer_le_point', side_effect=AssertionError('choix requis')):
        assert (await client.post(f'{BASE}/point/maintenant')).status_code == 409
        assert (await maintenant(client, 'absent')).status_code == 404
    fil = (await maintenant(client, vendredi['id'])).json()['conversation_id']
    assert await lister(client) == [matin, {**vendredi, 'conversation_id': fil}]
    autre = (await maintenant(client, matin['id'])).json()['conversation_id']
    assert fil != autre
    assert (await client.delete(f"{BASE}/{vendredi['id']}")).status_code == 200
    assert (await maintenant(client, vendredi['id'])).status_code == 404
    repris = await regler(client, VENDREDI)
    assert (await maintenant(client, repris['id'])).json()['conversation_id'] == fil


async def test_arrete_pendant_le_point_immediat_pas_de_message(client, monkeypatch):
    matin, vendredi = await deux(client)

    async def composer(*args):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver') as ecran:
            assert (await ecran.delete(f"{BASE}/{vendredi['id']}")).status_code == 200
        return 'Trop tard.'

    monkeypatch.setattr('app.routers.programmations.composer_le_point', composer)
    assert (await maintenant(client, vendredi['id'])).status_code == 404
    assert await lister(client) == [matin]
    async with get_session_context() as session:
        assert (await session.execute(select(Message))).scalars().all() == []


async def test_le_vendredi_au_reveil_un_rattrapage_par_point_dans_son_fil(client):
    async with get_session_context() as session:
        for reglage in (MATIN, VENDREDI):
            await programmations.regler_le_point(session, **reglage, maintenant=datetime(2026, 12, 14))
            await session.flush()
    with patch('app.services.llm.get_llm_service', side_effect=AssertionError('aucun service d’IA')):
        assert await programmations.passer_les_echeances(datetime(2026, 12, 25, 19)) == 2
        assert await programmations.passer_les_echeances(datetime(2026, 12, 25, 19, 1)) == 0
        assert await programmations.passer_les_echeances(datetime(2026, 12, 26, 8)) == 1
    async with get_session_context() as session:
        fils = {c.title: c.id for c in (await session.execute(select(Conversation))).scalars()}
        assert set(fils) == {'Point du matin', 'Point du soir'}
        messages = (await session.execute(select(Message))).scalars().all()
        assert sum(m.conversation_id == fils['Point du matin'] for m in messages) == 4
        assert sum(m.conversation_id == fils['Point du soir'] for m in messages) == 2
        notifications = (await session.execute(select(Notification))).scalars().all()
        assert len(notifications) == 3 and {n.action_url for n in notifications} == {f'/conversations/{f}' for f in fils.values()}


async def test_la_liste_donne_chaque_frequence_heure_et_identifiant(client):
    matin, vendredi = await deux(client)
    lu = json.loads(await executer('list_tasks', {}))
    assert lu['points_programmes'] == [
        {'id': p['id'], 'jours': p['jours_en_clair'], 'heure': p['heure'], 'prochain_passage': p['prochaine_en_clair']}
        for p in (matin, vendredi)]
    assert 'point_qui_revient' not in lu
    assert 'points_programmes' not in json.loads(await executer('list_tasks', {'status': 'done'}))


@pytest.mark.parametrize('cible', ['point du vendredi', '17 h', 'point du soir'])
async def test_arreter_par_son_jour_ou_son_heure(client, cible):
    matin, vendredi = await deux(client)
    carte = await preparer(quoi='point', geste='annuler', cible=cible)
    assert carte['avant'] == 'le vendredi à 17\u00a0h'
    assert carte['_cible']['id'] == vendredi['id']
    assert (await confirmer(carte))['success']
    assert await lister(client) == [matin]


@pytest.mark.parametrize('cible', ['point', 'mon point', 'point du jeudi', 'identifiant-inconnu', ''])
async def test_le_doute_ne_choisit_pas_le_premier(client, cible):
    matin, vendredi = await deux(client)
    with pytest.raises(changements.Refus) as refus:
        await preparer(quoi='point', geste='annuler', cible=cible)
    assert matin['id'] in str(refus.value) and vendredi['id'] in str(refus.value)
    assert await lister(client) == [matin, vendredi]


async def test_changer_seulement_les_jours_et_refuser_une_carte_perimee(client):
    matin, vendredi = await deux(client)
    annuler = await preparer(quoi='point', geste='annuler', cible=vendredi['id'])
    carte = await preparer(quoi='point', geste='modifier', cible=vendredi['id'], jours='24')
    assert carte['avant'] == 'le vendredi à 17\u00a0h' and carte['apres'] == 'le mardi et jeudi à 17\u00a0h'
    assert (await confirmer(carte))['success']
    assert not (await confirmer(annuler))['success']
    assert not (await confirmer(carte))['success']
    avant, apres = await lister(client)
    assert avant == matin and (apres['jours'], apres['heure'], apres['id']) == ('24', '17:00', vendredi['id'])


@pytest.mark.parametrize('champs', [{'jours': '8'}, {'jours': ''}, {'heure': '24:00'}, {'date': '2027-01-05'}, MATIN])
async def test_ne_pas_proposer_un_changement_impossible_ou_un_doublon(client, champs):
    matin, vendredi = await deux(client)
    with pytest.raises(changements.Refus):
        await preparer(quoi='point', geste='modifier', cible=vendredi['id'], **champs)
    assert await lister(client) == [matin, vendredi]


async def test_conversation_ajouter_puis_decaler_avec_les_deux_accords(client, monkeypatch):
    matin = await regler(client, MATIN)
    appels, cartes, _ = await _jouer(client, monkeypatch, 'Et un autre topo à 17 h le vendredi', [
        outils(('programmer', {'type': 'point', **VENDREDI})), flux_texte('Confirme le vendredi.')])
    assert await lister(client) == [matin]
    assert 'Un seul point existe' not in str(appels[0]['messages'])
    carte = cartes['programmer']
    assert carte['confirmation']['arguments'].items() >= VENDREDI.items()
    oui = await client.post('/api/chat/confirm-tool', json={
        'confirmation_id': carte['confirmation']['confirmation_id'], 'approved': True, 'conversation_id': carte['conversation_id']})
    assert oui.status_code == 200 and 'vendredi' in oui.json()['result'] and 'remplace' not in oui.json()['result']
    premier, vendredi = await lister(client)
    assert premier == matin
    _, cartes, _ = await _jouer(client, monkeypatch, 'Décale le point du vendredi à 18 h.', [
        outils((OUTIL, {'quoi': 'point', 'geste': 'modifier', 'cible': 'vendredi', 'heure': '18:00'})), flux_texte('Confirme le changement.')])
    carte = cartes[OUTIL]
    assert carte['confirmation']['arguments']['apres'] == 'le vendredi à 18\u00a0h'
    assert await lister(client) == [matin, vendredi]
    oui = await client.post('/api/chat/confirm-tool', json={
        'confirmation_id': carte['confirmation']['confirmation_id'], 'approved': True, 'conversation_id': carte['conversation_id']})
    assert oui.status_code == 200 and 'vendredi' in oui.json()['result']
    avant, apres = await lister(client)
    assert avant == matin and apres['id'] == vendredi['id'] and apres['heure'] == '18:00'


async def test_carte_non_validee_ne_designe_pas_un_autre_point(client, monkeypatch):
    matin = await regler(client, MATIN)
    fil = await _local(client, 'Fais-moi un point chaque vendredi à 17 h')
    relu = await _relu(client, monkeypatch, fil, 'Finalement plutôt à 18 h')
    assert 'le vendredi à 17:00' in relu and 'non validée' in relu and matin['id'] not in relu


async def test_la_carte_du_fil_suit_le_point_regle_meme_si_l_heure_a_change(client, monkeypatch):
    matin = await regler(client, MATIN)
    r = await client.post('/api/chat/send', json={'message': 'Ajoute un autre point chaque vendredi à 17 h', 'stream': True, 'locale_seulement': True})
    assert r.status_code == 200, r.text
    fin = _parse_chunks(r.text.splitlines())[-1]
    assert fin['carte_locale'].items() >= {'type': 'point', **VENDREDI}.items()
    assert await lister(client) == [matin]
    vendredi = await regler(client, VENDREDI, heure='17:30', message_id=fin['message_id'])
    await regler(client, VENDREDI, heure='18:00', id=vendredi['id'])
    relu = await _relu(client, monkeypatch, fin['conversation_id'], 'Finalement plutôt à 19 h')
    assert f"identifiant {vendredi['id']}" in relu and 'le vendredi à 18:00' in relu and matin['id'] not in relu
    assert 'modifier_ou_annuler' in relu
    await client.delete(f"{BASE}/{vendredi['id']}")
    arrete = await _relu(client, monkeypatch, fin['conversation_id'], 'Et ce point ?')
    assert 'arrêté' in arrete and matin['id'] not in arrete


@pytest.mark.parametrize('phrase', ['Décale le point du vendredi', 'Arrête le point du matin', 'Quels sont mes points programmés ?'])
def test_outils_locaux_des_points(phrase):
    groupes = domaines_demandes([SimpleNamespace(role='user', content=phrase)])
    assert {'programmation', 'taches', 'changement'} <= groupes
