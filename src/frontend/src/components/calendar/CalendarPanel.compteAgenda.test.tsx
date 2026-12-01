import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import * as api from '../../services/api';
import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import { CalendarPanel } from './CalendarPanel';

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof api>()),
  getEmailAuthStatus: vi.fn().mockResolvedValue({ authenticated: true, accounts: [] }),
  listCalendars: vi.fn(),
  listEvents: vi.fn(),
  syncCalendar: vi.fn(),
}));

const google: api.Calendar = {
  id: 'agenda-google', account_id: 'google', summary: 'Agenda Google', description: null,
  timezone: 'Europe/Paris', primary: true, provider: 'google', synced_at: null,
};
const caldav: api.Calendar = {
  ...google, id: 'agenda-caldav', account_id: null, summary: 'Agenda CalDAV', provider: 'caldav',
};

describe('L’Agenda reconnaît le fournisseur qui répond', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useCalendarStore.setState({
      calendars: [], currentCalendarId: null, events: [], currentEventId: null,
      isEventFormOpen: false, draftEvent: {},
    });
    useEmailStore.setState({
      accounts: [
        { id: 'google', provider: 'gmail', email: 'google@example.invalid' },
        { id: 'imap', provider: 'imap', email: 'imap@example.invalid' },
      ] as never,
      currentAccountId: 'imap', needsReauth: false,
    });
  });

  it('identifie une session Google expirée en lisant son agenda avec Courrier sur IMAP', async () => {
    vi.mocked(api.listCalendars).mockResolvedValue([google]);
    vi.mocked(api.listEvents)
      .mockRejectedValueOnce(new Error('OAuth credentials not found. Please reconnect your account.'))
      .mockResolvedValue([]);

    render(<CalendarPanel standalone />);

    await waitFor(() => expect(api.listEvents).toHaveBeenCalledWith('google', google.id, expect.any(Object)));
    expect(api.listCalendars).toHaveBeenCalledWith('imap');
    expect(await screen.findByRole('alert')).toHaveTextContent('Connexion Google expirée.');
    expect(useEmailStore.getState().currentAccountId).toBe('imap');
    expect(useEmailStore.getState().needsReauth).toBe(false);

    fireEvent.click(screen.getByRole('button', { name: 'Période suivante' }));
    await waitFor(() => expect(api.listEvents).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
  });

  it('ne demande pas à un second compte Gmail de se reconnecter pour un agenda en cache', async () => {
    const { accounts } = useEmailStore.getState();
    useEmailStore.setState({
      accounts: [...accounts, { id: 'autre-google', provider: 'gmail', email: 'autre@example.invalid' } as never],
      currentAccountId: 'autre-google',
    });
    useCalendarStore.setState({ calendars: [google], currentCalendarId: google.id });
    vi.mocked(api.listCalendars).mockRejectedValue(new Error('réseau injoignable'));
    vi.mocked(api.listEvents).mockRejectedValue(new Error('OAuth credentials not found. Please reconnect your account.'));

    render(<CalendarPanel standalone />);

    await waitFor(() => expect(api.listEvents).toHaveBeenCalledWith('google', google.id, expect.any(Object)));
    expect(api.listCalendars).toHaveBeenCalledWith('autre-google');
    await screen.findByText(/Connexion Google expirée/);
    expect(useEmailStore.getState().needsReauth).toBe(false);
    expect(screen.getByRole('alert')).toHaveTextContent('Connexion Google expirée.');
  });

  it('garde le conseil CalDAV quand la synchronisation groupée échoue avec Gmail actif', async () => {
    useEmailStore.getState().setCurrentAccount('google');
    vi.mocked(api.listCalendars).mockResolvedValue([caldav]);
    vi.mocked(api.listEvents).mockResolvedValue([]);
    vi.mocked(api.syncCalendar).mockRejectedValue(new Error(
      'Synchronisation CalDAV impossible. Ouvre Agenda > Calendriers, vérifie ta connexion, '
      + "l'adresse du serveur et ton mot de passe d'application, puis relance la synchronisation. "
      + "Si le calendrier a changé sur le serveur, ajoute-le à nouveau dans Calendriers.",
    ));

    render(<CalendarPanel standalone />);
    await waitFor(() => expect(api.listEvents).toHaveBeenCalledWith(undefined, caldav.id, expect.any(Object)));
    fireEvent.click(screen.getByRole('button', { name: "Synchroniser l'agenda" }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Synchronisation CalDAV impossible.');
    expect(api.syncCalendar).toHaveBeenCalledWith('google');
    expect(useEmailStore.getState().needsReauth).toBe(false);
  });
});
