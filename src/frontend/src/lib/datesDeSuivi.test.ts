import { describe, expect, it } from 'vitest';
import { lendemain, propositionsDeSuivi } from './datesDeSuivi';

const cles = (instant: string) => propositionsDeSuivi(new Date(instant)).map(({ cle }) => cle);

describe('Dates proposées pour attendre une réponse', () => {
  it('un lundi propose le jeudi, le vendredi et le lundi suivant', () => {
    expect(cles('2026-12-21T21:00:00Z')).toEqual(['2026-12-24', '2026-12-25', '2026-12-28']);
    expect(propositionsDeSuivi(new Date('2026-12-21T21:00:00Z'))[1].libelle).toBe('vendredi 25 décembre');
  });

  it('un jeudi ne propose ni demain ni un week-end', () => {
    expect(cles('2026-12-17T10:00:00Z')).toEqual(['2026-12-21', '2026-12-24', '2026-12-25']);
  });

  it('un samedi réunit deux dates identiques en une seule', () => {
    const proposees = cles('2026-12-19T10:00:00Z');
    expect(new Set(proposees).size).toBe(proposees.length);
    expect(proposees).toEqual(['2026-12-22', '2026-12-25', '2026-12-28']);
  });

  it('se cale sur le jour de Paris, pas sur celui de Greenwich', () => {
    expect(lendemain(new Date('2026-12-21T23:30:00Z'))).toBe('2026-12-23');
  });
});
