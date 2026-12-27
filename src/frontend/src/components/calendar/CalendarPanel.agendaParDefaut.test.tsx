/** j-courrier-010. Consulter un agenda ne déplace pas les prochains rendez-vous du fil. */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import * as api from '../../services/api';
import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import { CalendarPanel } from './CalendarPanel';

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof api>()),
  getEmailAuthStatus: vi.fn().mockResolvedValue({ authenticated: false, accounts: [] }),
  listCalendars: vi.fn(),
  listEvents: vi.fn().mockResolvedValue([]),
  choisirAgendaParDefaut: vi.fn(),
}));

const perso = {
  id: 'perso', summary: 'Perso', account_id: null, description: null, timezone: 'Europe/Paris',
  primary: true, provider: 'local', synced_at: null, par_defaut: false,
};
const pro = { ...perso, id: 'pro', summary: 'Équipe', primary: false };
const afficher = (id: string) => fireEvent.change(screen.getByLabelText('Agenda affiché'), { target: { value: id } });
const defaut = () => screen.getByRole('checkbox', { name: /par défaut pour les rendez-vous du fil/i });

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.listCalendars).mockResolvedValue([perso, pro]);
  vi.mocked(api.choisirAgendaParDefaut).mockResolvedValue(undefined);
  useEmailStore.setState({ accounts: [], currentAccountId: null, needsReauth: false });
  useCalendarStore.setState({
    calendars: [], currentCalendarId: null, events: [], currentEventId: null,
    isEventFormOpen: false, draftEvent: {}, viewMode: 'list',
  });
});

it('mémorise le choix explicite, le retrouve après réouverture et permet de le retirer', async () => {
  const vue = render(<CalendarPanel standalone />);
  await screen.findByRole('option', { name: 'Équipe' });
  afficher('pro');
  expect(defaut()).not.toBeChecked();
  expect(api.choisirAgendaParDefaut).not.toHaveBeenCalled();
  fireEvent.click(defaut());
  await waitFor(() => expect(defaut()).toBeChecked());
  expect(api.choisirAgendaParDefaut).toHaveBeenCalledWith('pro');
  afficher('perso');
  expect(defaut()).not.toBeChecked();
  expect(screen.getByRole('option', { name: /Équipe.*par défaut/i })).toBeInTheDocument();
  expect(api.choisirAgendaParDefaut).toHaveBeenCalledTimes(1);
  vue.unmount();
  vi.mocked(api.listCalendars).mockResolvedValue([perso, { ...pro, par_defaut: true }]);
  useCalendarStore.setState({ calendars: [], currentCalendarId: null });
  render(<CalendarPanel standalone />);
  await screen.findByRole('option', { name: /Équipe.*par défaut/i });
  expect(screen.getByLabelText('Agenda affiché')).toHaveValue('pro');
  expect(defaut()).toBeChecked();
  fireEvent.click(defaut());
  await waitFor(() => expect(defaut()).not.toBeChecked());
  expect(api.choisirAgendaParDefaut).toHaveBeenLastCalledWith(null);
});

it('ne coche rien si le moteur ne confirme pas le choix', async () => {
  vi.mocked(api.choisirAgendaParDefaut).mockRejectedValueOnce(new Error('Indisponible'));
  render(<CalendarPanel standalone />);
  await screen.findByRole('option', { name: 'Équipe' });
  fireEvent.click(defaut());
  expect(await screen.findByRole('alert')).toHaveTextContent(/Impossible.*agenda par défaut/);
  expect(defaut()).not.toBeChecked();
  expect(defaut()).toBeEnabled();
});

it('une réponse tardive concerne toujours l’agenda choisi au clic', async () => {
  let terminer!: () => void;
  vi.mocked(api.choisirAgendaParDefaut).mockReturnValueOnce(new Promise<void>((fin) => { terminer = fin; }));
  render(<CalendarPanel standalone />);
  await screen.findByRole('option', { name: 'Équipe' });
  fireEvent.click(defaut());
  afficher('pro');
  expect(defaut()).toBeDisabled();
  await act(async () => terminer());
  expect(defaut()).not.toBeChecked();
  expect(screen.getByRole('option', { name: /Perso.*par défaut/i })).toBeInTheDocument();
  expect(screen.getByLabelText('Agenda affiché')).toHaveValue('pro');
});

it('ne demande rien quand le profil ne contient qu’un agenda', async () => {
  vi.mocked(api.listCalendars).mockResolvedValue([{ ...perso, par_defaut: null }]);
  render(<CalendarPanel standalone />);
  await screen.findByRole('option', { name: 'Perso' });
  expect(screen.queryByRole('checkbox', { name: /par défaut/i })).not.toBeInTheDocument();
});
