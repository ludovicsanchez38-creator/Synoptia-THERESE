/**
 * Revue Codex n°13 du cycle 11 (23/09/2026), tiroir des conversations.
 *
 * B-991 (R-4) : choisir une conversation (ou en commencer une) sélectionnait
 * la conversation et posait la vue chat AVANT que la coque ne consulte la
 * saisie en cours : « Continuer la saisie » laissait un formulaire affiché
 * sur une navigation déjà passée au chat.
 *
 * B-992 (R-6) : Échap, focus dans le tiroir, fermait tout le tiroir alors
 * que son menu d'actions (ou le renommage, ou la confirmation) était ouvert.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { _viderSaisiesEnCours, inscrireSaisieEnCours } from '../../lib/saisieEnCours';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { runAction } from '../../lib/actionRegistry';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';
import { PrototypeConversationDrawer } from './PrototypeConversationDrawer';
import { vueDeLaCoque } from '../../test/barreDeLaCoque';

const CONVERSATION = {
  id: 'conversation-1', title: 'Préparation rendez-vous réel', messages: [], messageCount: 3,
  createdAt: new Date(), updatedAt: new Date(), synced: true,
};

beforeEach(() => {
  _clearEscapeHandlers();
  _viderSaisiesEnCours();
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  useChatStore.setState({ conversations: [CONVERSATION] as never, currentConversationId: null, isStreaming: false });
  useNavigationStore.setState({ activeView: 'tasks', history: [] } as never);
  usePanelStore.setState({
    showSettings: false, showSaveCommand: false, showContactModal: false, showProjectModal: false,
    showBoardPanel: false, showShortcuts: false, showPromptLibrary: false, showCommandPalette: false,
    showConversationSidebar: false,
  } as never);
});
afterEach(() => { _clearEscapeHandlers(); _viderSaisiesEnCours(); });

describe('B-991 : le tiroir consulte la saisie en cours avant de naviguer', () => {
  it('conversation choisie avec un formulaire modifié : rien ne bouge, la question est posée', () => {
    const garde = vi.fn(() => true);
    inscrireSaisieEnCours(garde);
    const onOpenChat = vi.fn();
    const onClose = vi.fn();
    render(<PrototypeConversationDrawer onClose={onClose} onOpenChat={onOpenChat} />);

    fireEvent.click(screen.getByRole('button', { name: /^Préparation rendez-vous réel/ }));
    expect(garde).toHaveBeenCalledTimes(1);
    // Le tiroir se ferme pour laisser voir la question posée par le formulaire.
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(useChatStore.getState().currentConversationId).toBeNull();
    expect(useNavigationStore.getState().activeView).toBe('tasks');
    expect(onOpenChat).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Nouvelle conversation' }));
    expect(useChatStore.getState().conversations).toHaveLength(1);
    expect(onOpenChat).not.toHaveBeenCalled();
  });

  it.each(['réponse', 'saisie'])('libère le dialogue de la coque pendant une %s', async (motif) => {
    useNavigationStore.setState({ activeView: 'chat', history: [] });
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('conversations.toggle'); });
    const tiroir = await screen.findByTestId('prototype-conversation-drawer');
    const garde = vi.fn(() => true);
    if (motif === 'réponse') {
      act(() => useChatStore.setState({ isStreaming: true }));
    } else {
      inscrireSaisieEnCours(garde);
    }
    fireEvent.click(within(tiroir).getByRole('button', { name: 'Nouvelle conversation' }));
    expect(usePanelStore.getState().showConversationSidebar).toBe(false);
    await waitFor(() => expect(tiroir).not.toBeInTheDocument());
    if (motif === 'réponse') {
      const rester = screen.getByRole('button', { name: 'Rester dans ce fil' });
      expect(rester.closest('[inert]')).toBeNull();
      const ouvrir = screen.getByRole('button', { name: 'Ouvrir la nouvelle conversation' });
      expect(ouvrir).toBeDisabled();
      act(() => useChatStore.setState({ isStreaming: false }));
      expect(ouvrir).toBeEnabled();
      fireEvent.click(rester);
    } else {
      expect(garde).toHaveBeenCalledTimes(1);
    }
    expect(useChatStore.getState().conversations).toHaveLength(1);
    expect(useChatStore.getState().currentConversationId).toBeNull();
  });

  it('témoin : sans saisie en cours, la conversation s’ouvre', () => {
    const onOpenChat = vi.fn();
    render(<PrototypeConversationDrawer onClose={vi.fn()} onOpenChat={onOpenChat} />);
    fireEvent.click(screen.getByRole('button', { name: /^Préparation rendez-vous réel/ }));
    expect(useChatStore.getState().currentConversationId).toBe('conversation-1');
    expect(onOpenChat).toHaveBeenCalledTimes(1);
  });
});

describe('B-992 : Échap ferme d’abord le menu du tiroir, par le vrai chemin clavier', () => {
  it('menu ouvert : Échap le ferme et garde le tiroir ; Échap suivant ferme le tiroir', async () => {
    useNavigationStore.setState({ activeView: 'chat', history: [] } as never);
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('conversations.toggle'); });
    await waitFor(() => screen.getByTestId('prototype-conversation-drawer'));

    fireEvent.click(within(screen.getByTestId('prototype-conversation-drawer')).getByRole('button', { name: 'Actions pour Préparation rendez-vous réel' }));
    expect(screen.getByRole('menuitem', { name: 'Renommer' })).toHaveFocus();

    await act(async () => { fireEvent.keyDown(window, { key: 'Escape' }); });
    expect(screen.queryByRole('menu')).toBeNull();
    expect(screen.queryByTestId('prototype-conversation-drawer')).not.toBeNull();

    await act(async () => { fireEvent.keyDown(window, { key: 'Escape' }); });
    await waitFor(() => expect(screen.queryByTestId('prototype-conversation-drawer')).toBeNull());
  });
});

describe('B-994 : une navigation posée dans le store respecte la saisie en cours', () => {
  const vueAffichee = () => vueDeLaCoque(screen.getByTestId('conversation-canvas-prototype'));

  it('vue demandée par le registre ou la palette pendant une saisie retenue : le store revient à la vue affichée', async () => {
    useNavigationStore.setState({ activeView: null, history: [] } as never);
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('tasks.open'); });
    await waitFor(() => expect(vueAffichee()).toBe('tasks'));

    const garde = vi.fn(() => true);
    const desinscrire = inscrireSaisieEnCours(garde);
    await act(async () => { runAction('memory.open'); });
    expect(garde).toHaveBeenCalled();
    expect(vueAffichee()).toBe('tasks');
    expect(useNavigationStore.getState().activeView).toBe('tasks');

    await act(async () => { window.dispatchEvent(new CustomEvent('therese:client-action', { detail: { actionId: 'memory.open' } })); });
    expect(vueAffichee()).toBe('tasks');
    expect(useNavigationStore.getState().activeView).toBe('tasks');

    // Saisie abandonnée : la même demande aboutit, le store et l'écran s'accordent.
    desinscrire();
    await act(async () => { runAction('memory.open'); });
    await waitFor(() => expect(vueAffichee()).toBe('memory'));
    // 0.90 : les Contacts s'ouvrent dans le volet Clients ; le store désigne
    // la colonne, restée sur Tâches. Écran et store s'accordent toujours.
    expect(useNavigationStore.getState().activeView).toBe('tasks');
  });
});

describe('B-1004 : demander la vue déjà affichée ne pose pas la question', () => {
  it('« Ouvrir les Tâches » depuis la vue Tâches avec une saisie retenue : aucune question', async () => {
    useNavigationStore.setState({ activeView: null, history: [] } as never);
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('tasks.open'); });
    await waitFor(() => expect(vueDeLaCoque(screen.getByTestId('conversation-canvas-prototype'))).toBe('tasks'));
    const garde = vi.fn(() => true);
    inscrireSaisieEnCours(garde);
    await act(async () => { window.dispatchEvent(new CustomEvent('therese:client-action', { detail: { actionId: 'tasks.open' } })); });
    expect(garde).not.toHaveBeenCalled();
    expect(vueDeLaCoque(screen.getByTestId('conversation-canvas-prototype'))).toBe('tasks');
  });
});

describe('B-1008 : Échap dans le renommage du tiroir n’annule que le renommage', () => {
  it('le champ se ferme, le tiroir reste ouvert', async () => {
    useNavigationStore.setState({ activeView: 'chat', history: [] } as never);
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('conversations.toggle'); });
    await waitFor(() => screen.getByTestId('prototype-conversation-drawer'));
    fireEvent.click(within(screen.getByTestId('prototype-conversation-drawer')).getByRole('button', { name: 'Actions pour Préparation rendez-vous réel' }));
    fireEvent.click(screen.getByRole('menuitem', { name: 'Renommer' }));
    const champ = screen.getByLabelText('Nouveau titre');
    // Dans Chromium, React rend entre deux écouteurs : la coque voyait alors
    // un tiroir sans overlay et le fermait. jsdom ne rejoue pas ce rendu
    // intermédiaire ; on mesure donc que l'Échap déjà traité par le champ
    // n'atteint plus l'écouteur de la coque.
    const surWindow = vi.fn();
    window.addEventListener('keydown', surWindow);
    await act(async () => { fireEvent.keyDown(champ, { key: 'Escape' }); });
    window.removeEventListener('keydown', surWindow);
    expect(surWindow).not.toHaveBeenCalled();
    expect(screen.queryByLabelText('Nouveau titre')).toBeNull();
    expect(screen.queryByTestId('prototype-conversation-drawer')).not.toBeNull();
  });
});
