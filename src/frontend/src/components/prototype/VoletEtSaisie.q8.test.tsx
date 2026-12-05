/**
 * THÉRÈSE 0.90, Q8 de Ludo (05/12) : la confirmation B-978 se limite aux
 * saisies du volet. Remplacer la vue du volet ne démonte que le volet : un
 * formulaire modifié dans la colonne, restée montée, ne pose plus la
 * question ; un formulaire du volet la pose toujours, et une saisie dont la
 * place est inconnue aussi (une question de trop plutôt qu'une saisie perdue).
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { _viderSaisiesEnCours, inscrireSaisieEnCours, sortieRetenueParUneSaisie } from '../../lib/saisieEnCours';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

const matchMediaOrigine = window.matchMedia;

beforeEach(() => {
  _clearEscapeHandlers();
  _viderSaisiesEnCours();
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ skipDashboard: false, barreRepliee: false, modulesMasques: [] });
  usePanelStore.setState({
    showSettings: false, showSaveCommand: false, showContactModal: false, showProjectModal: false,
    showBoardPanel: false, showShortcuts: false, showPromptLibrary: false, showCommandPalette: false,
    showConversationSidebar: false,
  } as never);
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes('min-width: 1280px'),
    media: query, onchange: null, addListener: vi.fn(), removeListener: vi.fn(),
    addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
});

afterEach(() => {
  window.matchMedia = matchMediaOrigine;
  _clearEscapeHandlers();
  _viderSaisiesEnCours();
});

const boutons = () => within(screen.getByRole('group', { name: 'Vues' }));
const voletAffiche = () => screen.getByTestId('conversation-canvas-prototype').getAttribute('data-volet');

async function ouvrir(nom: string) {
  await act(async () => { fireEvent.click(boutons().getByRole('button', { name: nom })); });
}

describe('Q8 : le registre des saisies sait où vit chaque formulaire', () => {
  it('avec une zone, seules les saisies de la zone et celles sans place connue comptent', () => {
    const zone = document.createElement('section');
    const dedans = document.createElement('form');
    const dehors = document.createElement('form');
    zone.append(dedans);
    document.body.append(zone, dehors);
    const dansLaZone = (el: Element) => zone.contains(el);

    const retireDehors = inscrireSaisieEnCours(() => true, () => dehors);
    expect(sortieRetenueParUneSaisie(dansLaZone)).toBe(false);
    expect(sortieRetenueParUneSaisie()).toBe(true);
    retireDehors();

    const retireDedans = inscrireSaisieEnCours(() => true, () => dedans);
    expect(sortieRetenueParUneSaisie(dansLaZone)).toBe(true);
    retireDedans();

    const retireInconnue = inscrireSaisieEnCours(() => true);
    expect(sortieRetenueParUneSaisie(dansLaZone)).toBe(true);
    retireInconnue();
    zone.remove();
    dehors.remove();
  });
});

describe('Q8 : changer la vue du volet', () => {
  it('une saisie de la colonne ne retient plus le volet ; la colonne n’a pas bougé', async () => {
    render(<ConversationCanvasPrototype />);
    await ouvrir('Mail');
    expect(voletAffiche()).toBe('email');

    const formulaireDeLaColonne = document.createElement('form');
    screen.getByRole('main').prepend(formulaireDeLaColonne);
    const garde = vi.fn(() => true);
    inscrireSaisieEnCours(garde, () => formulaireDeLaColonne);

    await ouvrir('Agenda');
    expect(voletAffiche()).toBe('calendar');
    expect(garde).not.toHaveBeenCalled();
    expect(formulaireDeLaColonne.isConnected).toBe(true);
  });

  it('une saisie du volet retient toujours le changement de vue', async () => {
    render(<ConversationCanvasPrototype />);
    await ouvrir('Mail');
    const formulaireDuVolet = document.createElement('form');
    screen.getByRole('region', { name: 'Mail' }).append(formulaireDuVolet);
    const garde = vi.fn(() => true);
    inscrireSaisieEnCours(garde, () => formulaireDuVolet);

    await ouvrir('Agenda');
    expect(garde).toHaveBeenCalled();
    expect(voletAffiche()).toBe('email');
  });
});
