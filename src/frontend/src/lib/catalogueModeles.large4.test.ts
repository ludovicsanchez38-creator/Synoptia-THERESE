import { expect, it } from 'vitest';
import { FOURNISSEURS, decorer } from './catalogueModeles';

it('propose un seul Large 4.0, sans préversion, même hors ligne', () => {
  const boutons = FOURNISSEURS.find((f) => f.id === 'mistral')!.models;
  expect(boutons.filter((m) => m.id.startsWith('mistral-large-4'))).toEqual([
    { id: 'mistral-large-4-0', name: 'Mistral Large 4.0' },
  ]);
});

it('nomme correctement une ancienne référence sans renommer un modèle local', () => {
  const id = 'mistral-large-4';
  expect(decorer([id], 'mistral')).toEqual([{ id, name: 'Mistral Large 4.0' }]);
  expect(decorer([id], 'ollama')).toEqual([{ id, name: id }]);
});
