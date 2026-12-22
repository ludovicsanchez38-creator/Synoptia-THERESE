/** 0.93 (Plateau, passe 1) : la confirmation d'un rendez-vous montrait « 2027-01-14 09:00 ». */
import { describe, expect, it } from 'vitest';
import { momentEnClair } from './joursEnClair';

describe('un moment en clair', () => {
  it.each([
    ['2027-01-14', '09:00', 'jeudi 14 janvier 2027, 9 h'],
    ['2027-01-14', '14:30', 'jeudi 14 janvier 2027, 14 h 30'],
    ['2027-01-01', null, 'vendredi 1 janvier 2027'],
    ['', '09:00', '09:00'],
  ])('%s %s', (jour, heure, attendu) => {
    expect(momentEnClair(jour, heure)).toBe(attendu);
  });
});
