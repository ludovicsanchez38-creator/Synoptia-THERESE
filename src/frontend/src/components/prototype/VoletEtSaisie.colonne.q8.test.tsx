/**
 * Q8 dans l'autre sens (Ludo, 05/12 à 19h10, carte des personas) : changer
 * ce que montre la colonne (une conversation, une page, Retour) ne pose la
 * question que si une saisie risque vraiment d'être perdue. Côte à côte, le
 * volet reste monté : sa saisie ne perd rien. Sous 1 280 px, le volet cède la
 * place à la colonne : sa saisie compte toujours. Une saisie de la colonne
 * compte toujours.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { _viderSaisiesEnCours, inscrireSaisieEnCours } from '../../lib/saisieEnCours';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { deplierLesRubriques } from '../../test/barreDeLaCoque';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

const matchMediaOrigine = window.matchMedia;
function poserLargeur(coteACote: boolean) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes('min-width: 1280px') ? coteACote : false,
    media: query, onchange: null, addListener: vi.fn(), removeListener: vi.fn(),
    addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

beforeEach(() => {
  _clearEscapeHandlers();
  _viderSaisiesEnCours();
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ skipDashboard: false, barreRepliee: false, modulesMasques: [] });
  usePanelStore.setState({ showConversationSidebar: false, showCommandPalette: false } as never);
  poserLargeur(true);
});

afterEach(() => {
  window.matchMedia = matchMediaOrigine;
  _clearEscapeHandlers();
  _viderSaisiesEnCours();
});

const barre = () => within(screen.getByRole('navigation', { name: 'Navigation principale' }));
const voletAffiche = () => screen.getByTestId('conversation-canvas-prototype').getAttribute('data-volet');

async function ouvrirMailAvecUneSaisie() {
  render(<ConversationCanvasPrototype />);
  await act(async () => { fireEvent.click(within(screen.getByRole('group', { name: 'Vues' })).getByRole('button', { name: 'Mail' })); });
  const formulaire = document.createElement('form');
  screen.getByRole('region', { name: 'Mail' }).append(formulaire);
  const garde = vi.fn(() => true);
  inscrireSaisieEnCours(garde, () => formulaire);
  return { garde, formulaire };
}

describe('Q8, l’autre sens : la colonne change, le volet reste', () => {
  it('côte à côte, une nouvelle conversation ne demande rien pour une saisie du volet', async () => {
    const { garde, formulaire } = await ouvrirMailAvecUneSaisie();
    await act(async () => { fireEvent.click(barre().getByRole('button', { name: 'Nouvelle conversation' })); });
    expect(garde).not.toHaveBeenCalled();
    expect(screen.getByTestId('prototype-chat-surface')).toBeInTheDocument();
    expect(voletAffiche()).toBe('email');
    expect(formulaire.isConnected).toBe(true);
  });

  it('côte à côte, une page de la colonne ne demande rien pour une saisie du volet', async () => {
    const { garde } = await ouvrirMailAvecUneSaisie();
    deplierLesRubriques();
    await act(async () => { fireEvent.click(barre().getByRole('button', { name: 'Tâches' })); });
    expect(garde).not.toHaveBeenCalled();
    expect(useNavigationStore.getState().activeView).toBe('tasks');
    expect(voletAffiche()).toBe('email');
  });

  it('sous 1 280 px, le volet cède la place : sa saisie pose la question', async () => {
    poserLargeur(false);
    const { garde } = await ouvrirMailAvecUneSaisie();
    await act(async () => { fireEvent.click(barre().getByRole('button', { name: 'Nouvelle conversation' })); });
    expect(garde).toHaveBeenCalled();
    expect(screen.queryByTestId('prototype-chat-surface')).toBeNull();
  });

  it('une saisie de la colonne pose toujours la question', async () => {
    render(<ConversationCanvasPrototype />);
    const formulaire = document.createElement('form');
    screen.getByRole('main').prepend(formulaire);
    const garde = vi.fn(() => true);
    inscrireSaisieEnCours(garde, () => formulaire);
    await act(async () => { fireEvent.click(barre().getByRole('button', { name: 'Nouvelle conversation' })); });
    expect(garde).toHaveBeenCalled();
    expect(screen.queryByTestId('prototype-chat-surface')).toBeNull();
  });

  it('une saisie sans place connue (une modale) pose toujours la question', async () => {
    render(<ConversationCanvasPrototype />);
    const garde = vi.fn(() => true);
    inscrireSaisieEnCours(garde);
    await act(async () => { fireEvent.click(barre().getByRole('button', { name: 'Nouvelle conversation' })); });
    expect(garde).toHaveBeenCalled();
  });
});
