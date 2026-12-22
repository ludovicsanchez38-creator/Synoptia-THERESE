import { describe, expect, it } from 'vitest';
import { demandeLocale } from './premiersGestes';

// 0.93, Plateau (passe 4) : les mêmes phrases que le moteur (tests/test_093_sous_dossiers.py).
describe('un dossier et ses sous-dossiers', () => {
  it.each([
    'Crée un dossier « Chantiers 2027 » sur mon bureau, avec un sous-dossier Les Tilleuls et un sous-dossier Volx.',
    'Crée-moi un dossier Chantiers avec deux sous-dossiers Volx et Tilleuls dans mes documents.',
    'Crée un dossier Clients sur mon bureau avec les sous-dossiers « Martin et Fils » et « Rolland »',
    'Crée un dossier Factures 2027 sur mon bureau.',
  ])('se demande sans service d’IA : %s', (phrase) => expect(demandeLocale(phrase)).toBe(true));

  it('laisse les autres phrases au modèle', () => {
    expect(demandeLocale('Range mes sous-dossiers de factures par année')).toBe(false);
  });
});
