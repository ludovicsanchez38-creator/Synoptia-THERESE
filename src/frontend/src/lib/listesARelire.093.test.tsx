/**
 * 0.93 : « décale à vendredi », carte acceptée, et l'agenda ouvert à côté du fil montrait encore jeudi.
 * Une vue ouverte relit sa liste, avec ses filtres du moment ; une vue fermée ne demande rien.
 */
import { act, render, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import * as api from '../services/api';
import { useCalendarStore } from '../stores/calendarStore';
import { useEmailStore } from '../stores/emailStore';
import { useTaskStore } from '../stores/taskStore';
import { LISTES_A_RELIRE, useRelireApresUnGeste } from './listesARelire';

const { CALENDRIER } = vi.hoisted(() => ({
  CALENDRIER: { id: 'cal-1', account_id: null, summary: 'Mon calendrier', timezone: 'Europe/Paris', primary: true, provider: 'local', synced_at: null } as never,
}));

vi.mock('../services/api', async () => {
  const reel = await vi.importActual<typeof import('../services/api')>('../services/api');
  return {
    ...reel, listCalendars: vi.fn().mockResolvedValue([CALENDRIER]), listEvents: vi.fn().mockResolvedValue([]), listTasks: vi.fn().mockResolvedValue([]),
    getEmailAuthStatus: vi.fn().mockResolvedValue({ authenticated: false, accounts: [] }), listProjects: vi.fn().mockResolvedValue([]),
  };
});

import { CalendarPanel } from '../components/calendar/CalendarPanel';
import { TasksPanel } from '../components/tasks/TasksPanel';

const geste = () => act(async () => { window.dispatchEvent(new CustomEvent(LISTES_A_RELIRE)); });

describe('après une carte acceptée, les listes ouvertes se relisent', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useCalendarStore.setState({ calendars: [CALENDRIER], currentCalendarId: 'cal-1', events: [], viewMode: 'month', selectedDate: new Date(2026, 11, 22) });
    useEmailStore.setState({ accounts: [], currentAccountId: null, needsReauth: false });
    useTaskStore.setState({ tasks: [] });
  });

  it('l’agenda', async () => {
    render(<CalendarPanel standalone />);
    await waitFor(() => expect(api.listEvents).toHaveBeenCalled());
    const avant = vi.mocked(api.listEvents).mock.calls.length;
    await geste();
    await waitFor(() => expect(vi.mocked(api.listEvents).mock.calls.length).toBe(avant + 1));
  });

  it('les tâches', async () => {
    render(<TasksPanel standalone />);
    await waitFor(() => expect(api.listTasks).toHaveBeenCalled());
    const avant = vi.mocked(api.listTasks).mock.calls.length;
    await geste();
    await waitFor(() => expect(vi.mocked(api.listTasks).mock.calls.length).toBe(avant + 1));
  });

  it('avec la dernière version de la lecture, et plus rien une fois fermée', async () => {
    const [premiere, seconde] = [vi.fn(), vi.fn()];
    const Vue = ({ ouverte, lire }: { ouverte: boolean; lire: () => void }) => { useRelireApresUnGeste(ouverte, lire); return null; };
    const { rerender } = render(<Vue ouverte lire={premiere} />);
    rerender(<Vue ouverte lire={seconde} />);
    await geste();
    rerender(<Vue ouverte={false} lire={seconde} />);
    await geste();
    expect(premiere).not.toHaveBeenCalled();
    expect(seconde).toHaveBeenCalledOnce();
  });
});
