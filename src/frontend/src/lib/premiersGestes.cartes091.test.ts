/** 0.91 (lot cartes) : jumeau écran de tests/test_091_cartes_lot.py. */
import { describe, expect, it } from 'vitest';
import { demandeLocale } from './premiersGestes';

describe('0.91 lot cartes', () => {
  it.each([
    'fais-moi un dossier chantier Blanc, sur le bureau',
    'Crée un dossier Martin, s\'il te plaît, sur le bureau',
    'Crée un dossier Martin sur le bureau, merci beaucoup !',
    'Merci de me créer un dossier Martin sur le bureau',
    'Crée un dossier, Martin, sur le bureau',
    'Ouvre-moi un dossier Moreau sur le bureau',
    'Ouvre un dossier pour le chantier Lefèvre dans Documents',
    'Tu peux m\'ouvrir un dossier Martin sur le bureau ?',
    'Ouvrez-moi un dossier Chantier Roux sur le bureau, s\'il vous plaît',
    'Prépare-moi un nouveau dossier Chantier Blanc sur le bureau',
  ])('« %s » part en voie locale', (phrase) => {
    expect(demandeLocale(phrase)).toBe(true);
  });

  it.each([
    'Ouvre le dossier Martin',
    'Ouvre le dossier Martin sur le bureau',
    'Ouvre-moi le dossier Martin sur le bureau',
    'Ouvre mon dossier Martin dans Documents',
    'Peux-tu ouvrir le dossier Martin dans Documents ?',
    'Ouvre un dossier existant sur le bureau',
    'prépare-moi le dossier de candidature en Word sur le bureau',
    'Prépare-moi un dossier de candidature en Word dans Documents',
    'Ouvre-moi un dossier PDF du chantier Martin sur le bureau',
    'Prépare un nouveau dossier sur la rénovation dans Documents',
  ])('« %s » reste au modèle', (phrase) => {
    expect(demandeLocale(phrase)).toBe(false);
  });
});

describe('Briefing récurrent de Jeanne', () => {
  it.each([
    'Programme ce briefing tous les matins à 8 heures.',
    'Peux-tu planifier mon briefing chaque semaine ?',
    'Tu peux automatiser le briefing quotidiennement',
  ])('reconnaît la réponse locale pour « %s »', (message) => {
    expect(demandeLocale(message)).toBe(true);
  });

  it.each([
    'Rédige un briefing chaque matin.',
    'Programme ce briefing demain.',
    'Programme ce briefing chaque journée.',
    'Programme ce briefing tous les matins. Ajoute les chiffres.',
  ])('garde le circuit ordinaire pour « %s »', (message) => {
    expect(demandeLocale(message)).toBe(false);
  });
});
