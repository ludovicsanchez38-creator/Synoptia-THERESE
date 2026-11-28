import { act, fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { updatePurgeSettings, type PurgeSettingsResponse } from '../../services/api/rgpd';
import { PrivacyTab } from './PrivacyTab';

vi.mock('./VoiceLocalSection', () => ({
  VoiceLocalSection: () => <div>Voix locale</div>,
}));

vi.mock('../../services/api/rgpd', () => ({
  getPurgeSettings: vi.fn().mockResolvedValue({ enabled: true, months: 36 }),
  updatePurgeSettings: vi.fn(async (enabled: boolean, months: number) => ({ enabled, months })),
}));

vi.mock('../../services/api/data', () => ({
  listBackups: vi.fn().mockResolvedValue([]),
}));

const enregistrer = () => screen.getByRole('button', { name: /^Enregistrer$/ });
const confirmation = () => screen.getByRole('button', { name: /^Enregistré !$/ });

describe('n-B-048 : confirmation des réglages de purge', () => {
  it.each(['durée', 'interrupteur'])('retire la confirmation après modification du réglage « %s »', async (champ) => {
    render(<PrivacyTab />);
    fireEvent.click(await screen.findByRole('button', { name: /^Enregistrer$/ }));
    await screen.findByRole('button', { name: 'Enregistré !' });

    if (champ === 'durée') {
      fireEvent.change(screen.getByRole('slider'), { target: { value: '42' } });
    } else {
      fireEvent.click(screen.getByRole('switch', { name: 'Purge automatique' }));
    }

    expect(enregistrer()).toBeEnabled();
  });

  it('retire la confirmation précédente quand un nouvel enregistrement échoue', async () => {
    render(<PrivacyTab />);
    fireEvent.click(await screen.findByRole('button', { name: /^Enregistrer$/ }));
    await screen.findByRole('button', { name: 'Enregistré !' });

    vi.mocked(updatePurgeSettings).mockRejectedValueOnce(new Error('Enregistrement indisponible.'));
    fireEvent.click(confirmation());

    expect(await screen.findByRole('alert')).toHaveTextContent('Enregistrement indisponible.');
    expect(enregistrer()).toBeEnabled();
  });

  it('ne confirme pas les modifications apportées pendant l’envoi', async () => {
    let répondre!: (réglages: PurgeSettingsResponse) => void;
    vi.mocked(updatePurgeSettings).mockReturnValueOnce(new Promise((resolve) => { répondre = resolve; }));
    render(<PrivacyTab />);
    fireEvent.click(await screen.findByRole('button', { name: /^Enregistrer$/ }));

    expect(updatePurgeSettings).toHaveBeenLastCalledWith(true, 36);
    expect(screen.getByRole('button', { name: /Enregistrement/ })).toBeDisabled();
    fireEvent.change(screen.getByRole('slider'), { target: { value: '48' } });
    await act(async () => répondre({ enabled: true, months: 36 }));

    expect(screen.getByRole('slider')).toHaveValue('48');
    expect(enregistrer()).toBeEnabled();
    fireEvent.click(enregistrer());
    await screen.findByRole('button', { name: 'Enregistré !' });
    expect(updatePurgeSettings).toHaveBeenLastCalledWith(true, 48);
  });

  it('laisse trois secondes à la nouvelle confirmation', async () => {
    vi.useFakeTimers();
    try {
      await act(async () => { render(<PrivacyTab />); });
      await act(async () => { fireEvent.click(enregistrer()); });
      await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
      await act(async () => { fireEvent.click(confirmation()); });
      await act(async () => { await vi.advanceTimersByTimeAsync(1000); });

      expect(confirmation()).toBeInTheDocument();
      await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
      expect(enregistrer()).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});
