import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { listActivities, type ActivityResponse } from '../../services/api/crm-extended';
import { ActivityMemoryBranch } from './ActivityMemoryBranch';

vi.mock('../../services/api/crm-extended', () => ({
  listActivities: vi.fn(),
  correctActivity: vi.fn(),
  deleteActivity: vi.fn(),
}));

it.each([50, 51, 100])('permet de relire les %i notes sans proposer une page vide', async total => {
  const notes: ActivityResponse[] = Array.from({ length: total }, (_, i) => ({
    id: `note-${i + 1}`,
    type: 'note',
    title: `Note ${i + 1}`,
    description: null,
    contact_id: null,
    extra_data: '{}',
    created_at: '2026-12-01T10:00:00Z',
  }));
  vi.mocked(listActivities).mockImplementation(async ({ skip = 0, limit = 50 } = {}) =>
    notes.slice(skip, skip + limit),
  );
  render(<ActivityMemoryBranch notes />);

  const liste = within(screen.getByRole('region', { name: 'Tes notes de rendez-vous' }));
  const suivantes = liste.getByRole('button', { name: 'Suivantes' });
  const precedentes = liste.getByRole('button', { name: 'Précédentes' });
  await liste.findByRole('heading', { name: 'Note 50' });
  expect(liste.getAllByRole('heading')).toHaveLength(50);
  expect(liste.queryByRole('heading', { name: 'Note 51' })).not.toBeInTheDocument();
  expect(precedentes).toBeDisabled();

  if (total > 50) {
    expect(suivantes).toBeEnabled();
    fireEvent.click(suivantes);
    await liste.findByRole('heading', { name: `Note ${total}` });
    expect(liste.getAllByRole('heading')).toHaveLength(total - 50);
    expect(precedentes).toBeEnabled();
  }
  expect(suivantes).toBeDisabled();

  if (total > 50) {
    fireEvent.click(precedentes);
    await liste.findByRole('heading', { name: 'Note 1' });
    expect(liste.getAllByRole('heading')).toHaveLength(50);
    expect(suivantes).toBeEnabled();
  }
});
