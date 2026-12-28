import { describe, expect, it } from 'vitest';
import type { DashboardEvent, TodayDashboard } from '../../services/api/dashboard';
import { buildTodayAttentionItems, rendezVousHorsLignes } from './prototypeReadModels';

const evenement = (summary: string, debut: string, fin: string, participants = 0): DashboardEvent => ({
  id: summary, summary, start_datetime: debut, start_date: null, end_datetime: fin, location: null, all_day: false,
  attendees_count: participants, crm_contact_ids: [],
});
const journee = (...events: DashboardEvent[]): TodayDashboard => ({
  date: '2026-12-28', events, urgent_tasks: [], due_follow_ups: [], overdue_invoices: [], stale_prospects: [], indisponibles: [],
  summary: { events_count: events.length, tasks_count: 0, follow_ups_count: 0, invoices_count: 0, prospects_count: 0 },
});

describe('Rendez-vous commencés un autre jour (relecture du 28/12/2026)', () => {
  const data = journee(
    evenement('Astreinte', '2026-12-27T20:00:00+01:00', '2026-12-28T08:00:00+01:00'),
    evenement('Salon', '2026-12-27T09:00:00+01:00', '2026-12-29T18:00:00+01:00'),
    evenement('Zoé Vidal', '2026-12-28T14:00:00+01:00', '2026-12-28T15:00:00+01:00'),
  );

  it('dit jusqu’à quand, jamais l’heure de la veille', () => {
    expect(Object.fromEntries(rendezVousHorsLignes(data).map(({ titre, quand }) => [titre, quand]))).toEqual({
      Astreinte: expect.stringMatching(/^Jusqu’à \d\d:00$/), Salon: 'Toute la journée', 'Zoé Vidal': expect.stringMatching(/^\d\d:00$/),
    });
  });

  it('pareil pour une ligne avec participants', () => {
    const [ligne] = buildTodayAttentionItems(journee(evenement('Salon', '2026-12-27T09:00:00+01:00', '2026-12-29T18:00:00+01:00', 3)));
    expect(ligne.detail).toBe('Toute la journée · 3 participants');
  });
});
