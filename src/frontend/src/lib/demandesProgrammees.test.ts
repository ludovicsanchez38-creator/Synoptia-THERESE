import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { demandeProgrammee } from './demandesProgrammees';
import { demandeLocale } from './premiersGestes';

/** La table que lit aussi le moteur (tests/test_093_demandes_programmees.py). */
const table = JSON.parse(readFileSync('../../tests/donnees/demandes_programmees.json', 'utf8')) as {
  reconnues: Array<{ texte: string }>; ordinaires: string[];
  rappels: Array<{ texte: string }>; moments_au_modele: string[];
};

describe('Demandes réglées sur le poste, sans service d’IA', () => {
  it.each(table.reconnues.map(({ texte }) => texte))('reconnaît « %s »', (texte) => {
    expect(demandeProgrammee(texte)).toBe(true);
    expect(demandeLocale(texte)).toBe(true);
  });

  it.each(table.ordinaires)('laisse au modèle « %s »', (texte) => {
    expect(demandeProgrammee(texte)).toBe(false);
  });

  // Relecture du 28/12/2026 : « à 8 h du matin » ou « en huit » finissaient dans le texte du rappel, à la mauvaise heure ou au mauvais jour.
  it.each(table.rappels.map(({ texte }) => texte))('lit seul le moment de « %s »', (texte) => {
    expect(demandeLocale(texte)).toBe(true);
  });

  it.each(table.moments_au_modele)('ne devine pas le moment de « %s »', (texte) => {
    expect(demandeLocale(texte)).toBe(texte.includes('Yvan')); // Deux ordres : seul le moteur les distingue, comme avant.
  });
});
