/**
 * THÉRÈSE 0.90, lot 4 : les vues dans le volet.
 *
 * - un seul en-tête par volet : la vue montée dans le volet ne répète pas son
 *   titre (« Email », « Agenda », « Pipeline », « Contacts ») ;
 * - l'Agenda du volet s'ouvre en Semaine tant que la personne n'a choisi
 *   aucune vue ; un choix fait à la main est gardé ;
 * - Clients : une seule rangée de vrais onglets (Pipeline, Contacts,
 *   Activités, Pont Odoo) ; la vue Pipeline n'affiche plus la sienne ;
 * - le Pipeline se range selon la largeur de son conteneur, pas de la fenêtre ;
 * - un seul style de bouton « Nouveau ».
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({
  getEmailAuthStatus: vi.fn(),
  listCalendars: vi.fn(),
  listEvents: vi.fn(),
  syncCalendar: vi.fn(),
}));

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return {
    ...reel,
    getEmailAuthStatus: (...a: unknown[]) => api.getEmailAuthStatus(...a),
    listCalendars: (...a: unknown[]) => api.listCalendars(...a),
    listEvents: (...a: unknown[]) => api.listEvents(...a),
    syncCalendar: (...a: unknown[]) => api.syncCalendar(...a),
    listProjects: vi.fn().mockResolvedValue([]),
    listActivities: vi.fn().mockResolvedValue([]),
  };
});

import { DansLeVolet } from '../../lib/dansLeVolet';
import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { runAction } from '../../lib/actionRegistry';
import { useCalendarStore } from '../../stores/calendarStore';
import { useChatStore } from '../../stores/chatStore';
import { useContactsStore } from '../../stores/contactsStore';
import { useCRMStore } from '../../stores/crmStore';
import { useEmailStore } from '../../stores/emailStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { CalendarPanel } from '../calendar/CalendarPanel';
import { CRMPanel } from '../crm/CRMPanel';
import { PipelineView } from '../crm/PipelineView';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

const AGENDA_LOCAL = {
  id: 'cal-1', account_id: null, summary: 'Agenda Atelier', description: null,
  timezone: 'Europe/Paris', primary: true, provider: 'local', synced_at: null,
} as never;

function semerLAgenda(etat: Record<string, unknown> = {}) {
  useCalendarStore.setState({
    calendars: [AGENDA_LOCAL], currentCalendarId: 'cal-1', events: [], currentEventId: null,
    isEventFormOpen: false, viewMode: 'month', viewModeChoisi: false, selectedDate: new Date(2026, 11, 5),
    draftEvent: {}, showCancelled: false, searchQuery: '', lastSyncAt: null, ...etat,
  } as never);
}

async function laisserPasser() {
  for (let tour = 0; tour < 6; tour++) await act(async () => { await Promise.resolve(); });
}

beforeEach(() => {
  vi.clearAllMocks();
  _clearEscapeHandlers();
  api.getEmailAuthStatus.mockResolvedValue({ authenticated: false, accounts: [] });
  api.listCalendars.mockResolvedValue([AGENDA_LOCAL]);
  api.listEvents.mockResolvedValue([]);
  api.syncCalendar.mockResolvedValue({ synced_at: '2026-12-05T10:00:00Z' });
  useEmailStore.setState({ accounts: [], currentAccountId: null, needsReauth: false } as never);
  useCRMStore.setState({ projects: [], activeTab: 'pipeline' });
  useContactsStore.setState({ contacts: [], selectedContactId: null, truncated: false });
});

describe('Agenda : un seul en-tête, la Semaine par défaut dans le volet', () => {
  it('hors du volet, la vue garde son titre et la vue retenue (Mois)', async () => {
    semerLAgenda();
    render(<CalendarPanel standalone />);
    await waitFor(() => expect(screen.getByText('Agenda', { selector: 'p' })).toBeInTheDocument());
    await laisserPasser();
    expect(useCalendarStore.getState().viewMode).toBe('month');
  });

  it('dans le volet : plus de titre « Agenda », et la Semaine tant qu’aucune vue n’est choisie', async () => {
    semerLAgenda();
    render(<DansLeVolet.Provider value><CalendarPanel standalone /></DansLeVolet.Provider>);
    await screen.findByTestId('calendar-panel');
    await laisserPasser();
    expect(screen.queryByText('Agenda', { selector: 'p' })).toBeNull();
    expect(useCalendarStore.getState().viewMode).toBe('week');
    expect(screen.getByRole('button', { name: 'Semaine' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('un Mois choisi à la main est gardé, dans le volet aussi', async () => {
    semerLAgenda({ viewMode: 'week' });
    const { unmount } = render(<DansLeVolet.Provider value><CalendarPanel standalone /></DansLeVolet.Provider>);
    await screen.findByTestId('calendar-panel');
    fireEvent.click(screen.getByRole('button', { name: 'Mois' }));
    expect(useCalendarStore.getState()).toMatchObject({ viewMode: 'month', viewModeChoisi: true });
    unmount();
    render(<DansLeVolet.Provider value><CalendarPanel standalone /></DansLeVolet.Provider>);
    await screen.findByTestId('calendar-panel');
    await laisserPasser();
    expect(useCalendarStore.getState().viewMode).toBe('month');
  });

  it('« Nouveau rendez-vous » est le bouton Nouveau commun', async () => {
    semerLAgenda();
    render(<DansLeVolet.Provider value><CalendarPanel standalone /></DansLeVolet.Provider>);
    expect(await screen.findByRole('button', { name: 'Nouveau rendez-vous' })).toHaveAttribute('data-bouton-nouveau');
  });
});

describe('Pipeline dans le volet : ni troisième « Pipeline », ni seconde rangée d’onglets', () => {
  it('hors du volet : le titre et les onglets internes de la 0.89', async () => {
    render(<CRMPanel standalone />);
    expect(await screen.findByRole('tablist', { name: 'Vues du CRM' })).toBeInTheDocument();
    expect(screen.getByText('Pipeline', { selector: 'p' })).toBeInTheDocument();
  });

  it('dans le volet : ni titre, ni onglets ; la zone suit l’onglet du volet', async () => {
    useCRMStore.setState({ activeTab: 'activities' });
    render(<DansLeVolet.Provider value><CRMPanel standalone /></DansLeVolet.Provider>);
    await screen.findByTestId('crm-panel');
    expect(screen.queryByRole('tablist')).toBeNull();
    expect(screen.queryByText('Pipeline', { selector: 'p' })).toBeNull();
    expect(screen.getByRole('group', { name: 'Activités' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Nouveau contact' })).toHaveAttribute('data-bouton-nouveau');
  });

  it('les étapes se rangent selon le conteneur : plusieurs lignes en étroit, une ligne à partir de 64 rem', () => {
    render(<PipelineView contacts={[]} onContactClick={vi.fn()} onStageChange={vi.fn()} />);
    const grille = screen.getByRole('region', { name: 'Étapes du pipeline' });
    expect(grille.parentElement?.parentElement).toHaveClass('@container');
    expect(grille.className).toContain('grid-cols-[repeat(auto-fill,minmax(14rem,1fr))]');
    expect(grille.className).toContain('@5xl:grid-flow-col');
    expect(grille.className).not.toMatch(/(^|\s)overflow-x-auto/);
    expect(grille.className).not.toMatch(/max-\[\d+px\]/);
  });
});

describe('Le volet Clients : une seule rangée de vrais onglets', () => {
  beforeEach(() => {
    window.history.replaceState({}, '', '/?interface=conversation-canvas');
    useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
    useNavigationStore.setState(useNavigationStore.getInitialState());
    usePersonalisationStore.setState({ modulesMasques: [], barreRepliee: false, skipDashboard: false });
  });

  it('les flèches passent d’un onglet à l’autre ; Activités et Pont Odoo commandent la vue Pipeline', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('crm.open'); });
    const volet = screen.getByRole('region', { name: 'Clients' });
    const pipeline = within(volet).getByRole('tab', { name: 'Pipeline' });
    expect(pipeline).toHaveAttribute('aria-selected', 'true');
    expect(pipeline).toHaveAttribute('aria-controls', 'volet-de-vue-panneau');
    expect(within(volet).getByRole('tabpanel')).toHaveAttribute('aria-labelledby', pipeline.id);

    pipeline.focus();
    await act(async () => { fireEvent.keyDown(pipeline, { key: 'ArrowRight' }); });
    expect(within(volet).getByRole('tab', { name: 'Contacts' })).toHaveAttribute('aria-selected', 'true');
    expect(document.activeElement).toBe(within(volet).getByRole('tab', { name: 'Contacts' }));

    await act(async () => { fireEvent.click(within(volet).getByRole('tab', { name: 'Activités' })); });
    expect(useCRMStore.getState().activeTab).toBe('activities');
    await act(async () => { fireEvent.keyDown(within(volet).getByRole('tab', { name: 'Activités' }), { key: 'End' }); });
    expect(useCRMStore.getState().activeTab).toBe('odoo');
    expect(within(volet).getByRole('tab', { name: 'Pont Odoo' })).toHaveAttribute('aria-selected', 'true');
  });

  it('la vue Pipeline qui change d’onglet d’elle-même : la rangée suit', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('crm.open'); });
    const volet = screen.getByRole('region', { name: 'Clients' });
    await act(async () => { useCRMStore.getState().setActiveTab('activities'); });
    expect(within(volet).getByRole('tab', { name: 'Activités' })).toHaveAttribute('aria-selected', 'true');
  });

  it('le module Pipeline masqué : un seul onglet, pas de rangée', async () => {
    usePersonalisationStore.setState({ modulesMasques: ['crm'] });
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('memory.open'); });
    const volet = screen.getByRole('region', { name: 'Clients' });
    expect(within(volet).queryByRole('tablist')).toBeNull();
  });
});
