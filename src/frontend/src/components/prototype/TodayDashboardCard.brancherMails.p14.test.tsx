import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { SetupStatus, TodayDashboard } from '../../services/api/dashboard';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { TodayDashboardCard } from './TodayDashboardCard';

/*
 * Point 14 du plan 0.91 : « Brancher mes mails » disparaissait de l'accueil
 * dès qu'une tâche tombait le jour même. Le bouton ne vivait que dans l'état
 * vide (`items.length === 0`) : la liste gagnait, l'invitation sautait, et
 * l'utilisateur sans messagerie n'avait plus de chemin depuis l'accueil.
 */

const JOUR = '2026-12-07';

function journeeAvecUneTache(): TodayDashboard {
  return {
    date: JOUR,
    events: [],
    urgent_tasks: [{
      id: 't1', title: 'Appeler le comptable', status: 'todo', priority: 'high',
      due_date: JOUR, project_id: null,
    }],
    due_follow_ups: [],
    overdue_invoices: [],
    stale_prospects: [],
    indisponibles: [],
    summary: { events_count: 0, tasks_count: 1, follow_ups_count: 0, invoices_count: 0, prospects_count: 0 },
  };
}

const setup = (has_email: boolean): SetupStatus => ({
  has_calendar: true, has_email, billing_complete: true, has_invoices: false,
  has_llm_key: true, indisponibles: [],
});

function rendre(has_email: boolean, onSetupEmail = vi.fn()) {
  render(
    <TodayDashboardCard
      resource={{ status: 'ready', error: null, data: journeeAvecUneTache() }}
      onRetry={vi.fn()}
      onOpenView={vi.fn()}
      setup={setup(has_email)}
      onSetupEmail={onSetupEmail}
    />,
  );
  return onSetupEmail;
}

describe('Point 14 (0.91) : « Brancher mes mails » reste sur l’accueil quand la journée a des éléments', () => {
  beforeEach(() => {
    usePersonalisationStore.setState({ modulesMasques: [] });
  });

  it('une tâche du jour et pas de messagerie : la tâche ET le bouton sont là', () => {
    const onSetupEmail = rendre(false);

    expect(screen.getByText('Appeler le comptable')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Brancher mes mails' }));
    expect(onSetupEmail).toHaveBeenCalledTimes(1);
  });

  it('le geste principal reste « Commencer » : l’invitation ne lui vole pas la place', () => {
    rendre(false);

    expect(screen.getByRole('button', { name: /^Commencer : / })).toBeInTheDocument();
    // Un seul bouton pour ce geste dans la carte.
    expect(screen.getAllByRole('button', { name: 'Brancher mes mails' })).toHaveLength(1);
  });

  it('messagerie branchée : aucune invitation', () => {
    rendre(true);

    expect(screen.getByText('Appeler le comptable')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Brancher mes mails' })).toBeNull();
  });

  it('module mail masqué par l’utilisateur : aucune invitation', () => {
    usePersonalisationStore.setState({ modulesMasques: ['email'] });
    rendre(false);

    expect(screen.queryByRole('button', { name: 'Brancher mes mails' })).toBeNull();
  });

  it('état de mise en route inconnu (setup absent) : aucune invitation', () => {
    render(
      <TodayDashboardCard
        resource={{ status: 'ready', error: null, data: journeeAvecUneTache() }}
        onRetry={vi.fn()}
        onOpenView={vi.fn()}
        onSetupEmail={vi.fn()}
      />,
    );

    expect(screen.queryByRole('button', { name: 'Brancher mes mails' })).toBeNull();
  });
});
