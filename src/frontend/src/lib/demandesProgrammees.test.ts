import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { demandeProgrammee } from './demandesProgrammees';
import { demandeLocale } from './premiersGestes';

/** La table que lit aussi le moteur (tests/test_093_demandes_programmees.py). */
const table = JSON.parse(readFileSync('../../tests/donnees/demandes_programmees.json', 'utf8')) as {
  reconnues: Array<{ texte: string }>; ordinaires: string[];
};

describe('Demandes réglées sur le poste, sans service d’IA', () => {
  it.each(table.reconnues.map(({ texte }) => texte))('reconnaît « %s »', (texte) => {
    expect(demandeProgrammee(texte)).toBe(true);
    expect(demandeLocale(texte)).toBe(true);
  });

  it.each(table.ordinaires)('laisse au modèle « %s »', (texte) => {
    expect(demandeProgrammee(texte)).toBe(false);
  });
});
