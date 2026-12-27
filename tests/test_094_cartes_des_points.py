"""Plusieurs points demandés ensemble, du flux simulé aux accords de la personne."""

import pytest
from app.services import changements

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import confirmer, outils, preparer
from tests.test_094_plusieurs_points import MATIN, VENDREDI, deux, lister, regler


def point(**champs):
    return 'programmer', {'type': 'point', **champs}


async def test_deux_points_dans_la_meme_phrase_deux_choix_independants(client, monkeypatch):
    demande = 'Un topo tous les matins à 7 h 30 et un autre le vendredi à 17 h.'
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(point(**MATIN), point(**VENDREDI)), outils(point(**VENDREDI)), flux_texte('Deux points à confirmer.')])
    fil = cartes['programmer']['conversation_id']
    attente = (await client.get(f'/api/chat/conversations/{fil}/confirmations')).json()['confirmations']
    assert len(attente) == 2
    assert {c['arguments']['heure'] for c in attente} == {'07:30', '17:00'}
    assert await lister(client) == []
    for c in sorted(attente, key=lambda x: x['arguments']['heure']):
        arguments = c['arguments']
        accepter = arguments['heure'] == '17:00'
        assert arguments == point(**(VENDREDI if accepter else MATIN))[1]
        r = await client.post('/api/chat/confirm-tool', json={
            'confirmation_id': c['confirmation_id'], 'approved': accepter, 'conversation_id': fil})
        assert r.status_code == 200
        assert [(p['heure'], p['jours']) for p in await lister(client)] == ([('17:00', '5')] if accepter else [])


async def test_un_point_deja_en_place_ne_redemande_pas_l_accord(client, monkeypatch):
    matin, vendredi = await deux(client)
    appels, cartes, _ = await _jouer(client, monkeypatch, 'Rajoute le topo de 17 h du vendredi.', [
        outils(point(**VENDREDI)), flux_texte('Ce point existe déjà.')])
    assert cartes == {}
    assert 'déjà' in str(appels[-1]['messages']) and 'vendredi' in str(appels[-1]['messages'])
    assert await lister(client) == [matin, vendredi]


@pytest.mark.parametrize('champs', [{'jours': '5'}, {'heure': '17:00'}, {'heure': '08:00', 'jours': '54321'}])
async def test_la_carte_montre_le_reglage_effectif_meme_par_defaut(client, monkeypatch, champs):
    _, cartes, _ = await _jouer(client, monkeypatch, 'Je voudrais mon topo du matin.', [
        outils(point(**champs)), flux_texte('À confirmer.')])
    attendu = point(heure=champs.get('heure', '08:00'), jours=''.join(sorted(champs.get('jours', '1234567'))))[1]
    assert cartes['programmer']['confirmation']['arguments'] == {**attendu, '_provenance_documents': 'sans_document'}
    assert await lister(client) == []


@pytest.mark.parametrize('champs', [{'heure': '25:30'}, {'jours': '15a'}, {'jours': '8'}, {'jours': ''}])
async def test_pas_de_carte_impossible(client, monkeypatch, champs):
    _, cartes, _ = await _jouer(client, monkeypatch, 'Je voudrais mon topo de la semaine.', [
        outils(point(**champs)), flux_texte('Dis-moi à quelle heure.')])
    assert cartes == {}
    assert await lister(client) == []


async def test_jamais_confondre_les_heures_ou_le_jour_exclu(client):
    matin = await regler(client, MATIN, jours='123467')
    vendredi = await regler(client, VENDREDI, heure='07:00')
    with pytest.raises(changements.Refus, match='Plusieurs points'):
        await preparer(quoi='point', geste='annuler', cible='le point du matin')
    with pytest.raises(changements.Refus, match='Aucun point'):
        await preparer(quoi='point', geste='annuler', cible='7 h 15')
    for cible in ('7h', 'vendredi', 'tous les vendredis', 'chaque vendredi à 7 h', '07:00'):
        carte = await preparer(quoi='point', geste='annuler', cible=cible)
        assert carte['_cible']['id'] == vendredi['id']
    carte = await preparer(quoi='point', geste='annuler', cible='tous les jours sauf le vendredi')
    assert carte['_cible']['id'] == matin['id']


async def test_ne_pas_fusionner_deux_points_entre_la_carte_et_son_accord(client):
    matin, vendredi = await deux(client)
    carte = await preparer(quoi='point', geste='modifier', cible='vendredi', heure='16:00')
    nouveau = await regler(client, VENDREDI, heure='16:00')
    assert not (await confirmer(carte))['success']
    assert await lister(client) == [matin, vendredi, nouveau]


@pytest.mark.parametrize('geste', ['annuler', 'modifier'])
async def test_un_horaire_deja_lu_se_verifie_encore_au_clic(client, geste):
    from app.models.database import get_session_context
    from app.models.entities import Programmation

    matin, vendredi = await deux(client)
    carte = await preparer(quoi='point', geste=geste, cible=vendredi['id'], heure='18:00')
    async with get_session_context() as session:
        lu = await session.get(Programmation, vendredi['id'])
        change = await regler(client, VENDREDI, heure='19:30', id=vendredi['id'])
        assert lu.heure == '17:00'
        assert 'a changé' in await changements.executer(carte, session)
    assert await lister(client) == [matin, change]
