/**
 * 0.91 (lot dossier2, persona Hélène) : les demandes de dossier dites avec les
 * mots d'une gérante partent en voie locale, comme dans le moteur
 * (tests/test_dossier_mots_de_gerante_091.py) ; une phrase qui ne demande pas
 * de créer un dossier reste au modèle.
 */
import { describe, expect, it } from 'vitest';

import { demandeLocale } from './premiersGestes';

describe('0.91 lot dossier2 : mots d’une gérante', () => {
  it.each([
    'tu me fais un dossier pour le chantier Martin sur le bureau ?',
    'Fais-moi un dossier pour le chantier Martin sur le bureau',
    'Tu peux me créer un dossier Martin sur mon bureau ?',
    'Peux-tu me faire un dossier au nom de Durand dans Documents ?',
    'Pouvez-vous me créer un dossier Factures 2027 dans mes documents ?',
    'Vous pouvez me faire un dossier pour la cliente Durand sur le bureau ?',
    'Créez un dossier appelé Devis 2027 dans Documents, s\'il vous plaît',
    'Il me faudrait un dossier pour le chantier Blanc sur le bureau',
    'Il me faut un nouveau dossier Fournisseurs dans Documents',
    'J\'aurais besoin d\'un dossier Chantier Martin sur le bureau',
    'J’ai besoin d’un dossier pour l’atelier sur mon bureau',
    'Je voudrais un dossier nommé Archives 2026 dans les documents',
    'Est-ce que tu peux me créer un dossier Martin sur le bureau ?',
    'Faites-moi un dossier au nom d\'Hélène sur le bureau merci',
    'Vous me créez un dossier Chantier Roux sur le bureau ?',
    'Crée un dossier qui s\'appelle Photos chantier sur le bureau stp',
  ])('« %s » part en voie locale', (phrase) => {
    expect(demandeLocale(phrase)).toBe(true);
  });

  it.each([
    'range ce dossier client',
    'où en est le dossier Martin ?',
    'prépare-moi le dossier de candidature en Word',
    'Fais-moi un dossier de candidature en Word dans Documents',
    'Fais-moi un dossier sur la rénovation énergétique',
    'Crée un dossier de presse sur la rénovation dans Documents',
    'Fais le dossier Martin sur le bureau',
    'Il me faudrait le dossier Martin sur le bureau',
    'Tu as fait un dossier sur le bureau ?',
    'Fais-moi un résumé du dossier Martin sur le bureau',
    'Fais-moi un dossier PDF du chantier Martin sur le bureau',
    'Crée un dossier sur mon bureau et mets-y les factures',
    'Prépare un dossier Martin sur le bureau',
  ])('« %s » reste au modèle', (phrase) => {
    expect(demandeLocale(phrase)).toBe(false);
  });
});
