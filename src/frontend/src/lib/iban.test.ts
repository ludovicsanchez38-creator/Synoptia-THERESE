import { expect, it } from 'vitest';
import { erreurIban, ibanCompact, ibanSurPapier } from './iban';

// Exemples du registre SWIFT. Chaque test vérifie aussi la recopie depuis le papier.
it.each([
  'GB82 WEST 1234 5698 7654 32',
  'BE68 5390 0754 7034',
  'FR14 2004 1010 0505 0001 3M02 606',
  'DE89 3704 0044 0532 0130 00',
  'NL91 ABNA 0417 1643 00',
])('accepte les espaces et les minuscules de %s', papier => {
  const colle = papier.replaceAll(' ', '\u00a0').toLowerCase();
  expect(erreurIban(colle)).toBeUndefined();
  expect(ibanSurPapier(ibanCompact(colle))).toBe(papier);
});

it.each([
  'ZZ22ABCDEFGHIJKLMNOP', 'BE10ABCDEFGHIJKLMNOP', 'BE685390075470340',
  'BE68 5390 0754 7035', 'BE68-5390-0754-7034', 'BE68 5390 0754 7034.',
  'ΒE68 5390 0754 7034', 'ＢE68 5390 0754 7034', '  ',
])('refuse la saisie erronée sans la recopier (%s)', saisie => {
  const erreur = erreurIban(saisie);
  expect(erreur).toMatch(/IBAN/);
  expect(erreur).not.toContain(saisie);
});
