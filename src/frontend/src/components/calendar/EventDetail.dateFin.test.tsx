import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { CalendarEvent } from '../../services/api';
import { useCalendarStore } from '../../stores/calendarStore';
import { EventDetail } from './EventDetail';

function afficherFiche(bornes: Partial<CalendarEvent>) {
  const event: CalendarEvent = {
    id: 'e1',
    calendar_id: 'local',
    summary: 'Mission fictive',
    description: null,
    location: null,
    start_date: null,
    end_date: null,
    start_datetime: null,
    end_datetime: null,
    all_day: false,
    attendees: [],
    recurrence: null,
    status: 'confirmed',
    synced_at: '2026-11-29T12:00:00Z',
    ...bornes,
  };
  useCalendarStore.setState({ events: [event], currentEventId: event.id });
  render(<EventDetail />);
}

describe('Lecture de la date de fin dans la fiche Agenda', () => {
  it('affiche le dernier jour inclus d’un rendez-vous sur plusieurs journées entières', () => {
    afficherFiche({ all_day: true, start_date: '2026-11-30', end_date: '2026-12-02' });

    expect(screen.getByText('lundi 30 novembre 2026')).toBeInTheDocument();
    expect(screen.getByText('Toute la journée')).toBeInTheDocument();
    expect(screen.getByText('Fin le mercredi 2 décembre 2026')).toBeInTheDocument();
  });

  it('associe les deux heures à leur jour civil quand le créneau traverse minuit', () => {
    afficherFiche({
      start_datetime: new Date(2026, 10, 30, 23, 45).toISOString(),
      end_datetime: new Date(2026, 11, 1, 0, 15).toISOString(),
    });

    expect(screen.getByText('lundi 30 novembre 2026 à 23:45')).toBeInTheDocument();
    expect(screen.getByText('Fin le mardi 1 décembre 2026 à 00:15')).toBeInTheDocument();
  });

  it('affiche l’horaire sur une seule ligne quand le créneau tient dans la journée', () => {
    afficherFiche({
      start_datetime: new Date(2026, 10, 30, 9, 15).toISOString(),
      end_datetime: new Date(2026, 10, 30, 10, 5).toISOString(),
    });

    expect(screen.getByText('lundi 30 novembre 2026')).toBeInTheDocument();
    expect(screen.getByText('09:15 - 10:05')).toBeInTheDocument();
    expect(screen.queryByText(/^Fin le /)).toBeNull();
  });

  it('affiche une seule date quand le rendez-vous occupe une journée entière', () => {
    afficherFiche({ all_day: true, start_date: '2026-11-30', end_date: '2026-11-30' });

    expect(screen.getByText('lundi 30 novembre 2026')).toBeInTheDocument();
    expect(screen.getByText('Toute la journée')).toBeInTheDocument();
    expect(screen.queryByText(/^Fin le /)).toBeNull();
  });
});
