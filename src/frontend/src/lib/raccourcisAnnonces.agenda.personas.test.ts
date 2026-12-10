/**
 * Personas 0.90 (Romain, 05/12), détail annoncé sur la carte de Ludo :
 * la fiche des raccourcis ne range plus l'Agenda dans « Outils ».
 */
import { describe, expect, it } from 'vitest';
import { SHORTCUT_GROUPS } from './raccourcisAnnonces';

const groupe = (titre: string) => SHORTCUT_GROUPS.find((g) => g.title === titre)?.shortcuts.map((s) => s.description) ?? [];

describe('la fiche des raccourcis range l’Agenda avec les vues', () => {
  it('Agenda n’est plus dans « Outils »', () => {
    expect(groupe('Outils')).not.toContain('Agenda');
  });

  it('Mail et Décision restent dans « Fonctions principales »', () => {
    expect(groupe('Fonctions principales')).toEqual(expect.arrayContaining(['Mail', 'Décision']));
  });

  it('seul le raccourci du volet est annoncé pour l’Agenda', () => {
    const agenda = SHORTCUT_GROUPS.flatMap((g) => g.shortcuts
      .filter((s) => s.description.includes('Agenda'))
      .map((s) => [g.title, s.keys]));
    expect(agenda).toEqual([['Volet de droite', '⌘ + 2']]);
  });
});
