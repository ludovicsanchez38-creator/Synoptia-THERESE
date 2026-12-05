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

  it('Agenda est dans « Fonctions principales », avec Mail et Décision', () => {
    expect(groupe('Fonctions principales')).toEqual(expect.arrayContaining(['Mail', 'Décision', 'Agenda']));
  });

  it('le raccourci de l’Agenda reste annoncé une seule fois hors du volet', () => {
    const hors = SHORTCUT_GROUPS.filter((g) => g.title !== 'Volet de droite')
      .flatMap((g) => g.shortcuts).filter((s) => s.description === 'Agenda');
    expect(hors.map((s) => s.keys)).toEqual(['⌘ + ⇧ + C']);
  });
});
