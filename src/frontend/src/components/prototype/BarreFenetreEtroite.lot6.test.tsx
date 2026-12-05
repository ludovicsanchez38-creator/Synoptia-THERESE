/**
 * THÉRÈSE 0.90, lot 6 : dans une fenêtre étroite (moins de 768 px), la barre
 * se replie d'elle-même.
 *
 * Trouvé par les essais de bout en bout (`chat-modele-indisponible`,
 * `titre-chat-etroit`, `parcours-06-navigation` à 375 et 540 px) : dépliée,
 * la barre (240 px) écrasait la conversation, un mot par ligne. Le rail de la
 * 0.89 faisait 56 px. Le repli ne touche pas à la préférence ; la personne
 * peut déplier la barre quand même.
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

const matchMediaDOrigine = window.matchMedia;

function fenetre(etroite: boolean) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: etroite && query.includes('max-width: 767'),
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

function barre() {
  return screen.getByRole('navigation', { name: 'Navigation principale' });
}

beforeEach(() => {
  _clearEscapeHandlers();
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ modulesMasques: [], barreRepliee: false, skipDashboard: false });
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
});

afterEach(() => {
  window.matchMedia = matchMediaDOrigine;
});

describe('Lot 6 : la barre dans une fenêtre étroite', () => {
  it('sous 768 px, la barre se replie d’elle-même, sans toucher à la préférence', async () => {
    fenetre(true);
    render(<ConversationCanvasPrototype />);
    await act(async () => { await Promise.resolve(); });
    expect(barre()).toHaveAttribute('data-repliee', 'true');
    expect(screen.getByRole('button', { name: 'Conversations' })).toBeInTheDocument();
    expect(usePersonalisationStore.getState().barreRepliee).toBe(false);
  });

  it('la personne peut la déplier quand même, puis la replier', async () => {
    fenetre(true);
    render(<ConversationCanvasPrototype />);
    await act(async () => { await Promise.resolve(); });
    fireEvent.click(screen.getByRole('button', { name: 'Déplier la barre latérale' }));
    expect(barre()).toHaveAttribute('data-repliee', 'false');
    fireEvent.click(screen.getByRole('button', { name: 'Replier la barre latérale' }));
    expect(barre()).toHaveAttribute('data-repliee', 'true');
    expect(usePersonalisationStore.getState().barreRepliee).toBe(false);
  });

  it('une fenêtre large garde la barre dépliée', async () => {
    fenetre(false);
    render(<ConversationCanvasPrototype />);
    await act(async () => { await Promise.resolve(); });
    expect(barre()).toHaveAttribute('data-repliee', 'false');
  });
});
