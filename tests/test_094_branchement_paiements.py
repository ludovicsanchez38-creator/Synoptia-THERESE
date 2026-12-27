"""Branchement seul. Le module des paiements est joué par un double, aucune facture n’est émise."""

import json
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from app.services import changements

MODULE = 'app.services.changements_paiements'


def charger():
    return SimpleNamespace(**runpy.run_path(changements.__file__))


async def test_seule_la_carte_de_paiement_validee_appelle_le_metier(monkeypatch):
    metier = SimpleNamespace(
        PROPRIETES={'champ_paiement': {'type': 'string'}},
        preparer=AsyncMock(return_value=changements._Carte(
            'Facture de démonstration', {'id': 'f1'}, 'reste dû 800 €', 'reste dû 300 €', valeurs={'regle': 500})),
        faire=AsyncMock(return_value='Règlement enregistré.'),
    )
    monkeypatch.setitem(sys.modules, MODULE, metier)
    outil = charger()
    assert 'paiement' in outil.PROPRIETES['quoi']['enum']
    assert outil.PROPRIETES['champ_paiement'] == {'type': 'string'}
    assert 'Enregistrer un règlement de facture avec modifier, quoi=paiement.' in outil.DESCRIPTION
    arguments = {'quoi': 'paiement', 'geste': 'modifier', 'cible': 'f1', 'champ_paiement': '500'}
    for interdit in ('annuler', 'terminer'):
        with pytest.raises(outil.Refus, match='modifier'):
            await outil.preparer({**arguments, 'geste': interdit}, None, 'fil')
    metier.preparer.assert_not_awaited()
    carte = await outil.preparer(arguments, None, 'fil', 'project', 'atelier')
    metier.preparer.assert_awaited_once_with(
        arguments, 'modifier', None, SimpleNamespace(conversation_id='fil', scope='project', scope_id='atelier'))
    assert carte['_cible'] == {'quoi': 'paiement', 'id': 'f1'}
    assert carte['avant'] == 'reste dû 800 €' and carte['apres'] == 'reste dû 300 €'
    for interdit in ('annuler', 'terminer'):
        assert not json.loads(await outil.executer({**carte, 'geste': interdit}, None))['success']
    metier.faire.assert_not_awaited()
    assert json.loads(await outil.executer(carte, None)) == {'success': True, 'message': 'Règlement enregistré.'}
    metier.faire.assert_awaited_once_with('modifier', carte['_cible'], {'regle': 500}, carte, None)


async def test_le_paiement_indisponible_ne_se_propose_pas(monkeypatch):
    monkeypatch.setitem(sys.modules, MODULE, None)
    outil = charger()
    assert 'paiement' not in outil.PROPRIETES['quoi']['enum']
    assert 'quoi=paiement' not in outil.DESCRIPTION
    with pytest.raises(outil.Refus):
        await outil.preparer({'quoi': 'paiement', 'geste': 'modifier', 'cible': 'f1'}, None, 'fil')
    assert not json.loads(await outil.executer({'_cible': {'quoi': 'paiement', 'id': 'f1'}, 'geste': 'modifier'}, None))['success']


def test_une_erreur_interne_du_metier_reste_visible():
    from importlib import import_module

    def importer(nom, *args, **kwargs):
        if nom == MODULE:
            raise ModuleNotFoundError('Dépendance du métier absente', name='dependance_du_metier')
        return import_module(nom, *args, **kwargs)

    with patch('importlib.import_module', importer), pytest.raises(ModuleNotFoundError, match='Dépendance du métier absente'):
        charger()
