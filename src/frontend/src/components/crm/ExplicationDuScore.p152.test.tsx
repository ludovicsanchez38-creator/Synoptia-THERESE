/**
 * P-152 (recette P-146, lot 2, O5 ; acceptée le 25/09) : l'explication du
 * score était une infobulle d'icône SVG, ni focalisable ni lisible au
 * clavier, et générale : rien ne disait pourquoi CE score avait changé.
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({ listActivities: vi.fn() }));
vi.mock('../../services/api/crm-extended', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ...api,
}));

import type { ActivityResponse } from '../../services/api/crm-extended';
import { SCORE_AIDE } from './pipelineEtapes';
import { ExplicationDuScore } from './ExplicationDuScore';

describe('P-152 : l’explication du score', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listActivities.mockResolvedValue([{
      id: 'a1', contact_id: 'c1', type: 'score_change', title: 'Score: 50 → 80', description: 'Raison: initial_creation',
      extra_data: JSON.stringify({ old_score: 50, new_score: 80, reason: 'initial_creation' }), created_at: '2026-09-25T10:00:00',
    }]);
  });

  it('s’ouvre au clavier, depuis un vrai bouton', () => {
    render(<ExplicationDuScore />);
    const bouton = screen.getByRole('button', { name: 'Expliquer le score' });
    expect(bouton).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(bouton);
    expect(bouton).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText(SCORE_AIDE)).toBeInTheDocument();
  });

  it('dit le motif du dernier changement de la fiche', async () => {
    render(<ExplicationDuScore contactId="c1" />);
    fireEvent.click(screen.getByRole('button', { name: 'Expliquer le score' }));
    expect(await screen.findByText(/Dernier changement : Score recalculé : 50 → 80 · Motif : création de la fiche/)).toBeInTheDocument();
    expect(api.listActivities).toHaveBeenCalledWith({ contact_id: 'c1', type: 'score_change', limit: 1 });
  });

  it('écarte les motifs d’un score précédent pendant une nouvelle lecture', async () => {
    const activité = (avant: number, après: number): ActivityResponse => ({
      id: `score-${après}`, contact_id: 'c1', type: 'score_change', title: 'Score',
      description: null, created_at: '2026-09-25T10:00:00',
      extra_data: JSON.stringify({ old_score: avant, new_score: après, reason: 'manual_recalculation' }),
    });
    let résoudreLectureRetardée!: (activités: ActivityResponse[]) => void;
    api.listActivities
      .mockResolvedValueOnce([activité(50, 80)])
      .mockImplementationOnce(() => new Promise<ActivityResponse[]>((resolve) => {
        résoudreLectureRetardée = resolve;
      }))
      .mockResolvedValueOnce([activité(100, 110)]);
    const { rerender } = render(<ExplicationDuScore contactId="c1" score={80} />);
    const bouton = screen.getByRole('button', { name: 'Expliquer le score' });
    bouton.focus();
    fireEvent.click(bouton);
    expect(await screen.findByText(/50 → 80/)).toBeVisible();

    rerender(<ExplicationDuScore contactId="c1" score={100} />);
    expect(screen.queryByText(/50 → 80/)).not.toBeInTheDocument();
    expect(screen.getByText(SCORE_AIDE)).toBeVisible();
    rerender(<ExplicationDuScore contactId="c1" score={110} />);
    expect(await screen.findByText(/100 → 110/)).toBeVisible();
    await act(async () => résoudreLectureRetardée([activité(80, 100)]));
    expect(screen.queryByText(/80 → 100/)).not.toBeInTheDocument();
    expect(screen.getByText(/100 → 110/)).toBeVisible();
    expect(bouton).toHaveFocus();
  });
});

describe('P-152 : branché sur la carte du Pipeline', () => {
  it('la carte porte le bouton, plus l’icône à infobulle', async () => {
    const { PipelineView } = await import('./PipelineView');
    const ouvrirLaFiche = vi.fn();
    render(
      <PipelineView
        contacts={[{
          id: 'ct-1', first_name: 'Alain', last_name: 'Moreau', company: null, email: null, phone: null, address: null,
          notes: null, tags: null, stage: 'contact', score: 145, source: null, last_interaction: null,
          created_at: '2026-08-28T10:00:00Z', updated_at: '2026-08-28T10:00:00Z',
        } as never]}
        onContactClick={ouvrirLaFiche}
        onStageChange={vi.fn()}
      />,
    );
    const bouton = screen.getByRole('button', { name: 'Expliquer le score' });
    // La carte ouvre la fiche au clic et part en glisser sur Entrée ou Espace :
    // déplier l'explication ne doit faire ni l'un ni l'autre.
    fireEvent.keyDown(bouton, { key: 'Enter' });
    fireEvent.click(bouton);
    expect(ouvrirLaFiche).not.toHaveBeenCalled();
    expect(bouton).toHaveAttribute('aria-expanded', 'true');
  });
});
