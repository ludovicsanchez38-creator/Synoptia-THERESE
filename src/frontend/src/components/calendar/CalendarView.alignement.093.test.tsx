/** 0.93 : dans l'agenda ouvert à côté du fil, des congés du samedi s'affichaient sous le vendredi.
 * jsdom ne mesure rien : l'essai tient les trois bandes (jours, journées entières, heures) au même gabarit, sans plancher de largeur. */
import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { useCalendarStore } from '../../stores/calendarStore';
import { CalendarView } from './CalendarView';

it('les trois bandes de la semaine partagent des colonnes qu’un titre long n’élargit pas', () => {
  const conges = { id: 'c', calendar_id: 'cal', summary: 'Congés Hugo', all_day: true, start_date: '2026-12-26', end_date: '2026-12-27', status: 'confirmed' };
  useCalendarStore.setState({ events: [conges] as never, currentCalendarId: 'cal', viewMode: 'week', selectedDate: new Date(2026, 11, 22), showCancelled: false, searchQuery: '' });
  const { container } = render(<CalendarView />);
  const bandes = [...container.querySelectorAll('div')].filter((d) => d.className.includes('grid-cols-[3.5rem_'));
  expect(bandes).toHaveLength(3);
  for (const bande of bandes) expect(bande.className.split(' ')).toContain('*:min-w-0');
  expect(screen.getAllByTitle('Congés Hugo')).toHaveLength(2);
});
