/**
 * 0.91 (testeurs du 06/12/2026) : le plafond du jour se compte en dollars.
 * La barre du jour suit la dépense, le champ « Plafond du jour » se règle et
 * s'enregistre ; la limite en jetons reste réglable, rien n'est retiré.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({
  getEscalationStatus: vi.fn(),
  getTokenLimits: vi.fn(),
  setTokenLimits: vi.fn(),
}));
vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, ...api };
});

import { LimitsTab } from './LimitsTab';

const limites = {
  max_input_tokens: 8000, max_output_tokens: 4000, daily_input_limit: 20_000_000,
  daily_output_limit: 100000, monthly_budget_eur: 50, daily_budget_usd: 5, warn_at_percentage: 80,
};
const statut = {
  daily_usage: {
    date: '2026-12-06', input_tokens: 439_116, output_tokens: 12_000, total_tokens: 451_116,
    cost_eur: 0.46, input_limit: 20_000_000, output_limit: 100000, input_usage_pct: 2.2,
    output_usage_pct: 12, daily_budget_usd: 5, cost_usage_pct: 9.2,
  },
  monthly_usage: { month: '2026-12', input_tokens: 439_116, output_tokens: 12_000, total_tokens: 451_116, cost_eur: 0.46, budget_eur: 50, budget_usage_pct: 0.9 },
  limits: limites,
  recent_history_count: 40,
};

beforeEach(() => {
  vi.clearAllMocks();
  api.getEscalationStatus.mockResolvedValue(statut);
  api.getTokenLimits.mockResolvedValue(limites);
  api.setTokenLimits.mockResolvedValue(limites);
});

describe('0.91 : le plafond du jour en dollars', () => {
  it('la barre du jour suit la dépense, pas les jetons', async () => {
    render(<LimitsTab />);
    const libelle = await screen.findByText(/Plafond du jour \(5 \$\)/);
    // 0,46 $ sur 5 $ : 9 %. Les jetons (439 116 sur 500 000) auraient dit 88 %.
    expect(libelle.parentElement).toHaveTextContent(/\b9%/);
  });

  it('le plafond du jour se règle et s’enregistre, la limite en jetons reste', async () => {
    render(<LimitsTab />);
    const champ = await screen.findByLabelText(/Plafond du jour \(\$\)/);
    expect(champ).toHaveValue(5);
    expect(screen.getByLabelText(/Limite quotidienne \(tokens\)/)).toHaveValue(20_000_000);
    fireEvent.change(champ, { target: { value: '7.5' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sauver' }));
    await waitFor(() => expect(api.setTokenLimits).toHaveBeenCalled());
    expect(api.setTokenLimits.mock.calls[0][0]).toMatchObject({ daily_budget_usd: 7.5, daily_input_limit: 20_000_000 });
  });

  it('la carte en lecture seule dit la dépense du jour et son plafond', async () => {
    render(<LimitsTab lectureSeule />);
    fireEvent.click(await screen.findByText('Voir le détail de la consommation'));
    const jour = screen.getByText('Aujourd’hui').parentElement;
    expect(jour).toHaveTextContent('0.4600 $');
    expect(jour).toHaveTextContent('plafond 5.00 $');
  });
});

describe.each([
  [0.001, '0.0010 $'],
  [0.015, '0.0150 $'],
  [0.000002, '< 0.0001 $'],
] as const)('D5, le plafond de %s $ est atteint', (montant, depense) => {
  beforeEach(() => {
    api.getTokenLimits.mockResolvedValue({ ...limites, daily_budget_usd: montant, monthly_budget_eur: montant });
    api.getEscalationStatus.mockResolvedValue({
      ...statut,
      daily_usage: { ...statut.daily_usage, cost_eur: montant, daily_budget_usd: montant },
      monthly_usage: { ...statut.monthly_usage, cost_eur: montant, budget_eur: montant },
    });
  });

  it('conserve le plafond exact en mode standard', async () => {
    render(<LimitsTab lectureSeule />);
    fireEvent.click(await screen.findByText('Voir le détail de la consommation'));
    const jour = screen.getByText('Aujourd’hui').parentElement;
    expect(jour).toHaveTextContent(depense);
    expect(jour).toHaveTextContent(`plafond ${montant} $`);
    expect(screen.getByText('Ce mois').parentElement).toHaveTextContent(depense);
  });

  it('affiche la dépense au-dessus de chaque barre pleine en mode Contributeur', async () => {
    render(<LimitsTab />);
    const jour = await screen.findByText(`Plafond du jour (${montant} $)`);
    expect(jour.parentElement).toHaveTextContent('100%');
    expect(screen.getByText(`Budget mensuel (${montant} $)`).parentElement).toHaveTextContent('100%');
    expect(screen.getByText('Coût').parentElement).toHaveTextContent(depense);
    expect(screen.getByText('Coût total').parentElement).toHaveTextContent(depense);
  });
});
