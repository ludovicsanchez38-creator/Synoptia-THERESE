/**
 * Entrées 6 et 7 du plan du 28/08 : une touche morte et quatre-vingt-dix
 * puces d'infrastructure.
 *
 * Deux défauts du même genre : une capacité déjà payée qu'on n'atteint pas, et
 * une densité qui coûte sans rien apporter. La règle qui les sépare : on
 * retire ce qui n'aide personne, on branche ce qui aide déjà.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';

import { describe, expect, it } from 'vitest';
import { SHORTCUT_GROUPS } from './raccourcisAnnonces';

const RACINE = path.join(__dirname, '..');

function lire(relatif: string): string {
  return readFileSync(path.join(RACINE, relatif), 'utf8');
}

describe('Entrée 6 : ⌘O cesse d’être une touche morte', () => {
  it('la coque fournit enfin le geste que le raccourci appelle', () => {
    const coque = lire('components/prototype/ConversationCanvasPrototype.tsx');
    // Le gestionnaire a sa branche depuis toujours ; personne ne la remplissait.
    expect(coque).toMatch(/onOpenFile:\s*\(\)\s*=>/);
  });

  it('la fiche des raccourcis n’annonce plus un groupe vide', () => {
    expect.hasAssertions();
    // La fiche lit désormais cette table partagée. Une disparition du groupe
    // ou du geste doit faire échouer le test, sans assertion conditionnelle.
    const groupe = SHORTCUT_GROUPS.find((g) => g.title === 'Fichiers');
    expect(groupe?.shortcuts).toContainEqual({
      keys: '⌘ + O', description: 'Ouvrir le volet Fichiers hors des champs de saisie',
    });
  });
});

describe('Entrée 7 : le tiroir n’affiche plus ses puces d’infrastructure', () => {
  it('les puces ne sont plus rendues', () => {
    const tiroir = lire('components/prototype/CapabilityCenter.tsx');
    expect(tiroir).not.toMatch(/<FeaturePills/);
  });

  it('mais le champ reste, parce que la recherche s’en sert', () => {
    const tiroir = lire('components/prototype/CapabilityCenter.tsx');
    // Taper « imap » doit continuer de trouver la carte Messagerie.
    expect(tiroir).toContain('...item.features');
    expect(tiroir).toContain("features: ['IMAP/Gmail'");
  });
});
