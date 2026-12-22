/** 0.93 : un rappel à 11 h et une boîte pleine s'affichaient sous « Rien ne presse aujourd'hui », « Ta journée est dégagée ». */
import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { SetupStatus, TodayDashboard } from '../../services/api/dashboard';
import { TodayDashboardCard } from './TodayDashboardCard';

const journee = (rappels?: number): TodayDashboard => ({
  date: '2026-12-22', events: [], urgent_tasks: [], due_follow_ups: [], overdue_invoices: [], stale_prospects: [], indisponibles: [],
  summary: { events_count: 0, tasks_count: 0, follow_ups_count: 0, invoices_count: 0, prospects_count: 0, reminders_count: rappels },
});
const montrer = (rappels?: number, has_email = true) => render(
  <TodayDashboardCard resource={{ status: 'ready', data: journee(rappels), error: null }} onRetry={vi.fn()} onOpenView={vi.fn()}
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
