"""Synthèse facultative et illustration locale des notes CRM."""

import base64
import io
import json
from uuid import uuid4

import pytest
from app.services.llm import LLMConfig, LLMProvider, Message, StreamEvent, get_llm_service
from PIL import Image, PngImagePlugin
from PIL.Image import open as ouvrir_image

_PROPOSITION = '{"resume":"Essai à refaire.","technique":"Pression de 4 bar.","prochaines_etapes":["Réserver le banc."]}'


@pytest.fixture
def modele(monkeypatch):
    service = get_llm_service()
    config = LLMConfig(LLMProvider.OLLAMA, 'modele-test')
    monkeypatch.setattr(service, 'config', config)
    appels = []

    async def flux(contexte, *, enable_grounding, config):
        appels.append((contexte, enable_grounding, config))
        yield StreamEvent(type='text', content=_PROPOSITION)

    monkeypatch.setattr(service, 'stream_response_with_tools', flux)
    return service, appels


@pytest.mark.asyncio
async def test_proposition_sur_destination_annoncee_sans_ecriture_crm(client, modele):
    service, appels = modele
    annonce = await client.get('/api/crm/syntheses-rendez-vous/destination')
    assert annonce.status_code == 200
    assert annonce.json()['fournisseur'] is None
    texte = 'Pompe à 4 bar. Réserver le banc.'
    resultat = await client.post('/api/crm/syntheses-rendez-vous', json={
        'transcription': texte, 'destination': annonce.json()['destination'],
    })
    assert resultat.status_code == 200
    assert resultat.json()['prochaines_etapes'] == ['Réserver le banc.']
    [(contexte, recherche_web, config)] = appels
    assert recherche_web is False
    assert config is service.config
    assert contexte.messages == [Message(role='user', content=texte, contient_documents=True)]
    assert (await client.get('/api/crm/activities')).json() == []


@pytest.mark.asyncio
async def test_changement_de_destination_et_cloud_sans_accord(client, modele, monkeypatch):
    service, appels = modele
    annonce = (await client.get('/api/crm/syntheses-rendez-vous/destination')).json()
    monkeypatch.setattr(service, 'config', LLMConfig(LLMProvider.OPENAI, 'modele-test'))
    demande = {'transcription': 'Pompe en essai.', 'destination': annonce.get('destination')}
    assert (await client.post('/api/crm/syntheses-rendez-vous', json=demande)).status_code == 409
    cloud = (await client.get('/api/crm/syntheses-rendez-vous/destination')).json()
    assert cloud['fournisseur'] == 'openai'
    assert (await client.post('/api/crm/syntheses-rendez-vous', json=demande | {
        'destination': cloud['destination'],
    })).status_code == 403
    assert appels == []


@pytest.mark.asyncio
async def test_proposition_cloud_exige_accord_document_et_refuse_une_reponse_incomplete(client, modele, monkeypatch):
    service, _ = modele
    config = LLMConfig(LLMProvider.OPENAI, 'modele-test')
    monkeypatch.setattr(service, 'config', config)
    accords = []
    monkeypatch.setattr(
        'app.services.syntheses_rendez_vous.exiger_accord',
        lambda finalite, fournisseur: accords.append((finalite, fournisseur)),
    )

    async def flux(contexte, *, config, enable_grounding):
        assert config is service.config and enable_grounding is False
        assert accords == [('documents', 'openai')]
        assert contexte.messages[0].contient_documents is True
        yield StreamEvent(type='text', content='{"resume":"Essai à refaire."}')

    monkeypatch.setattr(service, 'stream_response_with_tools', flux)
    annonce = (await client.get('/api/crm/syntheses-rendez-vous/destination')).json()
    reponse = await client.post('/api/crm/syntheses-rendez-vous', json={
        'transcription': 'Pompe en essai.', 'destination': annonce['destination'],
    })
    assert reponse.status_code == 502
    assert 'remplir la note à la main' in reponse.json()['message']
    assert (await client.get('/api/crm/activities')).json() == []


def image_png(couleur):
    flux = io.BytesIO()
    metadonnees = PngImagePlugin.PngInfo()
    metadonnees.add_text('Comment', 'metadonnees privees')
    Image.new('RGB', (12, 12), couleur).save(flux, 'PNG', pnginfo=metadonnees)
    return flux.getvalue()


async def _fiche(client):
    return (await client.post('/api/memory/contacts', json={'company': 'Pompes Exemple'})).json()['id']


def _note(identifiant):
    return {
        'fiche_id': identifiant, 'date': '2026-11-26', 'titre': 'Visite',
        'texte': 'Vérifier le plan.', 'prochaines_etapes': ['Réserver le banc.'],
        'rappel': {'titre': 'Réserver le banc.', 'date': '2026-12-03'},
    }


@pytest.mark.asyncio
async def test_illustration_liee_a_la_note_et_a_sa_correction(client):
    identifiant = await _fiche(client)
    note_id = str(uuid4())
    url = f'/api/crm/notes-datees/{note_id}/avec-image'
    saisie = json.dumps(_note(identifiant))
    image = image_png('red')
    for _ in range(2):
        resultat = await client.put(url, data={'saisie': saisie}, files={'image': ('croquis.png', image)})
        assert resultat.status_code == 200
        assert resultat.json()['avec_illustration'] is True
        assert 'metadonnees privees' not in resultat.text
    conflit = await client.put(url, data={'saisie': saisie}, files={'image': ('croquis.png', image_png('blue'))})
    assert conflit.status_code == 409
    [trace] = (await client.get('/api/crm/activities', params={'contact_id': identifiant, 'type': 'note'})).json()
    assert trace['avec_illustration'] is True
    reponse = await client.get(f'/api/crm/activities/{note_id}/illustration')
    assert reponse.status_code == 200
    assert reponse.headers['content-type'] == 'image/webp'
    assert reponse.headers['cache-control'] == 'no-store'
    assert b'metadonnees privees' not in reponse.content
    assert base64.b64encode(reponse.content).decode() not in str(trace)
    with ouvrir_image(io.BytesIO(reponse.content)) as illustration:
        assert illustration.size == (12, 12)
    [rappel] = (await client.get('/api/tasks', params={'contact_id': identifiant})).json()
    assert rappel['title'] == 'Réserver le banc.'

    correction = await client.post(f'/api/crm/activities/{note_id}/correction', json={'description': 'Vérifier la cote.'})
    assert correction.status_code == 200
    assert correction.json()['avec_illustration'] is True
    image_corrigee = await client.get(f"/api/crm/activities/{correction.json()['id']}/illustration")
    assert image_corrigee.content == reponse.content
    assert (await client.get(f'/api/crm/activities/{uuid4()}/illustration')).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(('cas', 'statut'), [('svg', 415), ('tronque', 415), ('taille', 413)])
async def test_image_invalide_sans_note_ni_rappel(client, cas, statut):
    images = {
        'svg': b'<svg xmlns="http://www.w3.org/2000/svg"/>',
        'tronque': b'\x89PNG\r\n\x1a\n tronque',
    }
    image = b'a' * (10 * 1024 * 1024 + 1) if cas == 'taille' else images[cas]
    fiche = await _fiche(client)
    resultat = await client.put(
        f'/api/crm/notes-datees/{uuid4()}/avec-image',
        data={'saisie': json.dumps(_note(fiche))},
        files={'image': ('croquis.png', image)},
    )
    assert resultat.status_code == statut
    assert (await client.get('/api/crm/activities', params={'contact_id': fiche, 'type': 'note'})).json() == []
    assert (await client.get('/api/tasks', params={'contact_id': fiche})).json() == []


@pytest.mark.asyncio
async def test_image_preparee_pendant_une_restauration_ne_cree_pas_la_note(client, monkeypatch):
    from app.routers import crm
    from app.services import memory_tools

    generation = 0

    def preparation(source):
        nonlocal generation
        generation += 1
        return image_png('red')

    monkeypatch.setattr(crm, 'preparer_illustration', preparation)
    monkeypatch.setattr(memory_tools, 'generation_des_donnees', lambda: generation)
    fiche = await _fiche(client)
    resultat = await client.put(
        f'/api/crm/notes-datees/{uuid4()}/avec-image',
        data={'saisie': json.dumps(_note(fiche))},
        files={'image': ('croquis.png', image_png('red'))},
    )
    assert resultat.status_code == 409
    assert (await client.get('/api/crm/activities', params={'contact_id': fiche, 'type': 'note'})).json() == []
    assert (await client.get('/api/tasks', params={'contact_id': fiche})).json() == []
