import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { LLMTab } from './LLMTab';

const compte = { id: 'selection', nom: 'Compte de test', connecte: true, autorise: true,
  modeles: [{ id: 'sol', nom: 'Sol' }, { id: 'lune', nom: 'Lune' }] };
const moteur = vi.hoisted(() => ({ requete: vi.fn(), choisir: vi.fn(), cle: vi.fn() }));

vi.mock('../../services/api/core', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../services/api/core')>(), request: moteur.requete,
}));
vi.mock('../../services/api', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../services/api')>(),
  getLLMConfig: async () => ({ provider: 'chatgpt', model: 'lune', compte_chatgpt: 'selection' }),
  setLLMConfig: moteur.choisir, setApiKey: moteur.cle,
}));

it('les réglages retrouvent le modèle choisi et déconnectent le compte sans toucher aux clés', async () => {
  let sorti = false;
  moteur.requete.mockImplementation(async (route: string) => {
    if (route.endsWith('/deconnexion')) {
      sorti = true;
      return { revoque: true };
    }
    return { comptes: [sorti ? { ...compte, connecte: false, autorise: false, modeles: [] } : compte] };
  });
  const changer = vi.fn();
  render(<LLMTab selectedProvider="chatgpt" selectedModel="lune" apiKeys={{ openai: true }}
    apiKeyInput="" setApiKeyInput={vi.fn()} showApiKey={false} setShowApiKey={vi.fn()}
    ollamaStatus={null} ollamaModels={[]} systemResources={null} saving={false} saved={false}
    error={null} setError={vi.fn()} onSelectProvider={changer} onSelectModel={vi.fn()} onSaveApiKey={vi.fn()} />);
  expect(screen.getByRole('heading', { level: 3 })).toHaveTextContent('Forfait ChatGPT');
  expect(screen.getByText(
    "À la connexion, OpenAI vérifie si ton compte et ton espace de travail permettent d'utiliser ton forfait dans THÉRÈSE.",
  )).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'Forfait ChatGPT' })).not.toHaveTextContent(/\b(Go|Plus|Pro|Business)\b/);
  expect(document.getElementById('settings-api-key')).toBeNull();
  expect(await screen.findByLabelText('Modèle du forfait')).toHaveValue('lune');
  fireEvent.click(screen.getByRole('button', { name: 'Déconnecter ce compte' }));
  await waitFor(() => expect(moteur.requete).toHaveBeenCalledWith('/api/config/chatgpt/deconnexion',
    { method: 'POST', body: JSON.stringify({ compte: 'selection' }) }));
  expect(await screen.findByText(/Compte déconnecté/)).toBeInTheDocument();
  expect(screen.queryByLabelText('Modèle du forfait')).toBeNull();
  expect(changer).not.toHaveBeenCalled();
  expect(moteur.choisir).not.toHaveBeenCalled();
  expect(moteur.cle).not.toHaveBeenCalled();
});

it('présente les trois voies dans le guide et distingue un compte connecté sans autorisation du forfait', async () => {
  moteur.requete.mockResolvedValue({ comptes: [{ ...compte, autorise: false, modeles: [] }] });
  render(<LLMTab selectedProvider="chatgpt" selectedModel="lune" apiKeys={{}}
    apiKeyInput="" setApiKeyInput={vi.fn()} showApiKey={false} setShowApiKey={vi.fn()}
    ollamaStatus={null} ollamaModels={[]} systemResources={null} saving={false} saved={false}
    error={null} setError={vi.fn()} onSelectProvider={vi.fn()} onSelectModel={vi.fn()} onSaveApiKey={vi.fn()} />);
  expect(screen.getByRole('region', { name: 'Obtenir une IA qui répond' }))
    .toHaveTextContent(/forfait ChatGPT.*clé.*ordinateur/);
  expect(await screen.findByText(/Forfait désactivé/)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Déconnecter ce compte' })).toBeInTheDocument();
  expect(screen.queryByLabelText('Modèle du forfait')).toBeNull();
});
