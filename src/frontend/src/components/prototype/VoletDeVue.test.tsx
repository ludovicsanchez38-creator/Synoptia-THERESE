/**
 * THÉRÈSE 0.90, lot 3 : le volet de droite.
 *
 * Choix de Ludo du 05/12/2026 : cinq boutons en haut à droite, une vue à la
 * fois avec Agrandir, pleine page et Retour sous 1 280 px, « CRM » devenu
 * « Clients », un seul système à droite (les parcours dans le volet de leur
 * vue), la conversation qui reste. Corrections des personas : Ctrl+1 à
 * Ctrl+5 au survol, focus à l'ouverture et retour au déclencheur, Décision
 * qui garde sa question.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { _viderSaisiesEnCours } from '../../lib/saisieEnCours';
import { runAction } from '../../lib/actionRegistry';
import { useActionsStore } from '../../stores/actionsStore';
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

const racine = () => screen.getByTestId('conversation-canvas-prototype');
const boutonsDuHaut = () => within(screen.getByRole('group', { name: 'Vues' }));

beforeEach(() => {
  vi.clearAllMocks();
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
  poserLargeur(true);
});

afterEach(() => {
  window.matchMedia = matchMediaOrigine;
  _clearEscapeHandlers();
});

describe('Les cinq boutons du haut', () => {
  it('Mail, Agenda, Clients, Décision, Fichiers, chacun avec son raccourci au survol', () => {
    render(<ConversationCanvasPrototype />);
    const noms = boutonsDuHaut().getAllByRole('button').map((b) => b.textContent?.trim());
    expect(noms).toEqual(['Mail', 'Agenda', 'Clients', 'Décision', 'Fichiers']);
    // 0.90.1 : picto seul, le nom et le raccourci dans la bulle (`data-bulle`).
    expect(boutonsDuHaut().getByRole('button', { name: 'Clients' }).getAttribute('data-bulle')).toMatch(/^Clients · (Ctrl\+|⌘)3$/);
  });

  it('un clic ouvre la vue dans le volet, focus sur son titre ; un second la ferme et rend le focus au bouton', async () => {
    render(<ConversationCanvasPrototype />);
    const mail = boutonsDuHaut().getByRole('button', { name: 'Mail' });
    mail.focus();
    await act(async () => { fireEvent.click(mail); });
    const volet = screen.getByRole('region', { name: 'Mail' });
    expect(volet).toBeInTheDocument();
    expect(mail).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() => expect(document.activeElement).toBe(within(volet).getByRole('heading', { name: 'Mail' })));

    await act(async () => { fireEvent.click(mail); });
    expect(screen.queryByRole('region', { name: 'Mail' })).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(mail));
  });

  it('Ctrl+2 ouvre l’Agenda, Ctrl+2 le referme', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { fireEvent.keyDown(window, { key: '2', ctrlKey: true }); });
    expect(racine()).toHaveAttribute('data-volet', 'calendar');
    await act(async () => { fireEvent.keyDown(window, { key: '2', ctrlKey: true }); });
    expect(racine()).toHaveAttribute('data-volet', 'aucun');
  });

  // Lot 4 : une seule rangée de vrais onglets (Pipeline, Contacts, Activités, Pont Odoo).
  it('« CRM » s’appelle Clients, avec une rangée d’onglets Pipeline, Contacts, Activités et Pont Odoo', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('memory.open'); });
    const volet = screen.getByRole('region', { name: 'Clients' });
    const rangee = within(volet).getByRole('tablist', { name: 'Clients' });
    expect(within(rangee).getAllByRole('tab').map((t) => t.textContent)).toEqual(['Pipeline', 'Contacts', 'Activités', 'Pont Odoo']);
    expect(within(volet).getByRole('tab', { name: 'Contacts' })).toHaveAttribute('aria-selected', 'true');
    expect(racine()).toHaveAttribute('data-volet-vue', 'memory');
    await act(async () => { fireEvent.click(within(volet).getByRole('tab', { name: 'Pipeline' })); });
    expect(racine()).toHaveAttribute('data-volet-vue', 'crm');
    // Le store ne désigne que la colonne (l'accueil) : il n'a pas bougé.
    expect(useNavigationStore.getState().activeView).toBeNull();
  });
});

describe('Les raccourcis de la 0.89 mènent au même endroit', () => {
  it.each([
    ['Ctrl+E', 'e', false, 'data-volet-vue', 'email'],
    ['Ctrl+Maj+C', 'C', true, 'data-volet-vue', 'calendar'],
    ['Ctrl+P', 'p', false, 'data-volet-vue', 'crm'],
    ['Ctrl+M', 'm', false, 'data-volet-vue', 'memory'],
    ['Ctrl+Maj+F', 'F', true, 'data-volet-vue', 'memory'],
    ['Ctrl+D', 'd', false, 'data-volet', 'board'],
    ['Ctrl+O', 'o', false, 'data-volet-vue', 'files'],
    ['Ctrl+T', 't', false, 'data-embedded-view', 'tasks'],
    ['Ctrl+I', 'i', false, 'data-embedded-view', 'invoices'],
  ] as const)('%s', async (_nom, key, shiftKey, attribut, valeur) => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { fireEvent.keyDown(window, { key, ctrlKey: true, shiftKey }); });
    await waitFor(() => expect(racine()).toHaveAttribute(attribut, valeur));
  });
});

describe('Le volet à côté de la conversation (1 280 px et plus)', () => {
  it('la conversation reste ouverte à côté ; Agrandir la masque sans la démonter, Réduire la rend', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Nouvelle conversation' })); });
    expect(screen.getByTestId('prototype-chat-surface')).toBeInTheDocument();
    await act(async () => { fireEvent.click(boutonsDuHaut().getByRole('button', { name: 'Fichiers' })); });
    expect(screen.getByTestId('prototype-chat-surface')).toBeVisible();

    // Lot 7 : rien n'est annoncé à l'ouverture, seulement au geste.
    const annonce = () => document.querySelector('[data-annonce-du-volet]');
    expect(annonce()).toHaveAttribute('role', 'status');
    expect(annonce()).toHaveTextContent('');
    const agrandir = screen.getByRole('button', { name: 'Agrandir' });
    expect(agrandir).not.toHaveAttribute('aria-pressed');
    await act(async () => { fireEvent.click(agrandir); });
    expect(screen.getByTestId('coque-colonne')).toHaveClass('hidden');
    expect(screen.getByTestId('prototype-chat-surface')).toBeInTheDocument();
    expect(annonce()).toHaveTextContent('Fichiers agrandi, sur toute la largeur.');

    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Réduire' })); });
    expect(screen.getByTestId('coque-colonne')).not.toHaveClass('hidden');
    expect(annonce()).toHaveTextContent('Fichiers réduit, à côté de l’écran principal.');
  });

  it('une vue à la fois : un outil remplace le volet, et le volet remplace l’outil', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { fireEvent.click(boutonsDuHaut().getByRole('button', { name: 'Agenda' })); });
    await act(async () => { runAction('actions.open'); });
    // Actions s'ancre à droite : il ferme le volet, jamais par-dessus.
    expect(racine()).toHaveAttribute('data-volet', 'aucun');
    await act(async () => { fireEvent.click(boutonsDuHaut().getByRole('button', { name: 'Agenda' })); });
    expect(useActionsStore.getState().isPanelOpen).toBe(false);
  });

  it('un parcours s’ouvre dans le volet de sa vue, sous le nom du bouton (Écrire → Mail)', async () => {
    window.history.replaceState({}, '', '/?interface=conversation-canvas&scenario=email');
    render(<ConversationCanvasPrototype />);
    expect(racine()).toHaveAttribute('data-volet', 'email');
    expect(screen.getByRole('region', { name: 'Mail' })).toBeInTheDocument();
    // Un seul en-tête : pas de second bouton de fermeture du panneau.
    expect(screen.queryByRole('button', { name: 'Fermer ce panneau' })).toBeNull();
    // Le bouton Mail est allumé ; un appui ferme le parcours.
    const mail = boutonsDuHaut().getByRole('button', { name: 'Mail' });
    expect(mail).toHaveAttribute('aria-pressed', 'true');
    await act(async () => { fireEvent.click(mail); });
    expect(racine()).toHaveAttribute('data-volet', 'aucun');
  });

  it.each([
    ['memory', 'crm', 'Clients'],
    ['meeting', 'calendar', 'Agenda'],
    ['email', 'email', 'Mail'],
  ] as const)('le parcours %s s’ouvre dans le volet %s', async (scenario, volet, nom) => {
    window.history.replaceState({}, '', `/?interface=conversation-canvas&scenario=${scenario}`);
    render(<ConversationCanvasPrototype />);
    expect(racine()).toHaveAttribute('data-volet', volet);
    expect(screen.getByRole('region', { name: nom })).toBeInTheDocument();
    expect(boutonsDuHaut().getByRole('button', { name: nom })).toHaveAttribute('aria-pressed', 'true');
  });

  it('Décider : « Nouvelle question » ouvre l’écran Décision, le seul (Q6)', async () => {
    window.history.replaceState({}, '', '/?interface=conversation-canvas&scenario=board');
    render(<ConversationCanvasPrototype />);
    // Comme dans la 0.89, le panneau n'apparaît qu'après la carte.
    expect(racine()).toHaveAttribute('data-volet', 'aucun');
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Nouvelle question' })); });
    expect(racine()).toHaveAttribute('data-volet', 'board');
    // Q6 (05/12) : plus de parcours à part, l'écran Décision du volet.
    expect(document.querySelector('[role="region"][data-volet="board"]')).toBeNull();
    expect(within(screen.getByTestId('volet-decision')).getByTestId('board-new-form')).toBeInTheDocument();
    expect(boutonsDuHaut().getByRole('button', { name: 'Décision' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('l’Atelier prend la même place, sans allumer un bouton du volet', async () => {
    window.history.replaceState({}, '', '/?interface=conversation-canvas&scenario=atelier');
    render(<ConversationCanvasPrototype />);
    expect(racine()).toHaveAttribute('data-volet', 'aucun');
    expect(document.getElementById('prototype-context-canvas-title')).not.toBeNull();
    expect(boutonsDuHaut().getAllByRole('button').filter((b) => b.getAttribute('aria-pressed') === 'true')).toEqual([]);
  });

  it('P-142 : une vue du volet se rouvre dans le volet après un rechargement', async () => {
    sessionStorage.clear();
    const { unmount } = render(<ConversationCanvasPrototype />);
    await act(async () => { fireEvent.click(boutonsDuHaut().getByRole('button', { name: 'Agenda' })); });
    expect(sessionStorage.getItem('therese:vue-quittee')).toBe('calendar');
    unmount();
    render(<ConversationCanvasPrototype />);
    await act(async () => { await Promise.resolve(); });
    await waitFor(() => expect(racine()).toHaveAttribute('data-volet-vue', 'calendar'));
    sessionStorage.clear();
  });

  it('Échap ferme le volet', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { fireEvent.click(boutonsDuHaut().getByRole('button', { name: 'Fichiers' })); });
    await act(async () => { fireEvent.keyDown(window, { key: 'Escape' }); });
    expect(racine()).toHaveAttribute('data-volet', 'aucun');
  });
});

describe('Sous 1 280 px : pleine page, Retour', () => {
  beforeEach(() => poserLargeur(false));

  it('la vue passe en pleine page, la barre se replie, Retour revient à l’écran d’avant', async () => {
    render(<ConversationCanvasPrototype />);
    const agenda = boutonsDuHaut().getByRole('button', { name: 'Agenda' });
    await act(async () => { fireEvent.click(agenda); });
    expect(racine()).toHaveAttribute('data-volet-plein', 'true');
    expect(screen.getByTestId('coque-colonne')).toHaveClass('hidden');
    expect(screen.getByTestId('barre-laterale')).toHaveAttribute('data-repliee', 'true');
    expect(screen.queryByRole('button', { name: 'Agrandir' })).toBeNull();

    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Retour : fermer Agenda' })); });
    expect(racine()).toHaveAttribute('data-volet', 'aucun');
    expect(screen.getByTestId('coque-colonne')).not.toHaveClass('hidden');
    expect(screen.getByTestId('barre-laterale')).toHaveAttribute('data-repliee', 'false');
  });
});

describe('Décision garde sa question', () => {
  it('fermer le volet ne perd pas la question ; le rouvrir la retrouve', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { fireEvent.click(boutonsDuHaut().getByRole('button', { name: 'Décision' })); });
    const question = await screen.findByLabelText('Question stratégique');
    fireEvent.change(question, { target: { value: 'Faut-il embaucher un alternant en janvier ?' } });

    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Fermer Décision' })); });
    expect(racine()).toHaveAttribute('data-volet', 'aucun');
    expect(screen.getByTestId('volet-decision')).not.toBeVisible();

    await act(async () => { fireEvent.click(boutonsDuHaut().getByRole('button', { name: 'Décision' })); });
    expect(screen.getByLabelText('Question stratégique')).toHaveValue('Faut-il embaucher un alternant en janvier ?');
  });

  it('l’action « board.open » (palette, lien, parcours) ouvre le volet, plus de fenêtre modale', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { usePanelStore.getState().toggleBoardPanel(); });
    await waitFor(() => expect(racine()).toHaveAttribute('data-volet', 'board'));
    expect(usePanelStore.getState().showBoardPanel).toBe(false);
    expect(screen.queryByRole('dialog', { name: 'Décision' })).toBeNull();
  });
});

describe('Les modules masqués (Paramètres > Affichage) restent masqués', () => {
  it('un bouton suit son module ; Clients se rabat sur l’onglet visible ; le raccourci se tait', async () => {
    usePersonalisationStore.setState({ modulesMasques: ['decision-board', 'crm'] });
    render(<ConversationCanvasPrototype />);
    const noms = boutonsDuHaut().getAllByRole('button').map((b) => b.textContent?.trim());
    expect(noms).toEqual(['Mail', 'Agenda', 'Clients', 'Fichiers']);

    await act(async () => { fireEvent.keyDown(window, { key: '4', ctrlKey: true }); });
    expect(racine()).toHaveAttribute('data-volet', 'aucun');

    await act(async () => { fireEvent.click(boutonsDuHaut().getByRole('button', { name: 'Clients' })); });
    expect(racine()).toHaveAttribute('data-volet-vue', 'memory');
    expect(within(screen.getByRole('region', { name: 'Clients' })).queryByRole('group', { name: 'Clients' })).toBeNull();
  });
});
