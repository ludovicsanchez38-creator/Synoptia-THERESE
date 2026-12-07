/**
 * Point 15 du plan 0.91 : Ctrl+D (⌘D sur Mac) ne faisait rien dans une zone
 * de texte. C'était voulu (B-1376 : « une frappe ne doit pas changer
 * d'écran ») et gênant pour qui travaille au clavier seul : il fallait sortir
 * du composeur pour ouvrir la Décision.
 *
 * La raison d'origine tient pour les autres lettres (⌘B, ⌘I, ⌘E… restent
 * muets dans un champ). Elle ne tient pas pour ⌘D : il ouvre la Décision dans
 * le volet de droite, la conversation et son texte restent en place, et
 * Ctrl+4 fait déjà ce geste depuis un champ.
 */
import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RACCOURCIS_PENDANT_LA_SAISIE } from '../lib/raccourcisAnnonces';
import { useKeyboardShortcuts } from './useKeyboardShortcuts';

function frapper(cible: HTMLElement, key: string, shiftKey = false) {
  act(() => {
    cible.dispatchEvent(new KeyboardEvent('keydown', {
      key, metaKey: true, ctrlKey: true, shiftKey, bubbles: true, cancelable: true,
    }));
  });
}

function zoneDeTexte(): HTMLTextAreaElement {
  const zone = document.createElement('textarea');
  document.body.appendChild(zone);
  zone.focus();
  return zone;
}

describe('Point 15 (0.91) : Ctrl+D ouvre la Décision même depuis une zone de texte', () => {
  afterEach(() => { document.body.innerHTML = ''; });

  it('depuis le composeur (textarea), Ctrl+D appelle onToggleBoardPanel', () => {
    const onToggleBoardPanel = vi.fn();
    renderHook(() => useKeyboardShortcuts({ onToggleBoardPanel }));

    frapper(zoneDeTexte(), 'd');

    expect(onToggleBoardPanel).toHaveBeenCalledTimes(1);
  });

  it('depuis un champ d’une ligne (input), aussi', () => {
    const onToggleBoardPanel = vi.fn();
    renderHook(() => useKeyboardShortcuts({ onToggleBoardPanel }));
    const champ = document.createElement('input');
    document.body.appendChild(champ);
    champ.focus();

    frapper(champ, 'd');

    expect(onToggleBoardPanel).toHaveBeenCalledTimes(1);
  });

  it('la raison d’origine tient pour le reste : Ctrl+B et Ctrl+Maj+D restent muets dans un champ', () => {
    const onToggleConversationSidebar = vi.fn();
    const onToggleDemoMode = vi.fn();
    const onToggleBoardPanel = vi.fn();
    renderHook(() => useKeyboardShortcuts({ onToggleConversationSidebar, onToggleDemoMode, onToggleBoardPanel }));
    const zone = zoneDeTexte();

    frapper(zone, 'b');
    frapper(zone, 'd', true);

    expect(onToggleConversationSidebar).not.toHaveBeenCalled();
    expect(onToggleDemoMode).not.toHaveBeenCalled();
    expect(onToggleBoardPanel).not.toHaveBeenCalled();
  });

  it('une fenêtre modale ouverte absorbe toujours Ctrl+D (B-638)', () => {
    const onToggleBoardPanel = vi.fn();
    renderHook(() => useKeyboardShortcuts({ onToggleBoardPanel }));
    const dialogue = document.createElement('div');
    dialogue.setAttribute('role', 'dialog');
    dialogue.setAttribute('aria-modal', 'true');
    document.body.appendChild(dialogue);

    frapper(zoneDeTexte(), 'd');

    expect(onToggleBoardPanel).not.toHaveBeenCalled();
  });

  it('les listes de raccourcis l’annoncent comme actif en écrivant', () => {
    expect(RACCOURCIS_PENDANT_LA_SAISIE).toContain('⌘ + D');
  });
});
