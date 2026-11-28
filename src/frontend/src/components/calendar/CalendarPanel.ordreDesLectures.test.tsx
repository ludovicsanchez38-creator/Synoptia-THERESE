import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import * as api from '../../services/api';
import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import { CalendarPanel } from './CalendarPanel';

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof api>()),
  getEmailAuthStatus: vi.fn().mockResolvedValue({ authenticated: false, accounts: [] }),
  listCalendars: vi.fn(),
  listEvents: vi.fn(),
  syncCalendar: vi.fn(),
}));

const agenda: api.Calendar = {
  id: 'local', account_id: null, summary: 'Mon agenda', description: null,
  timezone: 'Europe/Paris', primary: true, provider: 'local', synced_at: null,
};

function differee<T>() {
  let resolve!: (valeur: T) => void;
  let reject!: (erreur: Error) => void;
  const promise = new Promise<T>((résoudre, rejeter) => {
    resolve = résoudre;
    reject = rejeter;
  });
  return { promise, resolve, reject };
}

function rendezVous(id: string, summary: string, date: string): api.CalendarEvent {
  return {
    id, calendar_id: agenda.id, summary, description: null, location: null,
    start_datetime: date + 'T10:00:00Z', end_datetime: date + 'T11:00:00Z',
    start_date: null, end_date: null, all_day: false, attendees: null, recurrence: null,
    status: 'confirmed', synced_at: date + 'T09:00:00Z',
  };
}

const janvier = rendezVous('janvier', 'Atelier de janvier', '2027-01-20');
const fevrier = rendezVous('fevrier', 'Livraison de février', '2027-02-20');

function avancerEnFevrier() {
  fireEvent.click(screen.getByRole('button', { name: 'Période suivante' }));
}

async function attendreFevrier() {
  expect(screen.getByRole('heading', { name: 'Février 2027' })).toBeInTheDocument();
  expect(await screen.findByRole('button', { name: /Livraison de février/ })).toBeInTheDocument();
}

describe('Ordre des lectures de l’Agenda', () => {
  beforeEach(() => {
    vi.mocked(api.listEvents).mockReset().mockImplementation(async (_compte, _agenda, plage) =>
      new Date(plage?.time_min ?? '').getMonth() === 1 ? [fevrier] : [janvier]);
    vi.mocked(api.syncCalendar).mockReset();
    vi.mocked(api.listCalendars).mockResolvedValue([agenda]);
    useCalendarStore.setState({
      calendars: [], currentCalendarId: null, events: [], currentEventId: null,
      selectedDate: new Date(2027, 0, 20), viewMode: 'list', isEventFormOpen: false,
      showCancelled: false, searchQuery: '',
    });
    useEmailStore.setState({ accounts: [], currentAccountId: null, needsReauth: false });
  });

  it('garde les rendez-vous du mois affiché après une ancienne réponse réussie', async () => {
    const ancienne = differee<api.CalendarEvent[]>();
    vi.mocked(api.listEvents).mockReturnValueOnce(ancienne.promise);
    render(<CalendarPanel standalone />);
    await waitFor(() => expect(api.listEvents).toHaveBeenCalledTimes(1));

    avancerEnFevrier();
    await attendreFevrier();
    await act(async () => ancienne.resolve([janvier]));

    expect(screen.getByRole('button', { name: /Livraison de février/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Atelier de janvier/ })).toBeNull();
  });

  it('écarte une erreur de la période quittée', async () => {
    const ancienne = differee<api.CalendarEvent[]>();
    vi.mocked(api.listEvents).mockReturnValueOnce(ancienne.promise);
    render(<CalendarPanel standalone />);
    await waitFor(() => expect(api.listEvents).toHaveBeenCalledTimes(1));

    avancerEnFevrier();
    await attendreFevrier();
    await act(async () => ancienne.reject(new Error('réseau injoignable')));

    expect(screen.queryByText('Impossible de charger les événements')).toBeNull();
    expect(screen.getByRole('button', { name: /Livraison de février/ })).toBeInTheDocument();
  });

  it('relit le mois affiché si la synchronisation a démarré dans un autre mois', async () => {
    const synchro = differee<api.CalendarSyncResponse>();
    vi.mocked(api.syncCalendar).mockReturnValueOnce(synchro.promise);
    render(<CalendarPanel standalone />);
    await screen.findByRole('button', { name: /Atelier de janvier/ });

    const boutonSync = screen.getByRole('button', { name: "Synchroniser l'agenda" });
    fireEvent.click(boutonSync);
    avancerEnFevrier();
    await attendreFevrier();
    await act(async () => synchro.resolve({ calendars_synced: 1, events_synced: 2, synced_at: fevrier.synced_at }));

    expect(boutonSync).toBeEnabled();
    expect(api.listEvents).toHaveBeenLastCalledWith(undefined, agenda.id, expect.objectContaining({
      time_min: new Date(2027, 1, 1).toISOString(),
    }));
    expect(screen.getByRole('button', { name: /Livraison de février/ })).toBeInTheDocument();
  });
});
