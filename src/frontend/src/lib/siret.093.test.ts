/** 0.93 (Plateau, passe 1) : « 123 456 789 00011 » passait sans un mot et s'imprimait sur les pièces. */
import { describe, expect, it } from 'vitest';
import { remarqueSiret } from './siret';

describe('le contrôle d’un SIRET', () => {
  it.each(['', '   ', '999 000 110 00018', '99900011000018', '356 000 000 49837'])('rien à dire sur « %s »', (valeur) => {
    expect(remarqueSiret(valeur)).toBeUndefined();
  });
  it('compte les chiffres', () => {
    expect(remarqueSiret('999 000 110')).toContain('celui-ci en a 9');
  });
  it('voit une faute de frappe', () => {
    expect(remarqueSiret('123 456 789 00011')).toContain('faute de frappe');
  });
  it('refuse les lettres', () => {
    expect(remarqueSiret('FR99900011000')).toContain('que des chiffres');
  });
});
