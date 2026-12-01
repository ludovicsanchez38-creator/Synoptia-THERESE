"""Le pont agenda se borne aux copies locales explicitement accordées."""

import asyncio
from datetime import datetime

import pytest
from app.models import database
from app.models.entities import Calendar, CalendarEvent, Project

from tests.test_api_bot_contacts import BUREAU, GESTION, ouvrir_acces
from tests.test_api_bot_contacts import client_bot as client_bot

AGENDA = '/api/bot/v1/agenda'
FENETRE = {'debut': '2026-03-28', 'fin': '2026-03-31'}


def accord(bot, *calendriers):
    activation = bot.post(GESTION, headers=BUREAU, json={
        'portees': ['agenda:lire'], 'calendriers': list(calendriers),
    })
    assert activation.status_code == 201
    ids = activation.json()['calendriers']
    assert len(ids) == len(calendriers) and all(id.startswith('calendrier:') for id in ids)
    assert set(ids).isdisjoint(calendriers)
    return {'X-Therese-Token': activation.json()['jeton']}


def enregistrer(*objets):
    async def peupler():
        async with database.get_session_context() as session:
            session.add_all(objets)
    asyncio.run(peupler())


def evenement(id, calendrier, jour, **autres):
    return CalendarEvent(id=id, calendar_id=calendrier, summary=id,
                         start_datetime=datetime(2026, 3, jour, 11),
                         end_datetime=datetime(2026, 3, jour, 12), **autres)


def test_agenda_local_projette_un_jour_entier_et_des_occurrences_distinctes(bot):
    enregistrer(Calendar(id='local', summary='Local'), Calendar(id='prive', summary='Privé'),
               Project(id='dossier-fictif', name='Dossier fictif'))
    enregistrer(
        evenement('serie', 'local', 27, recurrence='["RRULE:FREQ=DAILY;COUNT=4"]'),
        evenement('autre-calendrier', 'prive', 28),
        evenement('autre-dossier', 'local', 28, project_id='dossier-fictif'),
        evenement('hors-fenetre', 'local', 31),
        evenement('annule', 'local', 29, status='cancelled'),
        CalendarEvent(id='journée', calendar_id='local', summary='Salon', all_day=True,
                      start_date='2026-03-29', end_date='2026-03-29'),
    )
    jeton = accord(bot, 'local')
    resultat = bot.get(AGENDA, headers=jeton, params=FENETRE)
    assert resultat.status_code == 200
    assert resultat.json()['tronque'] is False
    evenements = resultat.json()['evenements']
    assert {e['titre'] for e in evenements} == {'serie', 'Salon', 'annule'}
    dates = {e['titre']: e for e in evenements}
    assert dates['Salon']['journee'] is True
    assert dates['Salon']['debut'] == '2026-03-29'
    assert dates['Salon']['fin'] == '2026-03-30'
    assert dates['annule']['statut'] == 'cancelled'
    serie = [e for e in evenements if e['titre'] == 'serie']
    assert [e['debut'] for e in serie] == [
        '2026-03-28T11:00:00+01:00', '2026-03-29T11:00:00+02:00', '2026-03-30T11:00:00+02:00',
    ]
    assert len({e['id'] for e in serie}) == 3
    rotation = bot.post(f'{GESTION}/renouveler', headers=BUREAU)
    assert rotation.status_code == 200
    nouveau = {'X-Therese-Token': rotation.json()['jeton']}
    assert bot.get(AGENDA, headers=jeton, params=FENETRE).status_code == 401
    assert bot.get(AGENDA, headers=nouveau, params=FENETRE).json() == resultat.json()


def test_cache_externe_partiel_et_limite_sans_appel_fournisseur(bot, monkeypatch):
    from app.services.calendar.caldav_provider import CalDAVProvider

    async def fournisseur_interdit(*_arguments, **_mots):
        pytest.fail('Aucun fournisseur ne doit être interrogé par le Bot.')

    monkeypatch.setattr(CalDAVProvider, 'list_events', fournisseur_interdit)
    source = 'agenda-technique@example.invalid'
    enregistrer(Calendar(id=source, summary='Externe', provider='caldav'))
    enregistrer(*(evenement(f'evenement-{i:02}', source, 29) for i in range(52)))
    reponse = bot.get(AGENDA, headers=accord(bot, source), params=FENETRE)
    assert reponse.status_code == 200
    assert reponse.json()['tronque'] is True
    assert [e['id'] for e in reponse.json()['evenements']] == [f'evenement-{i:02}' for i in range(50)]
    assert source not in reponse.text
    assert len({e['calendrier_id'] for e in reponse.json()['evenements']}) == 1
    assert source not in bot.get(GESTION, headers=BUREAU).text


def test_portee_et_sources_explicites(bot):
    jeton = ouvrir_acces(bot)
    assert bot.get(AGENDA, params=FENETRE, headers=jeton).status_code == 403
    assert bot.delete(GESTION, headers=BUREAU).status_code == 200
    assert bot.post(GESTION, headers=BUREAU, json={'portees': ['agenda:lire']}).status_code == 422
    assert bot.post(GESTION, headers=BUREAU, json={
        'portees': ['agenda:lire'], 'calendriers': ['inconnu'],
    }).status_code == 404
    enregistrer(Calendar(id='externe', summary='Externe', provider='caldav'))
    jeton = accord(bot, 'externe')
    indisponible = bot.get(AGENDA, headers=jeton, params=FENETRE)
    assert indisponible.status_code == 503
    assert indisponible.json()['code'] == 'AGENDA_INDISPONIBLE'


@pytest.mark.parametrize('parametres', [
    {'debut': '2026-03-29', 'fin': '2026-03-29'},
    {'debut': '2026-03-28', 'fin': '2026-04-05'},
    {'debut': '2026-03-28T00:00:00Z', 'fin': '2026-03-30'},
])
def test_fenetre_invalide(bot, parametres):
    enregistrer(Calendar(id='local', summary='Local'))
    reponse = bot.get(AGENDA, headers=accord(bot, 'local'), params=parametres)
    assert reponse.status_code == 422
    assert reponse.json()['code'] == 'CHAMPS_INVALIDES'
