/**
 * 0.93 (Plateau, passe 2) : « la limite quotidienne de sortie est atteinte »
 * envoyait vers cet écran, où aucun champ ne la réglait. La journée s'arrêtait
 * jusqu'à minuit, à 8 % du plafond en dollars.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({ getEscalationStatus: vi.fn(), getTokenLimits: vi.fn(), setTokenLimits: vi.fn() }));
vi.mock('../../services/api', async () => ({
  ...(await vi.importActual<typeof import('../../services/api')>('../../services/api')), ...api,
}));

import { LimitsTab } from './LimitsTab';

it('la limite quotidienne de sortie se relève et s’enregistre', async () => {
  const limites = {
    max_input_tokens: 8000, max_output_tokens: 4000, daily_input_limit: 20_000_000,
    daily_output_limit: 100_000, monthly_budget_eur: 50, daily_budget_usd: 5, warn_at_percentage: 80,
  };
  api.getEscalationStatus.mockResolvedValue({
    daily_usage: { date: '2026-12-22', input_tokens: 1_512_900, output_tokens: 102_176, total_tokens: 1_615_076, cost_eur: 0.38,
      input_limit: 20_000_000, output_limit: 100_000, input_usage_pct: 7.5, output_usage_pct: 102, daily_budget_usd: 5, cost_usage_pct: 7.6 },
    monthly_usage: { month: '2026-12', input_tokens: 1, output_tokens: 1, total_tokens: 2, cost_eur: 0.38, budget_eur: 50, budget_usage_pct: 0.8 },
    limits: limites, recent_history_count: 1,
  });
  api.getTokenLimits.mockResolvedValue(limites);
  api.setTokenLimits.mockResolvedValue(limites);
  render(<LimitsTab />);
  const champ = await screen.findByLabelText('Limite quotidienne de sortie (tokens)');
  expect(champ).toHaveValue(100_000);
  fireEvent.change(champ, { target: { value: '500000' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sauver' }));
  await waitFor(() => expect(api.setTokenLimits).toHaveBeenCalledWith(expect.objectContaining({
    daily_output_limit: 500_000, daily_input_limit: 20_000_000,
  })));
});
