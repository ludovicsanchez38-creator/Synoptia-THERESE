import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import * as api from '../../services/api';
import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';
import { CalendarPanel } from './CalendarPanel';

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof api>()),
  getEmailAuthStatus: vi.fn().mockResolvedValue({ authenticated: false, accounts: [] }),
  listCalendars: vi.fn(),
  listEvents: vi.fn(),
  listContacts: vi.fn().mockResolvedValue([]),
  syncCalendar: vi.fn().mockResolvedValue({ synced_at: '2031-02-14T09:00:00Z' }),
}));

const atelier: api.Calendar = {
  id: 'atelier', summary: 'Atelier', account_id: null, description: null,
  timezone: 'Europe/Paris', primary: true, provider: 'local', synced_at: null,
};
const livraisons: api.Calendar = { ...atelier, id: 'livraisons', summary: 'Livraisons', primary: false };
const cabinet: api.Calendar = { ...atelier, id: 'cabinet', summary: 'Cabinet principal' };
const séance: api.CalendarEvent = {
  id: 'séance', calendar_id: atelier.id, summary: 'Séance de maquette',
  description: null, location: null, attendees: null, recurrence: null,
  start_datetime: '2031-02-14T10:00:00Z', end_datetime: '2031-02-14T11:00:00Z',
  start_date: null, end_date: null, all_day: false, status: 'confirmed', synced_at: '2031-02-14T09:00:00Z',
};
const remise: api.CalendarEvent = {
  ...séance, id: 'remise', calendar_id: livraisons.id, summary: 'Remise du dossier',
};
const suivi: api.CalendarEvent = {
  ...séance, id: 'suivi', calendar_id: cabinet.id, summary: 'Suivi au cabinet',
};

const choixAgenda = () => screen.getByRole('combobox', { name: 'Agenda affiché' });
const ligneSéance = () => screen.queryByRole('button', { name: /Séance de maquette/ });

function rendreAgenda() {
  render(
    <PrototypeExternalActionConfirmationProvider>
      <CalendarPanel standalone />
    </PrototypeExternalActionConfirmationProvider>,
  );
}

async function monterAgenda() {
  rendreAgenda();
  await screen.findByRole('button', { name: /Séance de maquette/ });
}

function choisirLivraisons() {
  fireEvent.change(choixAgenda(), { target: { value: livraisons.id } });
}

describe('Changement de l’agenda affiché', () => {
  beforeEach(() => {
    vi.mocked(api.listCalendars).mockResolvedValue([atelier, livraisons]);
    vi.mocked(api.listEvents).mockReset().mockImplementation(async (_compte, agenda) =>
      [séance, remise, suivi].filter((événement) => événement.calendar_id === agenda));
    useCalendarStore.setState({
      calendars: [], currentCalendarId: null, events: [], currentEventId: null,
      selectedDate: new Date(2031, 1, 14), viewMode: 'list', isEventFormOpen: false,
      draftEvent: {}, showCancelled: false, searchQuery: '', lastSyncAt: null,
    });
    useEmailStore.setState({ accounts: [], currentAccountId: null, needsReauth: false });
  });

  it('écarte les anciens rendez-vous pendant une lecture échouée puis affiche le nouvel agenda à la reprise', async () => {
    await monterAgenda();
    let signalerÉchec!: (raison: Error) => void;
    const lecture = new Promise<api.CalendarEvent[]>((_résoudre, rejeter) => { signalerÉchec = rejeter; });
    vi.mocked(api.listEvents).mockReturnValueOnce(lecture);

    choisirLivraisons();
    expect(choixAgenda()).toHaveValue(livraisons.id);
    expect(ligneSéance()).not.toBeInTheDocument();

    await act(async () => signalerÉchec(new Error('Calendrier indisponible')));
    expect(screen.getByText('Impossible de charger les événements')).toBeInTheDocument();
    expect(screen.queryByTestId('calendar-stale-warning')).not.toBeInTheDocument();
    expect(ligneSéance()).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Réessayer' }));
    expect(await screen.findByRole('button', { name: /Remise du dossier/ })).toBeInTheDocument();
    expect(ligneSéance()).not.toBeInTheDocument();
  });

  it('quitte la fiche ouverte quand une autre destination est choisie', async () => {
    await monterAgenda();
    fireEvent.click(ligneSéance()!);
    expect(screen.getByRole('heading', { name: séance.summary })).toBeInTheDocument();

    choisirLivraisons();
    expect(await screen.findByRole('button', { name: /Remise du dossier/ })).toBeInTheDocument();
    expect(screen.queryByText('Événement introuvable')).not.toBeInTheDocument();
  });

  it('ignore les rendez-vous d’un autre agenda présents dans un cache rechargé', async () => {
    useCalendarStore.setState({
      calendars: [atelier, livraisons], currentCalendarId: livraisons.id, events: [séance],
    });
    vi.mocked(api.listEvents).mockRejectedValueOnce(new Error('Calendrier indisponible'));

    rendreAgenda();
    expect(choixAgenda()).toHaveValue(livraisons.id);
    expect(await screen.findByText('Impossible de charger les événements')).toBeInTheDocument();
    expect(ligneSéance()).not.toBeInTheDocument();
    expect(screen.queryByTestId('calendar-stale-warning')).not.toBeInTheDocument();
  });

  it('retient le changement si la modification présente une saisie non enregistrée', async () => {
    await monterAgenda();
    fireEvent.click(ligneSéance()!);
    fireEvent.click(screen.getByRole('button', { name: 'Modifier l’événement' }));
    const titre = screen.getByRole('textbox', { name: /Titre/ });
    fireEvent.change(titre, { target: { value: 'Maquette reportée' } });

    choisirLivraisons();
    expect(screen.getByText(/Abandonner les modifications/)).toBeInTheDocument();
    expect(choixAgenda()).toHaveValue(atelier.id);
    expect(titre).toHaveValue('Maquette reportée');
  });

  it.each([
    { cas: 'conserve le dernier agenda choisi s’il figure dans la liste', liste: [livraisons, cabinet], attendu: remise },
    { cas: 'revient à l’agenda principal si le dernier choix a disparu', liste: [{ ...atelier, primary: false }, cabinet], attendu: suivi },
  ])('$cas après une synchronisation', async ({ liste, attendu }) => {
    vi.mocked(api.listCalendars).mockResolvedValueOnce([atelier, livraisons, { ...cabinet, primary: false }]);
    await monterAgenda();
    let répondre!: (agendas: api.Calendar[]) => void;
    const lecture = new Promise<api.Calendar[]>((résoudre) => { répondre = résoudre; });
    const listeRetardée = vi.fn(() => lecture);
    vi.mocked(api.listCalendars).mockImplementationOnce(listeRetardée);
    const synchroniser = screen.getByRole('button', { name: "Synchroniser l'agenda" });

    fireEvent.click(synchroniser);
    await waitFor(() => expect(listeRetardée).toHaveBeenCalledOnce());
    choisirLivraisons();
    await screen.findByRole('button', { name: /Remise du dossier/ });

    await act(async () => répondre(liste));
    expect(synchroniser).toBeEnabled();
    expect(useCalendarStore.getState().currentCalendarId).toBe(attendu.calendar_id);
    expect(choixAgenda()).toHaveValue(attendu.calendar_id);
    expect(api.listEvents).toHaveBeenLastCalledWith(undefined, attendu.calendar_id, expect.anything());
    expect(await screen.findByRole('button', { name: new RegExp(attendu.summary) })).toBeInTheDocument();
  });
});
