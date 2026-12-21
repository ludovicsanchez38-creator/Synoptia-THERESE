import { expect, it } from 'vitest';
import type { TodayDashboard } from '../../services/api/dashboard';
import { buildTodayAttentionItems } from './prototypeReadModels';

const relance = {
  id: 's1', due_date: '2026-12-21T09:00:00', note: null, email_message_id: 'Sent::1', email_subject: 'Devis buffet',
  email_from: 'atelier@example.test', contact_id: null, contact_name: null,
};
const jour = (champs: object) => buildTodayAttentionItems({
  date: '2026-12-21', events: [], urgent_tasks: [], due_follow_ups: [{ ...relance, ...champs }], overdue_invoices: [],
  stale_prospects: [], indisponibles: [], summary: {},
} as unknown as TodayDashboard);

it('un mail sans réponse se nomme et mène à son suivi', () => {
  expect(jour({ issue: 'sans_reponse', destinataires: ['client@example.test'] })).toMatchObject([{
    title: 'Pas de réponse : Devis buffet', detail: 'Envoyé à client@example.test', suiviId: 's1', badge: 'À relancer', urgent: true,
  }]);
  expect(jour({ issue: 'non_remis', destinataires: ['x@example.test'] })[0].title).toBe('Mail non remis : Devis buffet');
});

it('une relance ordinaire garde sa ligne d’avant', () => {
  const [ligne] = jour({});
  expect(ligne.title).toBe('Devis buffet');
  expect(ligne.suiviId).toBeUndefined();
});
