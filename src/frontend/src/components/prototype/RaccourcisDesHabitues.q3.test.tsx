/**
 * Personas 0.90 (Romain, fan de Claude Code et de Codex), Q3 de Ludo du
 * 05/12 à 19h10 : un raccourci pour Agrandir et un pour replier la barre,
 * sans toucher à ⌘B (le tiroir des conversations, Q5 de 15h53).
 *
 * ⌘⇧S replie ou déplie la barre (comme ⌘⇧S dans Codex) ; ⌘⇧↵ agrandit ou
 * réduit le volet. Les deux sont annoncés au survol et dans la fiche, et
 * restent muets pendant la saisie, comme les autres raccourcis d'écran.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { _viderSaisiesEnCours } from '../../lib/saisieEnCours';
import { SHORTCUT_GROUPS } from '../../lib/raccourcisAnnonces';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

const matchMediaOrigine = window.matchMedia;

function poserLargeur(coteACote: boolean) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes('min-width: 1280px') ? coteACote : false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

const barre = () => screen.getByRole('navigation', { name: 'Navigation principale' });
const touche = (key: string, options: { shiftKey?: boolean; cible?: Element } = {}) =>
  act(async () => { fireEvent.keyDown(options.cible ?? window, { key, ctrlKey: true, shiftKey: options.shiftKey ?? false }); });

beforeEach(() => {
  vi.clearAllMocks();
  _clearEscapeHandlers();
  _viderSaisiesEnCours();
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ skipDashboard: false, barreRepliee: false, modulesMasques: [] });
  usePanelStore.setState({ showConversationSidebar: false, showShortcuts: false, showCommandPalette: false } as never);
  poserLargeur(true);
});

afterEach(() => {
  window.matchMedia = matchMediaOrigine;
  _clearEscapeHandlers();
});

describe('Q3 : ⌘⇧S replie ou déplie la barre', () => {
  it('replie puis déplie, comme le bouton, et garde la préférence', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { await Promise.resolve(); });
    expect(barre()).toHaveAttribute('data-repliee', 'false');
    await touche('S', { shiftKey: true });
    expect(barre()).toHaveAttribute('data-repliee', 'true');
    expect(usePersonalisationStore.getState().barreRepliee).toBe(true);
    await touche('S', { shiftKey: true });
    expect(barre()).toHaveAttribute('data-repliee', 'false');
    expect(usePersonalisationStore.getState().barreRepliee).toBe(false);
  });

  it('⌘B reste au tiroir des conversations et ne touche pas à la barre', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { await Promise.resolve(); });
    await touche('b');
    expect(barre()).toHaveAttribute('data-repliee', 'false');
    expect(usePersonalisationStore.getState().barreRepliee).toBe(false);
    expect(screen.getByRole('heading', { name: 'Conversations' })).toBeInTheDocument();
  });

  it('muet pendant la saisie dans le composeur', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { await Promise.resolve(); });
    await touche('S', { shiftKey: true, cible: screen.getByRole('textbox', { name: 'Message à Thérèse' }) });
    expect(barre()).toHaveAttribute('data-repliee', 'false');
  });

  it('le bouton l’annonce au survol et aux technologies d’assistance', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { await Promise.resolve(); });
    const bouton = screen.getByRole('button', { name: 'Replier la barre latérale' });
    expect(bouton).toHaveAttribute('title', 'Replier la barre latérale (Ctrl+Maj+S)');
    expect(bouton).toHaveAttribute('aria-keyshortcuts', 'Control+Shift+S');
  });
});

describe('Q3 : ⌘⇧↵ agrandit ou réduit le volet', () => {
  it('agrandit puis réduit le volet ouvert, annoncé comme au clic', async () => {
    render(<ConversationCanvasPrototype />);
    await touche('5');
    const agrandir = screen.getByRole('button', { name: 'Agrandir' });
    expect(agrandir).toHaveAttribute('title', 'Agrandir (Ctrl+Maj+Entrée)');
    expect(agrandir).toHaveAttribute('aria-keyshortcuts', 'Control+Shift+Enter');
    await touche('Enter', { shiftKey: true });
    expect(screen.getByTestId('coque-colonne')).toHaveClass('hidden');
    expect(document.querySelector('[data-annonce-du-volet]')).toHaveTextContent('Fichiers agrandi, sur toute la largeur.');
    expect(screen.getByRole('button', { name: 'Réduire' })).toHaveAttribute('title', 'Réduire (Ctrl+Maj+Entrée)');
    await touche('Enter', { shiftKey: true });
    expect(screen.getByTestId('coque-colonne')).not.toHaveClass('hidden');
  });

  it('sans volet ouvert, rien ne bouge', async () => {
    render(<ConversationCanvasPrototype />);
    await touche('Enter', { shiftKey: true });
    expect(screen.getByTestId('coque-colonne')).not.toHaveClass('hidden');
    expect(screen.queryByRole('button', { name: 'Réduire' })).toBeNull();
  });

  it('en pleine page (sous 1 280 px), où Agrandir n’existe pas, rien ne bouge', async () => {
    poserLargeur(false);
    render(<ConversationCanvasPrototype />);
    await touche('5');
    expect(screen.queryByRole('button', { name: 'Agrandir' })).toBeNull();
    await touche('Enter', { shiftKey: true });
    expect(screen.getByRole('button', { name: 'Retour : fermer Fichiers' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Réduire' })).toBeNull();
  });
});

describe('Q3 : la fiche annonce les deux raccourcis', () => {
  const groupe = (titre: string) => SHORTCUT_GROUPS.find((g) => g.title === titre)?.shortcuts ?? [];
  it('la barre dans « Navigation », Agrandir dans « Volet de droite », ⌘B inchangé', () => {
    expect(groupe('Navigation')).toEqual(expect.arrayContaining([
      expect.objectContaining({ keys: '⌘ + B', description: 'Liste des conversations' }),
      expect.objectContaining({ keys: '⌘ + ⇧ + S', description: 'Replier ou déplier la barre latérale' }),
    ]));
    expect(groupe('Volet de droite')).toEqual(expect.arrayContaining([
      expect.objectContaining({ keys: '⌘ + ⇧ + ↵', description: 'Agrandir ou réduire le volet' }),
    ]));
    const toutes = SHORTCUT_GROUPS.flatMap((g) => g.shortcuts.map((s) => s.keys));
    expect(new Set(toutes).size).toBe(toutes.length);
  });
});
