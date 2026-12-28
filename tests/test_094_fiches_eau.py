"""j-integration-012. Distinguer l’ouvrage de la personne jusque dans la fiche relue."""

import pytest
from app.services.memory_card_security import message_refus, motif_sensible

from tests.test_p159_contexte_transmis import _evenements
from tests.test_r2_3_outil import fournisseur  # noqa: F401


@pytest.mark.parametrize('fait', [
    'La commune gère la station de traitement.',
    'Le diagnostic du réseau est à refaire.',
    'Le syndicat mixte prévoit un diagnostic de ses réseaux.',
    'La station de traitement des eaux usées dépend de la commune.',
])
async def test_retenir_un_ouvrage_depuis_le_fil(client, fournisseur, fait):  # noqa: F811
    fournisseur[1].append(dict(kind='fait', title='Bassin', subject='bassin', content=fait))
    reponse = await client.post('/api/chat/send', json={'message': 'Retiens ceci. ' + fait, 'stream': True})
    assert reponse.status_code == 200
    evenements = _evenements(reponse.text)
    recus = [e['receipt'] for e in evenements if e['type'] == 'memory_receipt']
    fiches = (await client.get('/api/memory/cards')).json()['items']
    assert len(fiches) == len(recus) == 1
    assert fiches[0]['content'] == fait
    assert fiches[0]['id'] == recus[0]['id']


@pytest.mark.parametrize(('texte', 'categorie'), [
    ('La station de traitement ferme. Paul est adhérent CGT.', 'syndicale'),
    ('Diagnostic du réseau et diagnostic de dépression chez Paul.', 'santé'),
    ('Paul suit un traitement à la station de traitement.', 'santé'),
    ('Station de traitement de l’asthme', 'santé'),
    ('Diagnostic du réseau veineux de Paul.', 'santé'),
    ('Son diagnostic. Le réseau est neuf.', 'santé'),
    ('La station de traitement est ouverte. Elle a reçu un diagnostic.', 'santé'),
    ('Le diagnostic du réseau concerne un syndiqué.', 'syndicale'),
])
def test_un_ouvrage_ne_neutralise_aucune_autre_information(texte, categorie):
    motif = motif_sensible(texte)
    assert motif and categorie in motif
    refus = message_refus(texte)
    assert refus and categorie in refus and texte not in refus


# Tournures écrites après le correctif. Les sujets, les objets et le nombre varient.
@pytest.mark.parametrize('texte', [
    'À partir de lundi les deux stations de traitement changent de responsable.',
    'La régie reprend le traitement des eaux pluviales.',
    'Nos stations de traitement des eaux desservent trois villages.',
    'Chaque printemps il faut diagnostiquer nos réseaux d’assainissement.',
    'Les diagnostics de chaque réseau communal se font en régie.',
    'Le diagnostic de notre réseau de distribution accompagne le devis.',
])
def test_objet_technique_du_journal_et_des_fiches(texte):
    from app.services.action_journal import verifier_texte
    assert motif_sensible(texte) is None
    verifier_texte('Bassin', texte, None)


@pytest.mark.parametrize(('champ', 'valeur'), [
    ('demande', 'Il suit son traitement.'),
    ('title', 'Adhérent CGT'),
    ('subject', 'Traitement de Paul'),
    ('reason', 'Diagnostic du réseau artériel.'),
    ('content', 'Il a reçu un diagnostic de dépression.'),
])
async def test_refus_sans_fiche_ni_recu(client, fournisseur, champ, valeur):  # noqa: F811
    fait = 'Les stations de traitement desservent trois villages.'
    action = dict(kind='fait', title='Bassin', subject='bassin', content=fait)
    demande = 'Retiens ceci. ' + fait
    if champ == 'demande':
        demande += ' ' + valeur
    else:
        action[champ] = valeur
    fournisseur[1].append(action)
    reponse = await client.post('/api/chat/send', json={'message': demande, 'stream': True})
    assert reponse.status_code == 200
    evenements = _evenements(reponse.text)
    assert not any(e['type'] == 'memory_receipt' for e in evenements)
    assert any('donnée sensible' in e.get('content', '') for e in evenements)
    assert (await client.get('/api/memory/cards')).json()['items'] == []


@pytest.mark.parametrize('texte', [
    'Le diagnostic du réseau aura lieu la semaine prochaine.',
    'Diagnostic du réseau avant les travaux.',
    'Le diagnostic des réseaux est prévu pour le 4 janvier.',
    'Diagnostic du réseau à refaire en février.',
    'La station de traitement de la commune ferme vendredi.',
])
def test_calendrier_des_ouvrages(texte):
    assert motif_sensible(texte) is None


@pytest.mark.parametrize('texte', [
    'Station de traitement hormonal de Paul.',
    'Station de traitement par insuline.',
    'Diagnostic du réseau lymphatique.',
    'Diagnostic du réseau sanguin de ma cliente.',
])
def test_un_complement_medical_reste_prive(texte):
    assert motif_sensible(texte) == 'une information de santé'
