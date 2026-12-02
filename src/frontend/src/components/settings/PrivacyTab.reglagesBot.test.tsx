import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { request, viderLesAccords } from '../../services/api/core';
import { setApiKey } from '../../services/api/config';
import { PrivacyTab } from './PrivacyTab';

vi.mock('./VoiceLocalSection', () => ({ VoiceLocalSection: () => null }));
vi.mock('../../services/api/rgpd', () => ({
  getPurgeSettings: vi.fn().mockResolvedValue({ enabled: true, months: 36 }),
}));
vi.mock('../../services/api/data', () => ({ listBackups: vi.fn().mockResolvedValue([]) }));
vi.mock('../../services/api/core', () => ({ request: vi.fn(), viderLesAccords: vi.fn().mockResolvedValue(undefined) }));
vi.mock('../../services/api/config', () => ({ setApiKey: vi.fn().mockResolvedValue(undefined) }));

it('fait relire le réglage exact, sépare la clé, l’accord cloud et la délégation', async () => {
  const etat = {
    actif: true, agent: 'Hermes', choix_autorises: [], journal: [],
    demandes: [{
      id: 'demande-fictive', agent: 'Hermes', avant: { fournisseur: 'openai', modele: 'gpt-6.2-sol' },
      apres: { famille: 'chat', fournisseur: 'anthropic', modele: 'claude-sonnet-5-5' },
      cle_disponible: false, accord_cloud: false, conditions_valides: true,
    }],
  };
  vi.mocked(request).mockImplementation(async () => structuredClone(etat));
  render(<PrivacyTab ouvrirReglagesBot />);

  const region = await screen.findByRole('region', { name: 'Réglages par Hermes' });
  await screen.findByRole('heading', { name: 'Modèle du chat demandé par Hermes' });
  expect(region).toHaveTextContent('gpt-6.2-sol');
  expect(region).toHaveTextContent('claude-sonnet-5-5');
  expect(region).toHaveTextContent('Anthropic');
  expect(screen.getByRole('button', { name: 'Autoriser ce choix pour Hermes' })).toBeDisabled();

  const champ = screen.getByLabelText('Clé API Anthropic');
  expect(champ).toHaveAttribute('type', 'password');
  fireEvent.change(champ, { target: { value: 'sk-ant-exemple-purement-fictif' } });
  etat.demandes[0].cle_disponible = true;
  fireEvent.click(screen.getByRole('button', { name: 'Enregistrer la clé dans THÉRÈSE' }));
  await waitFor(() => expect(setApiKey).toHaveBeenCalledWith('anthropic', 'sk-ant-exemple-purement-fictif'));
  expect(vi.mocked(request).mock.calls.flat().join(' ')).not.toContain('sk-ant-exemple-purement-fictif');

  await waitFor(() => expect(screen.queryByLabelText('Clé API Anthropic')).not.toBeInTheDocument());
  expect(screen.getByRole('button', { name: 'Autoriser ce choix pour Hermes' })).toBeDisabled();
  etat.demandes[0].accord_cloud = true;
  fireEvent.click(screen.getByRole('button', { name: 'Autoriser cet envoi cloud' }));
  await waitFor(() => expect(viderLesAccords).toHaveBeenCalledOnce());
  await waitFor(() => expect(screen.getByRole('button', { name: 'Autoriser ce choix pour Hermes' })).toBeEnabled());

  fireEvent.click(screen.getByRole('button', { name: 'Autoriser ce choix pour Hermes' }));
  await waitFor(() => expect(request).toHaveBeenCalledWith('/api/config/integration-bot/reglages/demandes/demande-fictive', {
    method: 'POST', body: JSON.stringify({ decision: 'autoriser' }),
  }));
});
