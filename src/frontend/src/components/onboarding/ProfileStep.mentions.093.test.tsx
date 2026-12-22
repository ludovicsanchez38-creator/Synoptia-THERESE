/**
 * 0.93 (Plateau, passe 1) : après « Je facture avec THÉRÈSE », le premier PDF
 * était refusé, faute d'une forme juridique que la mise en route ne demandait pas.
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

describe('les mentions de facturation dès la mise en route', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMocks.setProfile.mockResolvedValue({});
    apiMocks.getProfile.mockResolvedValue(null);
  });

  it('la forme juridique et le capital partent avec le profil', async () => {
    await ouvrir();
    fireEvent.change(screen.getByLabelText('Nom complet *'), { target: { value: 'Sonia Volpi' } });
    fireEvent.change(screen.getByLabelText('Forme juridique'), { target: { value: 'SARL' } });
    fireEvent.change(screen.getByLabelText('Capital social en euros'), { target: { value: '5 000' } });
    await act(async () => { fireEvent.click(screen.getByTestId('onboarding-next-btn')); await Promise.resolve(); });
    expect(apiMocks.setProfile).toHaveBeenCalledWith(expect.objectContaining({ legal_form: 'SARL', share_capital: '5 000' }));
  });

  it('un profil déjà rempli garde sa forme juridique', async () => {
    apiMocks.getProfile.mockResolvedValue({ name: 'Sonia Volpi', siret: '99900011000018', legal_form: 'EI', share_capital: '' });
    await ouvrir();
    expect(screen.getByLabelText('Forme juridique')).toHaveValue('EI');
  });

  it('un SIRET mal recopié se signale en quittant le champ, sans bloquer', async () => {
    await ouvrir();
    const champ = screen.getByLabelText(/SIRET/);
    fireEvent.focus(champ);
    fireEvent.change(champ, { target: { value: '123 456 789 00011' } });
    expect(screen.queryByText(/faute de frappe/)).toBeNull();
    fireEvent.blur(champ);
    expect(screen.getByText(/faute de frappe/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Nom complet *'), { target: { value: 'Sonia Volpi' } });
    await act(async () => { fireEvent.click(screen.getByTestId('onboarding-next-btn')); await Promise.resolve(); });
    expect(apiMocks.setProfile).toHaveBeenCalledOnce();
  });
});
