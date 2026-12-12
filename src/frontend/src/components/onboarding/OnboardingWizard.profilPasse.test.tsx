import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { OnboardingWizard } from './OnboardingWizard';

const api = vi.hoisted(() => ({
  getProfile: vi.fn(),
  setProfile: vi.fn(),
  getConfigStats: vi.fn(),
}));

vi.mock('../../services/api', () => api);
vi.mock('./WelcomeStep', () => ({
  WelcomeStep: ({ onNext }: { onNext: () => void }) => <button onClick={onNext}>Commencer</button>,
}));
vi.mock('./LLMStep', () => ({
  LLMStep: ({ onBack, onNext }: { onBack: () => void; onNext: (choix: null) => void }) => (
    <>
      <button onClick={onBack}>Revoir le profil</button>
      <button onClick={() => onNext(null)}>Configurer plus tard</button>
    </>
  ),
}));
vi.mock('./SecurityStep', () => ({ SecurityStep: () => <h2>Sécurité</h2> }));

function etape(index: number) {
  const liste = screen.getByRole('list', { name: 'Étapes de configuration' });
  return within(liste).getAllByRole('listitem')[index].querySelector('[data-etat]');
}

async function afficherProfil() {
  render(<OnboardingWizard isOpen onComplete={vi.fn()} />);
  fireEvent.click(screen.getByRole('button', { name: 'Commencer' }));
  const champ = await screen.findByRole('textbox', { name: /Nom complet/ });
  await waitFor(() => expect(screen.getByTestId('onboarding-next-btn')).toBeEnabled());
  return champ;
}

describe('j-integration-018, état du profil à la mise en route', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getProfile.mockResolvedValue({ name: '' });
    api.setProfile.mockResolvedValue({});
  });

  it.each(['', 'Nom saisi sans enregistrer'])('distingue Passer du profil enregistré, champ « %s »', async (nom) => {
    const champ = await afficherProfil();
    if (nom) fireEvent.change(champ, { target: { value: nom } });
    fireEvent.click(screen.getByRole('button', { name: 'Passer' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Configurer plus tard' }));
    expect(api.setProfile).not.toHaveBeenCalled();
    expect(etape(1)).toHaveAttribute('data-etat', 'passee');
    expect(etape(2)).toHaveAttribute('data-etat', 'passee');
    expect(screen.getAllByLabelText('Étape passée')).toHaveLength(2);
  });

  it('remplace le signe moins par la coche après Retour puis enregistrement', async () => {
    await afficherProfil();
    fireEvent.click(screen.getByRole('button', { name: 'Passer' }));
    expect(etape(1)).toHaveAttribute('data-etat', 'passee');
    fireEvent.click(await screen.findByRole('button', { name: 'Revoir le profil' }));
    expect(etape(1)).toHaveAttribute('data-etat', 'courante');
    const champ = await screen.findByRole('textbox', { name: /Nom complet/ });
    await waitFor(() => expect(screen.getByTestId('onboarding-next-btn')).toBeEnabled());
    fireEvent.change(champ, { target: { value: 'Camille Durand' } });
    vi.useFakeTimers();
    try {
      await act(async () => fireEvent.click(screen.getByTestId('onboarding-next-btn')));
      expect(api.setProfile).toHaveBeenCalledTimes(1);
      expect(etape(1)).toHaveAttribute('data-etat', 'courante');
      act(() => vi.advanceTimersByTime(650));
      expect(etape(1)).toHaveAttribute('data-etat', 'faite');
    } finally {
      vi.useRealTimers();
    }
  });

  it('conserve la coche du profil déjà enregistré quand on passe sans modifier', async () => {
    api.getProfile.mockResolvedValue({ name: 'Camille Durand' });
    const champ = await afficherProfil();
    expect(champ).toHaveValue('Camille Durand');
    fireEvent.click(screen.getByRole('button', { name: 'Passer' }));
    expect(api.setProfile).not.toHaveBeenCalled();
    expect(etape(1)).toHaveAttribute('data-etat', 'faite');
  });
});
