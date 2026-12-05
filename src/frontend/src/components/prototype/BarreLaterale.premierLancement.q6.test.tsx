/**
 * Q6 de la carte des personas (Ludo, 05/12 à 19h10) : les rubriques sont
 * dépliées au premier lancement seulement, puis repliées (Q10).
 *
 * Sonia (première fois) et Patrick cherchaient Devis et factures sous
 * « Rubriques », replié.
 */
import { cleanup, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { _oublierLePremierLancement, CLE_PREMIER_LANCEMENT, rubriquesDeplieesAuLancement } from '../../lib/rubriquesAuPremierLancement';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

const stockage = new Map<string, string>();
const groupe = (id: string) => document.querySelector<HTMLButtonElement>(`[data-entree="groupe:${id}"]`);
const barre = () => within(screen.getByRole('navigation', { name: 'Navigation principale' }));

beforeEach(() => {
  _clearEscapeHandlers();
  _oublierLePremierLancement();
  stockage.clear();
  vi.mocked(window.localStorage.getItem).mockImplementation((k: string) => stockage.get(k) ?? null);
  vi.mocked(window.localStorage.setItem).mockImplementation((k: string, v: string) => { stockage.set(k, v); });
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ modulesMasques: [], barreRepliee: false, skipDashboard: false });
});

describe('Q6 : les rubriques au premier lancement', () => {
  it('premier lancement : Rubriques est déplié, Devis et factures est à l’écran ; Outils reste fermé', () => {
    render(<ConversationCanvasPrototype />);
    expect(groupe('rubriques')).toHaveAttribute('aria-expanded', 'true');
    expect(barre().getByRole('button', { name: 'Devis et factures' })).toBeInTheDocument();
    expect(groupe('outils')).toHaveAttribute('aria-expanded', 'false');
    expect(stockage.get(CLE_PREMIER_LANCEMENT)).toBe('vu');
  });

  it('dans la même session, la barre remontée garde la réponse', () => {
    render(<ConversationCanvasPrototype />);
    cleanup();
    render(<ConversationCanvasPrototype />);
    expect(groupe('rubriques')).toHaveAttribute('aria-expanded', 'true');
  });

  it('lancement suivant : Rubriques est replié, comme Q10', () => {
    stockage.set(CLE_PREMIER_LANCEMENT, 'vu');
    render(<ConversationCanvasPrototype />);
    expect(groupe('rubriques')).toHaveAttribute('aria-expanded', 'false');
    expect(barre().queryByRole('button', { name: 'Devis et factures' })).toBeNull();
  });

  it('un stockage qui refuse garde le repli de Q10', () => {
    vi.mocked(window.localStorage.getItem).mockImplementation(() => { throw new Error('refusé'); });
    expect(rubriquesDeplieesAuLancement()).toBe(false);
  });

  it('la barre repliée ne déplie pas les rubriques en liste flottante au premier lancement', () => {
    usePersonalisationStore.setState({ barreRepliee: true });
    render(<ConversationCanvasPrototype />);
    expect(groupe('rubriques')).toHaveAttribute('aria-expanded', 'false');
  });
});
