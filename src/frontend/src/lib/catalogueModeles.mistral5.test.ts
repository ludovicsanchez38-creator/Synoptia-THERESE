/**
 * 0.92.1 : Mistral 5 Flash et Nano, « Public Preview » du 17/12/2026.
 * Mistral 5.0 Flash ouvre la liste Mistral et se signale en préversion ;
 * Large 4.0 reste proposé, sans badge de retrait.
 */
import { describe, expect, it } from 'vitest';

import catalogueGenere from './modelesCatalogue.generated.json';
import { decorer, modeleParDefaut } from './catalogueModeles';

const MISTRAL_5 = ['mistral-5-0-flash', 'mistral-5-flash', 'mistral-5-0-nano', 'mistral-5-nano'];

describe('0.92.1 : Mistral 5 au catalogue', () => {
  it('les quatre identifiants ouvrent le repli, Mistral 5.0 Flash par défaut', () => {
    expect(catalogueGenere.mistral.slice(0, 4).map((m) => m.id)).toEqual(MISTRAL_5);
    expect(modeleParDefaut('mistral')).toBe('mistral-5-0-flash');
  });

  it('chaque identifiant porte son nom et le badge Préversion', () => {
    expect(decorer(MISTRAL_5, 'mistral')).toEqual([
      { id: 'mistral-5-0-flash', name: 'Mistral 5.0 Flash', badge: 'Préversion' },
      { id: 'mistral-5-flash', name: 'Mistral 5 Flash', badge: 'Préversion' },
      { id: 'mistral-5-0-nano', name: 'Mistral 5.0 Nano', badge: 'Préversion' },
      { id: 'mistral-5-nano', name: 'Mistral 5 Nano', badge: 'Préversion' },
    ]);
  });

  it('Large 4.0 reste proposé, sans badge de retrait', () => {
    expect(catalogueGenere.mistral.map((m) => m.id)).toContain('mistral-large-4-0');
    expect(decorer(['mistral-large-4-0'], 'mistral')[0]).toEqual({ id: 'mistral-large-4-0', name: 'Mistral Large 4.0' });
  });
});
