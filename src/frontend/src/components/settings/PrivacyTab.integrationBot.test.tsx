import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { request } from '../../services/api/core';
import { PrivacyTab } from './PrivacyTab';

vi.mock('./VoiceLocalSection', () => ({ VoiceLocalSection: () => null }));
vi.mock('../../services/api/rgpd', () => ({
  getPurgeSettings: vi.fn().mockResolvedValue({ enabled: true, months: 36 }),
}));
vi.mock('../../services/api/data', () => ({ listBackups: vi.fn().mockResolvedValue([]) }));
vi.mock('../../services/api/core', () => ({ request: vi.fn() }));

it('permet d’accorder, renouveler et révoquer l’accès local depuis Confidentialité', async () => {
  vi.mocked(request)
    .mockResolvedValueOnce({ actif: false })
    .mockResolvedValueOnce({ jeton: 'jeton-fictif-numero-un' })
    .mockResolvedValueOnce({ jeton: 'jeton-fictif-numero-deux' })
    .mockResolvedValueOnce({ actif: false });
  render(<PrivacyTab />);

  fireEvent.click(await screen.findByRole('button', { name: 'Gérer l’accès du Bot' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Autoriser la lecture des contacts' }));
  expect(await screen.findByLabelText('Jeton affiché une seule fois')).toHaveValue('jeton-fictif-numero-un');
  expect(request).toHaveBeenCalledWith('/api/config/integration-bot', {
    method: 'POST', body: JSON.stringify({ portees: ['contacts:lire'] }),
  });

  fireEvent.click(screen.getByRole('button', { name: 'Masquer le jeton' }));
  expect(screen.queryByLabelText('Jeton affiché une seule fois')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Renouveler le jeton' }));
  expect(await screen.findByLabelText('Jeton affiché une seule fois')).toHaveValue('jeton-fictif-numero-deux');
  fireEvent.click(screen.getByRole('button', { name: 'Révoquer l’accès' }));
  expect(await screen.findByText('Accès désactivé')).toBeInTheDocument();
  expect(screen.queryByLabelText('Jeton affiché une seule fois')).not.toBeInTheDocument();
});
