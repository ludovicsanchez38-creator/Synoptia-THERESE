import { expect, it } from 'vitest';
import { installLocalStorageStub } from '../test/localStorage-stub';
import { CLE_DES_MODELES, choixEffectif, lireLesModeles } from './fournisseursDuBoard';

it('un modèle Mistral Large 4 gardé sur ce poste ne retombe pas sur la préversion', () => {
  installLocalStorageStub();
  const ancien = 'mistral-large-4';
  const large = 'mistral-large-4-0';
  const flash = 'mistral-5-0-flash';
  localStorage.setItem(CLE_DES_MODELES, JSON.stringify({
    pragmatic: { fournisseur: 'mistral', modele: ancien },
    analyst: { fournisseur: 'ollama', modele: ancien },
  }));
  const gardes = lireLesModeles();
  const choix = choixEffectif({
    disponibles: [{ fournisseur: 'mistral', modele: flash, modeles: [
      { id: flash, nom: 'Mistral 5.0 Flash' }, { id: large, nom: 'Mistral Large 4.0' },
    ] }],
    par_defaut: { pragmatic: 'mistral' }, historiques: {}, synthese: null,
  }, {}, gardes);
  expect(choix.find(c => c.role === 'pragmatic')).toMatchObject({
    fournisseur: 'mistral', modele: large, modeleChoisi: large, modeleRetombe: null,
  });
  expect(gardes.analyst?.modele).toBe(ancien);
});
