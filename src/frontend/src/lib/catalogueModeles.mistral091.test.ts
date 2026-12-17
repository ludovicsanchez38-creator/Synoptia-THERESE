/**
 * 0.91, plan point 3 : Mistral déprécie mistral-large-2512 (retrait le
 * 30/04/2027). Il reste proposé, mais le sélecteur dit la date de retrait ;
 * codestral-2508, retiré le 31/12/2026, n'est plus proposé du tout.
 */
import { describe, expect, it } from 'vitest';

import catalogueGenere from './modelesCatalogue.generated.json';
import { decorer } from './catalogueModeles';

describe('0.91 : catalogue Mistral', () => {
  it('mistral-large-2512 annonce sa date de retrait', () => {
    expect(decorer(['mistral-large-2512'], 'mistral')[0].badge).toBe('Retrait le 30/04/2027');
  });

  it('le repli hors ligne ouvre sur Mistral 5.0 Flash (0.92.1) et ne propose plus codestral-2508', () => {
    const ids = catalogueGenere.mistral.map((m) => m.id);
    expect(ids[0]).toBe('mistral-5-0-flash');
    expect(ids).not.toContain('codestral-2508');
    expect(decorer(['mistral-5-0-flash'], 'mistral')[0].badge).toBe('Préversion');
    expect(ids).toContain('mistral-large-4-0');
  });
});
