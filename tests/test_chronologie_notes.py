"""Une saisie tardive conserve la place de l’échange dans l’historique."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.models.entities import Activity, Contact


@pytest.mark.asyncio
@pytest.mark.parametrize('lecture', ['crm', 'fiche_modele'])
async def test_note_datee_classee_au_jour_de_lechange(client, db_session, lecture):
    fiche = Contact(first_name='Camille')
    db_session.add(fiche)
    db_session.add_all(
        Activity(
            contact_id=fiche.id,
            type='call',
            title=f'Appel du {jour}',
            created_at=datetime(2026, 11, jour, 11, tzinfo=UTC),
        )
        for jour in range(20, 26)
    )
    await db_session.commit()

    for titre, jour in [('Visite récente', 26), ('Appel ancien saisi après coup', 19)]:
        saisie = await client.put(f'/api/crm/notes-datees/{uuid4()}', json={
            'fiche_id': fiche.id,
            'date': f'2026-11-{jour}',
            'titre': titre,
            'texte': 'Le banc de mesure est disponible.',
        })
        assert saisie.status_code == 200
        assert saisie.json()['date_metier'] == f'2026-11-{jour}'

    if lecture == 'crm':
        reponse = await client.get('/api/crm/activities', params={'contact_id': fiche.id, 'limit': 5})
        assert reponse.status_code == 200
        traces = reponse.json()
        titres = [trace['title'] for trace in traces]
    else:
        reponse = await client.get(f'/api/memory/contacts/{fiche.id}/fiche')
        assert reponse.status_code == 200
        traces = reponse.json()['traces']
        titres = [trace['titre'] for trace in traces]
    assert titres == ['Visite récente', 'Appel du 25', 'Appel du 24', 'Appel du 23', 'Appel du 22']
    assert traces[0]['date_metier'] == '2026-11-26'

    if lecture == 'crm':
        suite = await client.get('/api/crm/activities', params={
            'contact_id': fiche.id, 'skip': 5, 'limit': 5,
        })
        assert suite.status_code == 200
        assert [trace['title'] for trace in suite.json()] == [
            'Appel du 21', 'Appel du 20', 'Appel ancien saisi après coup',
        ]
