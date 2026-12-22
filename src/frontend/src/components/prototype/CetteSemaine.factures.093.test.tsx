/** 0.93 : une facture qui arrive à échéance se lit dans la semaine et ouvre Devis et factures. */
import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { usePersonalisationStore } from '../../stores/personalisationStore';
import { CetteSemaine } from './CetteSemaine';

vi.mock('../../services/api/dashboard', () => ({
  fetchSemaineDashboard: vi.fn(async () => ({
    date: '2026-12-22', mois: '2026-12', encaisse_du_mois: {}, prospects_par_etape: {}, indisponibles: [],
    a_venir: [{ kind: 'facture', id: 'f-1', contact_id: 'c-1', titre: 'À encaisser : FACT-2026-012, Garage Mistral (1 440,00 €)', date: '2026-12-23T00:00:00' }],
  })),
}));

describe('une facture à échéance cette semaine', () => {
  const masques = usePersonalisationStore.getState().modulesMasques;
  beforeEach(() => usePersonalisationStore.setState({ modulesMasques: [] }));
  afterEach(() => usePersonalisationStore.setState({ modulesMasques: masques }));

  it('ouvre Devis et factures, pas la fiche du client', async () => {
    const [facture, contact] = [vi.fn(), vi.fn()];
    render(<CetteSemaine onOpenContact={contact} onOpenTasks={vi.fn()} onOpenInvoices={facture} />);
    fireEvent.click(await screen.findByRole('button', { name: /À encaisser : FACT-2026-012.*mercredi 23 déc/ }));
    expect(facture).toHaveBeenCalledOnce();
    expect(contact).not.toHaveBeenCalled();
  });

  it('se tait quand la facturation est masquée', async () => {
    usePersonalisationStore.setState({ modulesMasques: ['billing'] as never });
    render(<CetteSemaine onOpenContact={vi.fn()} onOpenTasks={vi.fn()} />);
    expect(await screen.findByText('Rien de daté dans les sept prochains jours.')).toBeInTheDocument();
  });
});
