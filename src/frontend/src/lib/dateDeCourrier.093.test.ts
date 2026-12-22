/** 0.93 (Plateau, passe 1) : le 22 au matin, un mail du 20 au matin s'affichait « Hier ». */
import { describe, expect, it } from 'vitest';
import { dateDeCourrier } from './dateDeCourrier';

const MATIN = new Date('2026-12-22T08:00:00');

describe('la date d’un mail dans la liste', () => {
  it.each([
    ['2026-12-22T06:09:00', '06:09'],
    ['2026-12-21T23:14:00', 'Hier'],
    ['2026-12-21T06:09:00', 'Hier'],
    ['2026-12-20T17:00:00', 'dim.'],
    ['2026-12-10T17:00:00', '10 déc.'],
    ['illisible', ''],
  ])('%s', (valeur, attendu) => {
    expect(dateDeCourrier(valeur, MATIN)).toBe(attendu);
  });
});
