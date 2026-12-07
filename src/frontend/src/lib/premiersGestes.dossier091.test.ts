/**
 * 0.91 (lot banc, 07/12) : le motif de l'écran décide si la demande peut
 * partir sans modèle configuré. Il suit celui du moteur
 * (`_DEMANDE_DOSSIER`, dossiers_du_chat.py) pour les formulations courantes.
 */
import { describe, expect, it } from 'vitest';

import { demandeLocale } from './premiersGestes';

describe('0.91 : formulations courantes de création de dossier', () => {
  it.each([
    'Peux-tu créer un dossier TEST sur mon Bureau ?',
    'Crée-moi un dossier TEST sur le bureau.',
    'Crée un nouveau dossier TEST sur mon bureau.',
    'Fais un dossier TEST sur mon bureau.',
    'Crée le dossier TEST sur mon bureau.',
    'Tu peux me créer un dossier TEST sur mon bureau ?',
    'Crée un dossier TEST sur mon bureau stp',
    'Crée un dossier Essai-Vitrail dans Documents.',
    'Crée un dossier appelé TEST sur mon bureau.',
    'Crée un dossier sur mon bureau.',
  ])('« %s » part en voie locale', (phrase) => {
    expect(demandeLocale(phrase)).toBe(true);
  });

  it.each(['Crée un dossier TEST', 'Quel temps fait-il sur mon bureau ?', 'Range mes documents'])(
    '« %s » reste au modèle',
    (phrase) => {
      expect(demandeLocale(phrase)).toBe(false);
    },
  );
});

describe('0.91 : nom libre en réponse à la question du nom', () => {
  it.each(['Appelle-le Clients 2027', 'Clients 2027', 'Ok dossier TEST', 'TEST', 'Ce sera Clients 2027'])(
    '« %s » part en voie locale quand un nom est attendu',
    (reponse) => {
      expect(demandeLocale(reponse, true)).toBe(true);
    },
  );

  it.each(['annule', 'stop', 'Quel temps fait-il demain ?', 'Finalement je préfère que tu m’écrives un mail pour Hydro Group'])(
    '« %s » n’est pas un nom',
    (reponse) => {
      expect(demandeLocale(reponse, true)).toBe(false);
    },
  );
});

describe('0.91 (lot écran3, Hélène) : ponctuation de fin', () => {
  it.each([',', ' ,', ';', ':', '...', '…', ' '])('« Crée un dossier chantier Garnier sur le bureau%s » part en voie locale', (fin) => {
    expect(demandeLocale(`Crée un dossier chantier Garnier sur le bureau${fin}`)).toBe(true);
  });

  it.each(['Crée un dossier TEST,', 'Range mes documents,', 'Quel temps fait-il sur mon bureau ;'])(
    '« %s » reste au modèle',
    (phrase) => {
      expect(demandeLocale(phrase)).toBe(false);
    },
  );
});
