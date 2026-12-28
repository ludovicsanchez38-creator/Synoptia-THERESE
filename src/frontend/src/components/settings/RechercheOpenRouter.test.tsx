import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { LLMStep } from '../onboarding/LLMStep';
import { LLMTab } from './LLMTab';

vi.mock('../../lib/catalogueModeles', async (original) => ({
  ...await original<typeof import('../../lib/catalogueModeles')>(),
  chargerCatalogue: async () => [
    { id: 'repere/initial', name: 'Initial' },
    { id: 'nouveau/abc', name: 'Modèle à essayer' },
  ],
}));
vi.mock('../../services/api', () => ({
  getApiKeysWithCorrupted: vi.fn().mockResolvedValue({ keys: {}, sources: {} }),
  getOllamaStatus: vi.fn().mockResolvedValue({ available: false, models: [] }),
  getSystemResources: vi.fn().mockResolvedValue(null),
  getLLMConfig: vi.fn().mockResolvedValue({ provider: 'openrouter', model: 'repere/initial' }),
}));

it.each(['réglages', 'mise en route'])('filtre sans remplacer le choix dans les %s', async (vue) => {
  const choisir = vi.fn();
  render(vue === 'réglages' ? (
    <LLMTab selectedProvider="openrouter" selectedModel="repere/initial" apiKeys={{}} corruptedKeys={[]}
      apiKeyInput="" setApiKeyInput={vi.fn()} showApiKey={false} setShowApiKey={vi.fn()} ollamaStatus={null}
      ollamaModels={[]} systemResources={null} saving={false} saved={false} error={null} setError={vi.fn()}
      onSelectProvider={vi.fn()} onSelectModel={choisir} onSaveApiKey={vi.fn()} />
  ) : <LLMStep onNext={vi.fn()} onBack={vi.fn()} choixPrecedent="openrouter" />);
  await screen.findByRole('option', { name: 'Initial' });
  const liste = screen.getByLabelText('Modèle');
  const recherche = screen.getByRole('searchbox');
  fireEvent.change(recherche, { target: { value: 'absent' } });
  expect(screen.getByText(/Aucun résultat/)).toBeInTheDocument();
  expect(screen.queryByRole('option', { name: /essayer/ })).toBeNull();
  fireEvent.change(recherche, { target: { value: 'modele a essayer' } });
  expect(screen.getByRole('option', { name: /essayer/ })).toBeInTheDocument();
  expect(liste).toHaveValue('repere/initial');
  expect(choisir).not.toHaveBeenCalled();
  fireEvent.change(liste, { target: { value: 'nouveau/abc' } });
  if (vue === 'réglages') expect(choisir).toHaveBeenCalledWith('nouveau/abc');
  else expect(liste).toHaveValue('nouveau/abc');
});
