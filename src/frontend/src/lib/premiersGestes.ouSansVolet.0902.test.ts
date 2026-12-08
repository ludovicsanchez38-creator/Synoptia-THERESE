/**
 * 0.90.2 (persona Hélène, paquet du 08/12) : « Crée un dossier ici » sans
 * dossier ouvert reçoit du logiciel « Où veux-tu créer ce dossier ? ». La
 * réponse « Bureau » ou « Documents » reste locale, comme la réponse à la
 * question du nom, même sans modèle disponible.
 */
import { describe, expect, it } from 'vitest';

import { DEMANDE_LIEU, demandeLocale } from './premiersGestes';

describe('0.90.2 : la réponse à « Où veux-tu créer ce dossier ? » reste locale', () => {
  it('la question est celle du moteur', () => {
    expect(DEMANDE_LIEU).toBe(
      'Où veux-tu créer ce dossier ? Ouvre le dossier voulu dans le volet Fichiers puis redemande, ou réponds « Bureau » ou « Documents ».',
    );
  });

  it.each(['Bureau', 'sur le bureau.', 'dans mes Documents', 'ok, sur mon bureau', 'documents !'])(
    '« %s » après la question part en local',
    (texte) => {
      expect(demandeLocale(texte, false, true)).toBe(true);
      expect(demandeLocale(texte, false, false)).toBe(false);
    },
  );

  it.each(['Le bureau est rangé', 'Documents de Martin', 'ici'])('« %s » n’est pas un lieu', (texte) => {
    expect(demandeLocale(texte, false, true)).toBe(false);
  });
});
