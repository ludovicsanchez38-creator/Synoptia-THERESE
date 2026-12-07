/**
 * 0.91, plan point 3 (Ludo, TG 24490) : Mistral est proposé en premier à la
 * mise en route. Un nouvel utilisateur le voit en tête, présélectionné, avec
 * le badge « Recommandé » ; Ollama détecté garde sa place devant (P-111).
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { LLMStep } from './LLMStep';

const apiMocks = vi.hoisted(() => ({
  getApiKeysWithCorrupted: vi.fn(),
  getOllamaStatus: vi.fn(),
  getSystemResources: vi.fn(),
  setApiKey: vi.fn(),
  setLLMConfig: vi.fn(),
}));

vi.mock('../../services/api', () => apiMocks);

const catalogueMocks = vi.hoisted(() => ({ chargerCatalogue: vi.fn() }));
vi.mock('../../lib/catalogueModeles', async (importOriginal) => {
  const reel = await importOriginal<typeof import('../../lib/catalogueModeles')>();
  return {
    ...reel,
    chargerCatalogue: (...args: Parameters<typeof reel.chargerCatalogue>) =>
      catalogueMocks.chargerCatalogue(...args) ?? Promise.resolve(null),
  };
});

const gib = 1024 ** 3;

function modele(name: string, taille: number, gereLesOutils = true) {
  return { name, size: taille * gib, modified_at: null, digest: null, gere_les_outils: gereLesOutils, motif_indisponible: null };
}

async function ouvrir(
  ollama: { available: boolean; models: Array<Record<string, unknown>> },
  keys: Record<string, boolean> = {},
) {
  apiMocks.getApiKeysWithCorrupted.mockResolvedValue({ keys, corrupted: [], sources: {} });
  apiMocks.getOllamaStatus.mockResolvedValue({ base_url: 'http://ollama.test', error: null, ...ollama });
  apiMocks.getSystemResources.mockResolvedValue({
    total_ram_bytes: 16 * gib,
    safe_local_model_ram_bytes: 8 * gib,
    ollama_context_margin_bytes: 2 * gib,
    detection_method: 'test',
  });
  render(<LLMStep onNext={vi.fn()} onBack={vi.fn()} />);
  await act(async () => Promise.resolve());
  await act(async () => Promise.resolve());
}

describe('0.91 : Mistral proposé en premier à la mise en route', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('nouvel utilisateur sans Ollama : Mistral en tête, présélectionné et recommandé', async () => {
    await ouvrir({ available: false, models: [] });
    const radios = screen.getAllByRole('radio');
    expect(radios[0]).toHaveAccessibleName(/Mistral AI/);
    expect(radios[0]).toHaveAttribute('aria-checked', 'true');
    expect(radios[0]).toHaveTextContent('Recommandé');
    expect(screen.getByRole('radio', { name: /Claude \(Anthropic\)/ })).not.toHaveTextContent('Recommandé');
    expect((screen.getByLabelText('Modèle') as HTMLSelectElement).value).toBe('mistral-large-4-0');
  });

  it('Ollama détecté sans modèle qui tienne en mémoire : Mistral suit Ollama et reste présélectionné', async () => {
    await ouvrir({ available: true, models: [modele('gros-modele:70b', 40)] });
    const radios = screen.getAllByRole('radio');
    expect(radios[0]).toHaveAccessibleName(/Ollama \(Local\)/);
    expect(radios[1]).toHaveAccessibleName(/Mistral AI/);
    expect(radios[1]).toHaveAttribute('aria-checked', 'true');
    expect(radios[1]).toHaveTextContent('Recommandé en ligne');
  });

  it('le catalogue proposé pour Mistral ne contient plus codestral-2508', async () => {
    await ouvrir({ available: false, models: [] });
    const options = Array.from((screen.getByLabelText('Modèle') as HTMLSelectElement).options).map((o) => o.value);
    expect(options).toContain('mistral-large-4-0');
    expect(options).not.toContain('codestral-2508');
  });
});

// Ludo, carte val-2026-12-07-14 q5 : « Proposer d'abord le fournisseur dont
// la clé existe, Mistral sinon ». L'ordre d'affichage, lui, ne bouge pas.
describe('0.91 : le fournisseur dont la clé existe est proposé d’abord', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  const coche = (nom: RegExp) => screen.getByRole('radio', { name: nom }).getAttribute('aria-checked');

  it('une clé Claude enregistrée : Claude présélectionné, Mistral reste en tête et recommandé', async () => {
    await ouvrir({ available: false, models: [] }, { anthropic: true });
    const radios = screen.getAllByRole('radio');
    expect(radios[0]).toHaveAccessibleName(/Mistral AI/);
    expect(radios[0]).toHaveTextContent('Recommandé');
    expect(coche(/Claude \(Anthropic\)/)).toBe('true');
    expect(coche(/Mistral AI/)).toBe('false');
    expect((screen.getByLabelText('Modèle') as HTMLSelectElement).value).toMatch(/^claude-/);
  });

  it('plusieurs clés dont Mistral : Mistral présélectionné', async () => {
    await ouvrir({ available: false, models: [] }, { anthropic: true, mistral: true });
    expect(coche(/Mistral AI/)).toBe('true');
  });

  it('plusieurs clés sans Mistral : le premier dans l’ordre affiché', async () => {
    await ouvrir({ available: false, models: [] }, { gemini: true, openai: true });
    expect(coche(/GPT \(OpenAI\)/)).toBe('true');
  });

  it('une clé enregistrée passe devant Ollama détecté, qui garde sa place en tête', async () => {
    await ouvrir({ available: true, models: [modele('qwen3:8b', 4.9)] }, { anthropic: true });
    expect(screen.getAllByRole('radio')[0]).toHaveAccessibleName(/Ollama \(Local\)/);
    expect(coche(/Claude \(Anthropic\)/)).toBe('true');
  });
});
