import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import * as api from '../../services/api';
import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import { CalendarPanel } from './CalendarPanel';

vi.mock('../../services/api', async () => ({
  ...await vi.importActual<typeof import('../../services/api')>('../../services/api'),
  listCalendars: vi.fn(),
  listEvents: vi.fn().mockResolvedValue([]),
  reconnecterMicrosoft: vi.fn(),
  reauthorizeEmail: vi.fn(),
  voirStatutMicrosoft: vi.fn(),
}));
vi.mock('@tauri-apps/plugin-shell', () => ({ open: vi.fn().mockResolvedValue(undefined) }));

const professionnel = { id: 'pro', email: 'commercial@entreprise.example', provider: 'microsoft' };
const personnel = { id: 'perso', email: 'perso@outlook.com', provider: 'microsoft' };

function agenda(compte: string): api.Calendar {
  return {
    id: 'agenda-' + compte, account_id: compte, summary: 'Agenda ' + compte,
    description: null, timezone: 'Europe/Paris', primary: true, provider: 'microsoft', synced_at: null,
  };
}

describe('Agenda Microsoft 365 et Outlook.com', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useCalendarStore.setState({
      calendars: [], currentCalendarId: null, currentEventId: null, events: [],
      isEventFormOpen: false, draftEvent: {},
    });
    useEmailStore.setState({
      accounts: [professionnel, personnel] as never, currentAccountId: 'pro', needsReauth: false,
    });
  });

  it('choisit les deux adresses dans Agenda et ignore la réponse tardive de la boîte quittée', async () => {
    let terminerPro!: (valeur: api.Calendar[]) => void;
    vi.mocked(api.listCalendars).mockImplementation((id) => (
      id === 'pro' ? new Promise((resolve) => { terminerPro = resolve; }) : Promise.resolve([agenda('perso')])
    ));
    render(<CalendarPanel standalone />);
    const selecteur = screen.getByRole('combobox', { name: 'Compte de l’agenda' });
    await waitFor(() => expect(api.listCalendars).toHaveBeenCalledWith('pro'));
    fireEvent.change(selecteur, { target: { value: 'perso' } });
    await waitFor(() => expect(api.listEvents).toHaveBeenCalledWith('perso', 'agenda-perso', expect.anything()));
    await act(async () => terminerPro([agenda('pro')]));
    expect(screen.getByRole('combobox', { name: 'Agenda affiché' })).toHaveValue('agenda-perso');
    expect(api.listEvents).not.toHaveBeenCalledWith('pro', expect.anything(), expect.anything());
  });

  it('reconnecte le compte Microsoft et affiche le refus Entra', async () => {
    const message = 'Reconnecte ton compte Microsoft pour autoriser l’accès à l’agenda.';
    vi.mocked(api.listCalendars).mockRejectedValue(new Error(message));
    vi.mocked(api.reconnecterMicrosoft).mockResolvedValue({
      auth_url: 'https://login.microsoftonline.com/exemple', state: 'fictif', redirect_uri: 'http://localhost',
    });
    vi.mocked(api.voirStatutMicrosoft).mockResolvedValue({
      status: 'failed', message: 'Ton administrateur doit autoriser cette connexion Microsoft.',
    });
    render(<CalendarPanel standalone />);
    await screen.findByText(message);
    fireEvent.click(screen.getByRole('button', { name: 'Reconnecter' }));
    await waitFor(() => expect(api.reconnecterMicrosoft).toHaveBeenCalledWith('pro'));
    expect(api.reauthorizeEmail).not.toHaveBeenCalled();
    await screen.findByText('Ton administrateur doit autoriser cette connexion Microsoft.', {}, { timeout: 4500 });
  }, 6000);
});
