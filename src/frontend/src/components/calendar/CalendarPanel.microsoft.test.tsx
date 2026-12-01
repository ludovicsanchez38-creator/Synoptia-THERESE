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
const consentement = 'Reconnecte ton compte Microsoft pour autoriser l’accès à l’agenda.';

function agenda(compte: string): api.Calendar {
  return {
    id: 'agenda-' + compte, account_id: compte, summary: 'Agenda ' + compte,
    description: null, timezone: 'Europe/Paris', primary: true, provider: 'microsoft', synced_at: null,
  };
}

const local: api.Calendar = {
  ...agenda('local'), id: 'local', summary: 'Rendez-vous locaux', account_id: null, provider: 'local',
};
const caldav: api.Calendar = {
  ...local, id: 'caldav', summary: 'Agenda partagé', provider: 'caldav', primary: false,
};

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

  it('ouvre les agendas local et CalDAV malgré le consentement refusé par Outlook', async () => {
    useEmailStore.setState({ accounts: [professionnel] as never, currentAccountId: 'pro' });
    vi.mocked(api.listCalendars).mockImplementation(async (id, options) => {
      if (id === 'pro') throw new Error(consentement);
      if (options?.provider === 'local') return [local];
      if (options?.provider === 'caldav') return [caldav];
      return [local, caldav, agenda('perso')];
    });
    render(<CalendarPanel standalone />);

    await screen.findByText(consentement);
    await screen.findByRole('option', { name: 'Rendez-vous locaux' });
    expect(api.listCalendars).toHaveBeenCalledWith(undefined, { provider: 'local' });
    expect(api.listCalendars).toHaveBeenCalledWith(undefined, { provider: 'caldav' });
    expect(screen.queryByRole('option', { name: 'Agenda perso' })).not.toBeInTheDocument();
    await waitFor(() => expect(api.listEvents).toHaveBeenCalledWith(undefined, 'local', expect.anything()));

    fireEvent.change(screen.getByRole('combobox', { name: 'Agenda affiché' }), { target: { value: caldav.id } });
    await waitFor(() => expect(api.listEvents).toHaveBeenCalledWith(undefined, 'caldav', expect.anything()));
    expect(screen.getByRole('button', { name: 'Reconnecter' })).toBeVisible();
    expect(screen.getByText(consentement)).toBeVisible();
  });

  it('ouvre le calendrier local même quand la liste CalDAV échoue et que le cache Outlook était sélectionné', async () => {
    useCalendarStore.setState({ calendars: [agenda('pro')], currentCalendarId: 'agenda-pro' });
    vi.mocked(api.listCalendars).mockImplementation(async (id, options) => {
      if (id === 'pro') throw new Error(consentement);
      if (options?.provider === 'local') return [local];
      throw new Error('Liste CalDAV indisponible');
    });
    render(<CalendarPanel standalone />);

    await waitFor(() => expect(api.listEvents).toHaveBeenCalledWith(undefined, 'local', expect.anything()));
    expect(screen.getByRole('combobox', { name: 'Agenda affiché' })).toHaveValue('local');
    expect(api.listEvents).not.toHaveBeenCalledWith('pro', 'agenda-pro', expect.anything());
    expect(screen.getByText(consentement)).toBeVisible();
  });

  it('affiche l’échec de lecture CalDAV sans effacer la demande de consentement Outlook', async () => {
    const erreurCaldav = 'Synchronisation CalDAV impossible. Vérifie le serveur.';
    vi.mocked(api.listCalendars).mockImplementation(async (id, options) => {
      if (id === 'pro') throw new Error(consentement);
      return options?.provider === 'caldav' ? [caldav] : [local];
    });
    vi.mocked(api.listEvents).mockImplementationOnce(async () => []).mockRejectedValueOnce(new Error(erreurCaldav));
    render(<CalendarPanel standalone />);

    await screen.findByRole('option', { name: 'Agenda partagé' });
    fireEvent.change(screen.getByRole('combobox', { name: 'Agenda affiché' }), { target: { value: caldav.id } });
    expect(await screen.findByText(erreurCaldav)).toBeVisible();
    expect(screen.getByText(consentement)).toBeVisible();
    expect(screen.getByRole('button', { name: 'Reconnecter' })).toBeVisible();
  });

  it('ignore le repli tardif après un passage du compte professionnel au compte personnel', async () => {
    let terminerLocal!: (valeur: api.Calendar[]) => void;
    vi.mocked(api.listCalendars).mockImplementation(async (id, options) => {
      if (id === 'pro') throw new Error(consentement);
      if (id === 'perso') return [agenda('perso')];
      if (options?.provider === 'local') return new Promise((resolve) => { terminerLocal = resolve; });
      return [caldav];
    });
    render(<CalendarPanel standalone />);

    await waitFor(() => expect(api.listCalendars).toHaveBeenCalledWith(undefined, { provider: 'local' }));
    fireEvent.change(screen.getByRole('combobox', { name: 'Compte de l’agenda' }), { target: { value: 'perso' } });
    await screen.findByRole('option', { name: 'Agenda perso' });
    await act(async () => terminerLocal([local]));
    expect(screen.getByRole('combobox', { name: 'Agenda affiché' })).toHaveValue('agenda-perso');
    expect(screen.queryByText(consentement)).not.toBeInTheDocument();
    expect(api.listEvents).not.toHaveBeenCalledWith(undefined, 'local', expect.anything());
  });

  it('reconnecte le compte Microsoft et affiche le refus Entra', async () => {
    vi.mocked(api.listCalendars).mockRejectedValue(new Error(consentement));
    vi.mocked(api.reconnecterMicrosoft).mockResolvedValue({
      auth_url: 'https://login.microsoftonline.com/exemple', state: 'fictif', redirect_uri: 'http://localhost',
    });
    vi.mocked(api.voirStatutMicrosoft).mockResolvedValue({
      status: 'failed', message: 'Ton administrateur doit autoriser cette connexion Microsoft.',
    });
    render(<CalendarPanel standalone />);
    await screen.findByText(consentement);
    fireEvent.click(screen.getByRole('button', { name: 'Reconnecter' }));
    await waitFor(() => expect(api.reconnecterMicrosoft).toHaveBeenCalledWith('pro'));
    expect(api.reauthorizeEmail).not.toHaveBeenCalled();
    await screen.findByText('Ton administrateur doit autoriser cette connexion Microsoft.', {}, { timeout: 4500 });
  }, 6000);
});
