import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi, afterEach } from 'vitest';
import type { CalendarEvent } from '../../services/api';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';
import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import { EventForm } from './EventForm';

const { createEventMock, updateEventMock } = vi.hoisted(() => ({
  createEventMock: vi.fn(),
  updateEventMock: vi.fn(),
}));

vi.mock('../../services/api', async () => {
  const actual = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return {
    ...actual,
    createEvent: createEventMock,
    updateEvent: updateEventMock,
  };
});

const existingEvent: CalendarEvent = {
  id: 'event-1',
  calendar_id: 'calendar-1',
  summary: 'Rendez-vous existant',
  description: 'Contexte initial',
  location: 'Manosque',
  start_datetime: '2026-07-16T10:00:00',
  end_datetime: '2026-07-16T11:00:00',
  start_date: null,
  end_date: null,
  all_day: false,
  attendees: ['invite@example.fr'],
  recurrence: null,
  status: 'confirmed',
  synced_at: '2026-07-15T08:00:00Z',
};

function seedCalendar(event: CalendarEvent | null = null, provider = 'google') {
  useCalendarStore.setState({
    calendars: [{
      id: 'calendar-1', account_id: 'account-1', summary: 'Agenda principal',
      description: null, timezone: 'Europe/Paris', primary: true,
      provider, synced_at: '2026-07-15T08:00:00Z',
    }],
    currentCalendarId: 'calendar-1',
    currentEventId: event?.id ?? null,
    events: event ? [event] : [],
    isEventFormOpen: true,
    draftEvent: {},
  });
  useEmailStore.setState({ currentAccountId: 'account-1' });
}

describe('EventForm - confirmation 0.40', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    createEventMock.mockResolvedValue({ ...existingEvent, id: 'event-created', summary: 'Point projet' });
    updateEventMock.mockResolvedValue(existingEvent);
  });

  it.each(['google', 'caldav'])('bloque la création %s avant confirmation et affiche les horaires', async (provider) => {
    seedCalendar(null, provider);
    render(
      <PrototypeExternalActionConfirmationProvider>
        <EventForm />
      </PrototypeExternalActionConfirmationProvider>,
    );

    fireEvent.change(screen.getByPlaceholderText("Titre de l'événement"), {
      target: { value: 'Point projet' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));

    const preview = await screen.findByTestId('external-action-confirmation');
    expect(preview).toHaveTextContent('Confirmer la création de l’événement');
    expect(preview).toHaveTextContent('Point projet');
    expect(preview).toHaveTextContent('Agenda principal');
    expect(preview).toHaveTextContent(provider);
    expect(createEventMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Confirmer la création' }));

    await waitFor(() => {
      expect(createEventMock).toHaveBeenCalledWith(
        expect.objectContaining({ calendar_id: 'calendar-1', summary: 'Point projet' }),
        'account-1',
      );
    });
  });

  it.each(['google', 'caldav'])('bloque aussi la modification %s avant confirmation', async (provider) => {
    seedCalendar(existingEvent, provider);
    render(
      <PrototypeExternalActionConfirmationProvider>
        <EventForm />
      </PrototypeExternalActionConfirmationProvider>,
    );

    expect(await screen.findByDisplayValue('Rendez-vous existant')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));

    expect(screen.getByTestId('external-action-confirmation')).toHaveTextContent('Confirmer la modification de l’événement');
    expect(updateEventMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Confirmer la modification' }));

    await waitFor(() => {
      expect(updateEventMock).toHaveBeenCalledWith(
        'event-1',
        expect.objectContaining({ summary: 'Rendez-vous existant' }),
        'calendar-1',
        'account-1',
      );
    });
  });

  it.each(['local', 'caldav'])('utilise le compte de l’agenda %s même si un autre compte mail est sélectionné', async (provider) => {
    seedCalendar(existingEvent, provider);
    useCalendarStore.setState((state) => ({
      calendars: state.calendars.map((cal) => ({ ...cal, account_id: null })),
    }));
    useEmailStore.setState({ currentAccountId: 'autre-compte' });
    render(<PrototypeExternalActionConfirmationProvider><EventForm /></PrototypeExternalActionConfirmationProvider>);
    fireEvent.click(await screen.findByRole('button', { name: 'Enregistrer' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer la modification' }));
    await waitFor(() => expect(updateEventMock).toHaveBeenCalledWith(
      'event-1', expect.anything(), 'calendar-1', undefined,
    ));
  });

  it.each(['local', 'google', 'caldav'])('transmet les champs effacés en modifiant un rendez-vous %s', async (provider) => {
    seedCalendar(existingEvent, provider);
    render(<PrototypeExternalActionConfirmationProvider><EventForm /></PrototypeExternalActionConfirmationProvider>);
    fireEvent.change(await screen.findByDisplayValue('Manosque'), { target: { value: '' } });
    fireEvent.change(screen.getByDisplayValue('Contexte initial'), { target: { value: '' } });
    fireEvent.change(screen.getByDisplayValue('invite@example.fr'), { target: { value: ' , , ' } });

    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer la modification' }));

    await waitFor(() => expect(updateEventMock).toHaveBeenCalledWith(
      'event-1',
      expect.objectContaining({ summary: 'Rendez-vous existant', location: '', description: '', attendees: [] }),
      'calendar-1',
      'account-1',
    ));
  });

  it('omet les champs déjà absents quand seul le titre change', async () => {
    seedCalendar({ ...existingEvent, location: null, description: null, attendees: null });
    render(<PrototypeExternalActionConfirmationProvider><EventForm /></PrototypeExternalActionConfirmationProvider>);
    fireEvent.change(await screen.findByDisplayValue('Rendez-vous existant'), { target: { value: 'Nouveau titre' } });

    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer la modification' }));

    await waitFor(() => expect(updateEventMock).toHaveBeenCalledOnce());
    const données = JSON.parse(JSON.stringify(updateEventMock.mock.calls[0][1]));
    expect(données.summary).toBe('Nouveau titre');
    expect(données).not.toHaveProperty('location');
    expect(données).not.toHaveProperty('description');
    expect(données).not.toHaveProperty('attendees');
  });

  it('renomme un rendez-vous local importé sans lui imposer une durée', async () => {
    seedCalendar({
      ...existingEvent,
      end_datetime: existingEvent.start_datetime,
      description: null,
      location: null,
      attendees: null,
    }, 'local');
    render(<PrototypeExternalActionConfirmationProvider><EventForm /></PrototypeExternalActionConfirmationProvider>);
    fireEvent.change(await screen.findByDisplayValue('Rendez-vous existant'), { target: { value: 'Nouveau titre' } });
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));

    expect(screen.getByTestId('external-action-confirmation')).toHaveTextContent('Nouveau titre');
    expect(updateEventMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer la modification' }));

    await waitFor(() => expect(updateEventMock).toHaveBeenCalledOnce());
    expect(JSON.parse(JSON.stringify(updateEventMock.mock.calls[0][1]))).toEqual({ summary: 'Nouveau titre' });
  });

  it('refuse de rendre identiques les horaires d’un rendez-vous local existant', () => {
    seedCalendar(existingEvent, 'local');
    const { container } = render(
      <PrototypeExternalActionConfirmationProvider><EventForm /></PrototypeExternalActionConfirmationProvider>,
    );
    const [début, fin] = container.querySelectorAll<HTMLInputElement>('input[type="time"]');
    fireEvent.change(fin, { target: { value: début.value } });
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));

    expect(screen.getByText(/doivent être postérieures au début/)).toBeInTheDocument();
    expect(updateEventMock).not.toHaveBeenCalled();
  });
});

// BUG-144 : un événement « toute la journée » limité à une seule date doit être
// accepté (début = fin). La règle reste stricte pour les événements horaires.
describe('EventForm - toute la journée (BUG-144)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    createEventMock.mockResolvedValue({ ...existingEvent, id: 'event-created' });
  });

  function renderAllDayForm(endValue: string) {
    seedCalendar();
    const { container } = render(
      <PrototypeExternalActionConfirmationProvider>
        <EventForm />
      </PrototypeExternalActionConfirmationProvider>,
    );
    fireEvent.change(screen.getByPlaceholderText("Titre de l'événement"), {
      target: { value: 'Salon pro' },
    });
    fireEvent.click(screen.getByLabelText('Événement sur toute la journée'));
    const dates = container.querySelectorAll('input[type="date"]');
    expect(dates).toHaveLength(2);
    fireEvent.change(dates[0], { target: { value: '2026-07-19' } });
    fireEvent.change(dates[1], { target: { value: endValue } });
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));
  }

  it('accepte une même date de début et de fin', async () => {
    renderAllDayForm('2026-07-19');

    const preview = await screen.findByTestId('external-action-confirmation');
    expect(preview).toHaveTextContent('2026-07-19');
    expect(screen.queryByText('La date de fin doit être postérieure à la date de début.')).not.toBeInTheDocument();
  });

  it('refuse toujours une fin antérieure au début', async () => {
    renderAllDayForm('2026-07-18');

    expect(await screen.findByText(/date de fin/)).toBeInTheDocument();
    expect(screen.queryByTestId('external-action-confirmation')).not.toBeInTheDocument();
  });
});

describe('EventForm - horaires par défaut à cheval sur minuit', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    createEventMock.mockResolvedValue({ ...existingEvent, id: 'event-created' });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('propose une fin au lendemain quand on crée un événement à 23 h', async () => {
    // Bug révélé au passage de minuit : la date de fin était figée sur
    // AUJOURD'HUI alors que l'heure de fin (début + 1 h) basculait au
    // lendemain. Entre 23 h et minuit, le formulaire refusait donc toute
    // création avec « la fin doit être après le début » — un utilisateur du
    // soir ne pouvait plus créer de rendez-vous.
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 6, 15, 23, 30, 0));

    seedCalendar();
    render(
      <PrototypeExternalActionConfirmationProvider>
        <EventForm />
      </PrototypeExternalActionConfirmationProvider>,
    );

    const dates = screen.getAllByDisplayValue(/^\d{4}-\d{2}-\d{2}$/);
    const debut = (dates[0] as HTMLInputElement).value;
    const fin = (dates[dates.length - 1] as HTMLInputElement).value;

    expect(debut).toBe('2026-07-15');
    expect(fin).toBe('2026-07-16');
  });
});
