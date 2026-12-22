/**
 * 0.93 (Plateau, passe 2) : une traiteuse en micro-entreprise n'était jamais
 * interrogée sur la TVA. Chaque devis reposait la question, le PDF n'avait pas
 * sa mention légale et une ligne ajoutée à la main partait à 20 %.
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ProfileStep } from './ProfileStep';

const apiMocks = vi.hoisted(() => ({ setProfile: vi.fn(), importClaudeMd: vi.fn(), getProfile: vi.fn() }));
vi.mock('../../services/api', () => apiMocks);

async function ouvrir() {
  render(<ProfileStep onNext={vi.fn()} onBack={vi.fn()} />);
  await act(async () => { await Promise.resolve(); });
  if (!screen.queryByLabelText(/SIRET/)) fireEvent.click(screen.getByRole('button', { name: /Je facture avec THÉRÈSE/ }));
}
const continuer = () => act(async () => { fireEvent.click(screen.getByTestId('onboarding-next-btn')); await Promise.resolve(); });

describe('la TVA se demande à la mise en route', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMocks.setProfile.mockResolvedValue({});
    apiMocks.getProfile.mockResolvedValue(null);
  });

  it('« Non, franchise en base » part avec le profil', async () => {
    await ouvrir();
    fireEvent.change(screen.getByLabelText('Nom complet *'), { target: { value: 'Karima Benali' } });
    fireEvent.change(screen.getByLabelText('Factures-tu la TVA ?'), { target: { value: 'franchise' } });
    await continuer();
    expect(apiMocks.setProfile).toHaveBeenCalledWith(expect.objectContaining({ regime_tva: 'franchise' }));
  });

  it('sans réponse, le régime du profil ne change pas', async () => {
    await ouvrir();
    fireEvent.change(screen.getByLabelText('Nom complet *'), { target: { value: 'Karima Benali' } });
    await continuer();
    expect(apiMocks.setProfile.mock.calls[0][0]).not.toHaveProperty('regime_tva');
  });

  it('le régime déjà déclaré se relit', async () => {
    apiMocks.getProfile.mockResolvedValue({ name: 'Karima Benali', siret: '99988877900009', regime_tva: 'franchise' });
    await ouvrir();
    expect(screen.getByLabelText('Factures-tu la TVA ?')).toHaveValue('franchise');
  });
});
