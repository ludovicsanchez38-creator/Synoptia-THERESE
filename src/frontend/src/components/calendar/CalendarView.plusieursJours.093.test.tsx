/** 0.93 : des congés du 26 décembre au 3 janvier se voient chaque jour, dans la semaine suivante et la liste de janvier. */
import { render, screen } from '@testing-library/react';
import { beforeEach, expect, it } from 'vitest';
import { useCalendarStore } from '../../stores/calendarStore';
import { CalendarView } from './CalendarView';

const conges = { id: 'c', calendar_id: 'cal', summary: 'Congés', all_day: true, start_date: '2026-12-26', end_date: '2027-01-03', status: 'confirmed' };
const salon = { id: 's', calendar_id: 'cal', summary: 'Salon', all_day: false, start_datetime: '2027-01-12T09:00:00', end_datetime: '2027-01-14T18:00:00', status: 'confirmed' };

function montrer(viewMode: 'week' | 'list', selectedDate: Date) {
  useCalendarStore.setState({ events: [conges, salon] as never, currentCalendarId: 'cal', viewMode, selectedDate, showCancelled: false, searchQuery: '' });
  return render(<CalendarView />);
}

beforeEach(() => useCalendarStore.setState({ events: [] }));

it('la semaine du 28 les montre sur ses sept jours', () => {
  montrer('week', new Date(2026, 11, 30));
  expect(screen.getAllByText('Congés')).toHaveLength(7);
});

it('un salon de trois jours occupe trois cases de la semaine', () => {
  montrer('week', new Date(2027, 0, 13));
  expect(screen.getAllByText('Salon')).toHaveLength(3);
});

it('la liste de janvier commence en janvier', () => {
  montrer('list', new Date(2027, 0, 15));
  expect(screen.getByRole('heading', { name: 'vendredi 1 janvier' })).toBeVisible();
  expect(screen.queryByRole('heading', { name: /décembre/ })).toBeNull();
  expect(screen.getAllByText('Salon')).toHaveLength(3);
});
