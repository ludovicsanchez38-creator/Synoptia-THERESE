import { expect, it, vi } from 'vitest';
import { libelleFournisseurImage } from './fournisseurImage';
import { libelleDuFournisseur } from './libellesFournisseurs';

vi.mock('../../../backend/app/data/moteurs_image.json', () => ({
  default: {
    'gpt-image-2': { modele: 'essai-photo', nom: 'Studio A' },
    'nanobanan-pro': { modele: 'essai-dessin', nom: 'Dessin B', court: 'Dessin' },
    'fal-flux-pro': { modele: 'essai-croquis', nom: 'Croquis C', version: 'v3' },
  },
}));

it.each([
  ['gpt-image-2', 'Studio A', 'Studio A'],
  ['nanobanan-pro', 'Dessin B', 'Dessin'],
  ['fal-flux-pro', 'Croquis C', 'Croquis C'],
])('les choix et les accords suivent le même catalogue pour %s', (id, nom, court) => {
  expect(libelleFournisseurImage(id)).toBe(nom);
  expect(libelleDuFournisseur(id)).toBe(court);
});
