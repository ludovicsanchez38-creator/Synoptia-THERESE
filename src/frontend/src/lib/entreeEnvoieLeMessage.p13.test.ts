/**
 * Plan 0.91, point 13 : la règle commune aux deux saisies (accueil et
 * conversation) qui décide si une Entrée envoie le message.
 */
import { describe, expect, it } from 'vitest';

import { entreeEnvoieLeMessage } from './entreeEnvoieLeMessage';

const touche = (extra: Record<string, unknown> = {}) => ({
  key: 'Enter', shiftKey: false, repeat: false, keyCode: 13, nativeEvent: { isComposing: false }, ...extra,
});

describe('entreeEnvoieLeMessage', () => {
  it('une Entrée simple envoie', () => {
    expect(entreeEnvoieLeMessage(touche())).toBe(true);
  });

  it('Maj+Entrée garde le retour à la ligne', () => {
    expect(entreeEnvoieLeMessage(touche({ shiftKey: true }))).toBe(false);
  });

  it('l’Entrée qui valide une composition n’envoie pas (Chromium et WebKit)', () => {
    expect(entreeEnvoieLeMessage(touche({ nativeEvent: { isComposing: true } }))).toBe(false);
    expect(entreeEnvoieLeMessage(touche({ keyCode: 229 }))).toBe(false);
  });

  it('une Entrée maintenue n’envoie pas une seconde fois', () => {
    expect(entreeEnvoieLeMessage(touche({ repeat: true }))).toBe(false);
  });

  it('une autre touche n’envoie rien', () => {
    expect(entreeEnvoieLeMessage(touche({ key: 'a' }))).toBe(false);
  });
});
