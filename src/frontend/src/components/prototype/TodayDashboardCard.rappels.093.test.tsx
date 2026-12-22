/** 0.93 : un rappel à 11 h et une boîte pleine s'affichaient sous « Rien ne presse aujourd'hui », « Ta journée est dégagée ». */
import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { SetupStatus, TodayDashboard } from '../../services/api/dashboard';
import { TodayDashboardCard } from './TodayDashboardCard';

const journee = (rappels?: number): TodayDashboard => ({
  date: '2026-12-22', events: [], urgent_tasks: [], due_follow_ups: [], overdue_invoices: [], stale_prospects: [], indisponibles: [],
  summary: { events_count: 0, tasks_count: 0, follow_ups_count: 0, invoices_count: 0, prospects_count: 0, reminders_count: rappels },
});
const montrer = (rappels?: number, has_email = true, plus: Partial<TodayDashboard> = {}) => render(
  <TodayDashboardCard resource={{ status: 'ready', data: { ...journee(rappels), ...plus }, error: null }} onRetry={vi.fn()} onOpenView={vi.fn()}
    setup={{ has_email, has_calendar: true, has_billing_profile: true, indisponibles: [] } as unknown as SetupStatus} />);

it('le rappel du jour prend le titre', () => {
  montrer(1);
  expect(screen.getByRole('heading', { name: 'Un rappel aujourd’hui' })).toBeVisible();
  expect(screen.getByTestId('today-dashboard-empty')).toHaveTextContent('Rien d’autre aujourd’hui.');
});

it('sans rappel, la journée est dégagée, et la carte dit que les mails n’y sont pas triés', () => {
  montrer(0);
  expect(screen.getByRole('heading', { name: 'Rien ne presse aujourd’hui' })).toBeVisible();
  expect(screen.getByTestId('today-dashboard-empty')).toHaveTextContent('Ta journée est dégagée.');
  expect(screen.getByTestId('today-dashboard-empty')).toHaveTextContent('Tes mails n’y sont pas triés');
});

const rendezVous = (id: string, summary: string, heure: string | null) => ({
  id, summary, start_datetime: heure && `2026-12-22T${heure}:00`, start_date: heure ? null : '2026-12-22', end_datetime: null, location: null,
  all_day: !heure, attendees_count: 0, crm_contact_ids: [],
}) as unknown as TodayDashboard['events'][number];

it('un rendez-vous sans participant se lit au lieu d’une journée dégagée', () => {
  montrer(0, true, { events: [rendezVous('b', 'Fuite chez une cliente', '15:00'), rendezVous('a', 'Visite', '09:30')] });
  expect(screen.getByRole('heading', { name: '2 rendez-vous aujourd’hui' })).toBeVisible();
  const vide = screen.getByTestId('today-dashboard-empty');
  expect(vide).toHaveTextContent('Dans ton agenda aujourd’hui');
  expect(vide.textContent).toMatch(/09:30 : Visite.*15:00 : Fuite chez une cliente/);
  expect(vide).not.toHaveTextContent('dégagée');
});
