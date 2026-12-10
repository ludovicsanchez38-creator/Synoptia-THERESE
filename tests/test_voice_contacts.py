from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest
from app.models.entities import Contact
from app.services import voice_local


@pytest.mark.asyncio
async def test_la_route_rend_une_liste_vide_quand_turbo_est_inactif(client):
    reponse = await client.get('/api/voice/local/contact-names')
    assert reponse.status_code == 200
    assert reponse.json() == {'noms': []}


@pytest.mark.asyncio
async def test_la_liste_affiche_les_noms_reserves_a_turbo(client, monkeypatch, tmp_path):
    from app.services import voice_contacts

    noms = AsyncMock(return_value=['Zoé Li'])
    monkeypatch.setattr(voice_local, 'active_whisper_model', lambda: 'turbo')
    monkeypatch.setattr(voice_local, 'whisper_snapshot', lambda _modele: tmp_path)
    monkeypatch.setattr(voice_contacts, 'noms_recents', noms)
    reponse = await client.get('/api/voice/local/contact-names')
    assert reponse.status_code == 200
    assert reponse.json() == {'noms': ['Zoé Li']}
    noms.assert_awaited_once()


@pytest.mark.asyncio
async def test_les_noms_recents_globalement_visibles_sont_dedoublonnes(db_session, monkeypatch, tmp_path):
    from app.services import voice_contacts

    def compter(texte):
        return len(texte.split())

    monkeypatch.setattr(voice_contacts, '_compter_jetons', lambda _fichier: compter)
    maintenant = datetime.now(UTC)
    db_session.add_all([
        Contact(first_name=' Zoé ', last_name=' Li ', email='courriel-sentinelle@example.invalid', updated_at=maintenant),
        Contact(first_name='ZOÉ', last_name='LI', updated_at=maintenant - timedelta(days=1)),
        Contact(company='Maison Pinson', notes='notes sentinelle', updated_at=maintenant - timedelta(days=2)),
        Contact(first_name='Nom de projet', scope='project', scope_id='fictif', updated_at=maintenant),
        Contact(first_name='<|endoftext|>', updated_at=maintenant),
        *[Contact(first_name=f'Contact {i}', updated_at=maintenant - timedelta(days=i+3)) for i in range(50)],
    ])
    await db_session.commit()

    noms = await voice_contacts.noms_recents(db_session, tmp_path)
    assert noms[:3] == ['Zoé Li', 'Maison Pinson', 'Contact 0']
    assert len(noms) == 40
    assert 'Contact 38' not in noms


@pytest.mark.asyncio
async def test_le_budget_de_jetons_ecarte_un_nom_entier(db_session, monkeypatch, tmp_path):
    from app.services import voice_contacts

    monkeypatch.setattr(voice_contacts, '_compter_jetons', lambda _fichier: len)
    maintenant = datetime.now(UTC)
    db_session.add_all([
        Contact(first_name='É' * 221, updated_at=maintenant),
        Contact(first_name='Inès', updated_at=maintenant - timedelta(days=1)),
    ])
    await db_session.commit()

    assert await voice_contacts.noms_recents(db_session, tmp_path) == ['É' * 221]


@pytest.mark.asyncio
@pytest.mark.parametrize('modele', ['turbo', 'small', 'base', 'tiny', 'parakeet'])
async def test_la_route_ne_lit_et_ne_transmet_les_noms_qu_a_turbo(client, monkeypatch, tmp_path, modele):
    from app.services import voice_contacts

    noms = AsyncMock(return_value=['Zoé Li'])
    transcrire = Mock(return_value='Brouillon fictif')
    monkeypatch.setattr(voice_local, 'stt_available', lambda: True)
    monkeypatch.setattr(voice_local, 'active_whisper_model', lambda: modele)
    monkeypatch.setattr(voice_local, 'get_setup_state', lambda: {'state': 'idle'})
    monkeypatch.setattr(voice_local, 'whisper_snapshot', lambda _modele: tmp_path)
    monkeypatch.setattr(voice_contacts, 'noms_recents', noms)
    monkeypatch.setattr(voice_local, 'transcribe_local', transcrire)

    reponse = await client.post('/api/voice/local/transcribe', files={
        'audio': ('prise.webm', b'audio fictif', 'audio/webm'),
    })
    assert reponse.status_code == 200
    assert reponse.json()['text'] == 'Brouillon fictif'
    assert transcrire.call_args.kwargs['model_size'] == modele
    if modele == 'turbo':
        noms.assert_awaited_once()
        assert transcrire.call_args.kwargs['contact_names'] == ['Zoé Li']
    else:
        noms.assert_not_awaited()
        assert 'contact_names' not in transcrire.call_args.kwargs
