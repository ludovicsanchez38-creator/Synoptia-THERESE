import { expect, it } from 'vitest';
import { demandeLocale } from './premiersGestes';

it('garde le rappel du rendez-vous sur le poste', () => {
  expect(demandeLocale("Rappelle-moi demain à 9 h que j'ai rendez-vous à 10 h")).toBe(true);
});

it('ne confond pas deux rappels avec l’heure du rendez-vous', () => {
  expect(demandeLocale("Rappelle-moi demain à 9 h que j'ai rendez-vous à 10 h et à 15 h de rappeler Paul")).toBe(false);
});
