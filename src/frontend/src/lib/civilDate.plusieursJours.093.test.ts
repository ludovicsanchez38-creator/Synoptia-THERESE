/** 0.93 : un salon de trois jours n'occupait que sa première case ; les suivantes passaient pour libres. */
import { describe, expect, it } from 'vitest';
import { clesDeJoursCouverts, dureDesJours } from './civilDate';

const salon = (start_datetime: string, end_datetime: string) => ({ all_day: false, start_datetime, end_datetime });

describe('Un rendez-vous horodaté qui dure des jours', () => {
  it('occupe chacun de ses jours', () => {
    expect(clesDeJoursCouverts(salon('2027-01-12T09:00:00', '2027-01-14T18:00:00'))).toEqual(['2027-01-12', '2027-01-13', '2027-01-14']);
  });
  it('de minuit à minuit, le jour de la fin n’est pas pris', () => {
    expect(clesDeJoursCouverts(salon('2026-12-26T00:00:00', '2027-01-04T00:00:00')).at(-1)).toBe('2027-01-03');
  });
  it('une nuit d’astreinte garde sa case de départ', () => {
    const nuit = salon('2026-12-28T22:00:00', '2026-12-29T06:00:00');
    expect(dureDesJours(nuit)).toBe(false);
    expect(clesDeJoursCouverts(nuit)).toEqual(['2026-12-28']);
  });
  it('sans fin, rien ne change', () => {
    expect(clesDeJoursCouverts({ all_day: false, start_datetime: '2026-12-28T22:00:00', end_datetime: null })).toEqual(['2026-12-28']);
  });
});
