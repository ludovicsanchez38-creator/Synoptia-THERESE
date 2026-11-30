"""Recette du parcours de note depuis une fiche du CRM."""

from io import BytesIO
from uuid import uuid4

import pytest
from app.models.entities import Task
from docx import Document
from sqlmodel import select


VTT = (
    '\ufeffWEBVTT\r\nKind: captions\r\n\r\n'
    'NOTE annotation masquée\r\n\r\n'
    '1\r\n00:00:02.500 --> 00:00:05.000 align:start\r\n'
    '<v Camille Martin>Débit de <b>20 m³/h</b> &amp; pression stabilisée.</v>\r\n\r\n'
    '00:05.000 --> 00:06.000\r\n<v Client>Reprendre l’essai jeudi.</v>\r\n'
)


@pytest.mark.asyncio
async def test_import_teams_vtt_sans_ecriture_crm(client):
    resultat = await client.post('/api/crm/transcriptions-rendez-vous', files={'fichier': ('atelier.VTT', VTT.encode())})
    assert resultat.status_code == 200
    assert resultat.json()['texte'] == (
        'Camille Martin : Débit de 20 m³/h & pression stabilisée.\nClient : Reprendre l’essai jeudi.'
    )
    assert (await client.get('/api/crm/activities')).json() == []


@pytest.mark.asyncio
async def test_import_teams_word_reutilise_lecture_document(client):
    document = Document()
    document.add_paragraph('Camille Martin')
    document.add_paragraph('Vérifier la hauteur manométrique.')
    document.add_table(rows=1, cols=1).cell(0, 0).text = 'Contrôle jeudi'
    flux = BytesIO()
    document.save(flux)
    resultat = await client.post('/api/crm/transcriptions-rendez-vous', files={'fichier': ('atelier.docx', flux.getvalue())})
    assert resultat.status_code == 200
    assert resultat.json()['texte'] == 'Camille Martin\n\nVérifier la hauteur manométrique.\n\nContrôle jeudi'


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('nom', 'contenu', 'statut'),
    [
        ('atelier.vtt', b'', 422),
        ('atelier.vtt', b'WEBVTT\n\nNOTE rien a lire', 422),
        ('atelier.vtt', b'WEBVTT\n\n00:01.000 --> 00:02.000\n\xff', 422),
        ('atelier.docx', b'document illisible', 422),
        ('atelier.vtt', b'x' * (5 * 1024 * 1024 + 1), 413),
        ('atelier.txt', b'parole', 415),
    ],
    ids=['vide', 'sans-replique', 'encodage', 'docx-invalide', 'taille', 'extension'],
)
async def test_import_refuse_un_fichier_invalide(client, nom, contenu, statut):
    resultat = await client.post('/api/crm/transcriptions-rendez-vous', files={'fichier': (nom, contenu)})
    assert resultat.status_code == statut


def note(fiche_id):
    return {
        'fiche_id': fiche_id,
        'date': '2026-11-26',
        'titre': 'Visite de l’atelier',
        'texte': 'Essai à refaire.\n\nInformations techniques\nPression relevée : 4 bar.',
        'prochaines_etapes': ['Confirmer la disponibilité du banc.'],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize('valide_le_rappel', [True, False])
async def test_la_note_datee_et_le_rappel_valide_se_rejouent_une_fois(client, db_session, valide_le_rappel):
    personne = (await client.post('/api/memory/contacts', json={'first_name': 'Camille', 'company': 'Pompes Exemple'})).json()
    entreprise = (await client.post('/api/memory/contacts', json={'company': 'Pompes Exemple'})).json()
    cible, autre = (personne, entreprise) if valide_le_rappel else (entreprise, personne)
    saisie = note(cible['id'])
    if valide_le_rappel:
        saisie['rappel'] = {'titre': 'Confirmer la disponibilité du banc.', 'date': '2026-12-03'}
    url = f'/api/crm/notes-datees/{uuid4()}'
    for _ in range(2):
        resultat = await client.put(url, json=saisie)
        assert resultat.status_code == 200
        assert resultat.json()['date_metier'] == saisie['date']
    conflit = await client.put(url, json=saisie | {'titre': 'Autre note'})
    assert conflit.status_code == 409
    historique = (await client.get('/api/crm/activities', params={'contact_id': cible['id'], 'type': 'note'})).json()
    [trace] = historique
    assert trace['title'] == saisie['titre']
    assert trace['description'] == saisie['texte']
    assert trace['date_metier'] == saisie['date']
    assert trace['prochaines_etapes'] == saisie['prochaines_etapes']
    assert (await client.get('/api/crm/activities', params={'contact_id': autre['id'], 'type': 'note'})).json() == []
    taches = (await db_session.execute(select(Task))).scalars().all()
    if valide_le_rappel:
        [tache] = taches
        assert tache.contact_id == cible['id']
        assert tache.title == saisie['rappel']['titre']
        assert tache.due_date.date().isoformat() == '2026-12-03'
    else:
        assert taches == []


@pytest.mark.asyncio
@pytest.mark.parametrize('titre', ['  ', 'Il souffre de diabète'])
async def test_rappel_invalide_ne_laissant_aucune_note(client, db_session, titre):
    fiche = (await client.post('/api/memory/contacts', json={'company': 'Pompes Exemple'})).json()
    saisie = note(fiche['id']) | {'rappel': {'titre': titre, 'date': '2026-12-03'}}
    resultat = await client.put(f'/api/crm/notes-datees/{uuid4()}', json=saisie)
    assert resultat.status_code == 422
    assert (await client.get('/api/crm/activities', params={'type': 'note'})).json() == []
    assert (await db_session.execute(select(Task))).scalars().all() == []
