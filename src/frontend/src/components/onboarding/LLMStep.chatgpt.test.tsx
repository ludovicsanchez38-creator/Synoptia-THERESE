import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { LLMStep } from './LLMStep';

const appels = vi.hoisted(() => ({
  ouvrir: vi.fn(), choisir: vi.fn(), requete: vi.fn(), suite: vi.fn(),
}));
vi.mock('../../services/api', () => ({
  getApiKeysWithCorrupted: async () => ({ keys: {}, corrupted: [], sources: {} }),
  getOllamaStatus: async () => ({ available: false, models: [] }),
  getSystemResources: async () => null,
  setLLMConfig: appels.choisir,
}));
vi.mock('../../services/api/core', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../services/api/core')>(), request: appels.requete,
}));
vi.mock('../../lib/catalogueModeles', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../lib/catalogueModeles')>(), chargerCatalogue: async () => null,
}));
vi.mock('@tauri-apps/plugin-shell', () => ({ open: appels.ouvrir }));
vi.mock('../../lib/utils', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../lib/utils')>(), isTauri: () => true,
}));

const forfait = { id: 'selection', nom: 'Compte 1', connecte: true, autorise: true,
  modeles: [{ id: 'sol', nom: 'Sol' }, { id: 'lune', nom: 'Lune' }] };
const url = 'https://auth.openai.com/api/accounts/authorize?client_id=dynamic_agent_client';
let issue: string;

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  issue = 'connecte';
  let termine = false;
  appels.choisir.mockResolvedValue({ provider: 'chatgpt', model: 'lune', consent_provider: 'chatgpt-selection' });
  appels.requete.mockImplementation(async (route: string, options?: { method?: string }) => {
    if (route.endsWith('/connexion')) return { id: 'essai', url };
    if (route.endsWith('/essai')) {
      if (options?.method === 'DELETE') return { etat: 'annule' };
      termine = issue === 'connecte';
      return { etat: issue, compte: forfait.id, modeles: forfait.modeles,
        message: issue === 'refuse' ? 'OpenAI ne permet pas cet usage dans cet espace de travail.' : 'Connexion prête.' };
    }
    return { comptes: termine ? [forfait] : [] };
  });
});

async function debut() {
  render(<LLMStep onNext={appels.suite} onBack={vi.fn()} />);
  const bouton = await screen.findByRole('button', { name: 'Continue with ChatGPT' });
  expect(bouton).toHaveAttribute('data-oai-siwc-button');
  expect(screen.getByText(
    "À la connexion, OpenAI vérifie si ton compte et ton espace de travail permettent d'utiliser ton forfait dans THÉRÈSE.",
  )).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'Forfait ChatGPT' })).not.toHaveTextContent(/\b(Go|Plus|Pro|Business)\b/);
  expect(screen.getByText(/aperçu/i)).toBeInTheDocument();
  fireEvent.click(bouton);
  await waitFor(() => expect(appels.ouvrir).toHaveBeenCalledWith(url));
}

it('attend un choix de modèle explicite avant d’activer le forfait', async () => {
  await debut();
  expect(await screen.findByRole('dialog')).toHaveTextContent(/forfait ChatGPT/);
  fireEvent.click(screen.getByRole('button', { name: 'J’ai compris' }));
  expect(appels.choisir).not.toHaveBeenCalled();
  fireEvent.change(await screen.findByLabelText('Modèle du forfait'), { target: { value: 'lune' } });
  fireEvent.click(screen.getByRole('button', { name: 'Utiliser ce forfait pour le chat' }));
  await waitFor(() => expect(appels.choisir).toHaveBeenCalledWith('chatgpt', 'lune', undefined, undefined, 'selection'));
  expect(appels.suite).toHaveBeenCalledWith('chatgpt', 'chatgpt-selection');
});

it('explique le refus du compte sans choisir une clé à la place du dirigeant', async () => {
  issue = 'refuse';
  await debut();
  expect(await screen.findByText(/OpenAI ne permet pas/)).toBeInTheDocument();
  expect(appels.choisir).not.toHaveBeenCalled();
  expect(appels.suite).not.toHaveBeenCalled();
});

it('annule une connexion en attente et garde le service choisi', async () => {
  issue = 'attente';
  await debut();
  fireEvent.click(await screen.findByRole('button', { name: 'Annuler la connexion' }));
  await waitFor(() => expect(appels.requete).toHaveBeenCalledWith('/api/config/chatgpt/connexion/essai', { method: 'DELETE' }));
  expect(appels.choisir).not.toHaveBeenCalled();
});
