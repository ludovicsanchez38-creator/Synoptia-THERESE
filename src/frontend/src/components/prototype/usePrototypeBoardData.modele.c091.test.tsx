/**
 * THÉRÈSE 0.91, point 17 quindecies : la trame de départ d'un conseiller
 * porte son modèle, et l'état de la délibération le garde pour la carte.
 */
import { act, renderHook, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('../../services/api/processingTasks', () => ({ annulerTraitement: vi.fn() }));
vi.mock('../../services/api/board', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../services/api/board')>();
  return {
    ...actual,
    getBoardDecision: vi.fn(),
    listAdvisors: vi.fn().mockResolvedValue([]),
    listBoardDecisions: vi.fn().mockResolvedValue([]),
    streamDeliberation: vi.fn(),
  };
});

import { streamDeliberation, type BoardDeliberationChunk } from '../../services/api/board';
import { usePrototypeBoardData } from './usePrototypeBoardData';

async function* trames(values: BoardDeliberationChunk[]) {
  for (const value of values) yield value;
}

describe('usePrototypeBoardData : le modèle de chaque conseiller', () => {
  it('garde le modèle annoncé au départ du conseiller', async () => {
    vi.mocked(window.localStorage.getItem).mockReturnValue(JSON.stringify({
      version: '2',
      grants: { 'llm:board': { purpose: 'llm', provider: 'board', timestamp: '2026-12-07T10:00:00Z' } },
    }));
    vi.mocked(streamDeliberation).mockImplementation(() => trames([
      { type: 'advisor_start', role: 'analyst', name: "L'Analyste", provider: 'synthetic', model: 'hf:zai-org/GLM-5.3', content: '' },
      { type: 'error', content: 'arrêt du test' },
    ]));
    const { result } = renderHook(() => usePrototypeBoardData(true));
    await waitFor(() => expect(result.current.resource.status).toBe('ready'));

    await act(async () => result.current.startDeliberation({ question: 'Dois-je ouvrir un second atelier ?', mode: 'cloud' }));

    expect(result.current.run.advisors.analyst?.model).toBe('hf:zai-org/GLM-5.3');
    expect(result.current.run.advisors.analyst?.provider).toBe('synthetic');
  });
});

it('conserve le tarif inconnu des avis et de la synthèse dans le flux', async () => {
  vi.mocked(window.localStorage.getItem).mockReturnValue(JSON.stringify({
    version: '2', grants: { 'llm:board': { purpose: 'llm', provider: 'board', timestamp: '2026-12-16T10:00:00Z' } },
  }));
  vi.mocked(streamDeliberation).mockImplementation(() => trames([
    { type: 'advisor_start', role: 'analyst', name: "L'Analyste", provider: 'synthetic', model: 'exemple', content: '' },
    { type: 'advisor_chunk', role: 'analyst', content: 'Oui.' },
    { type: 'advisor_done', role: 'analyst', content: '', cost_eur: null, tarif_connu: false },
    { type: 'synthesis_chunk', content: '{"recommendation":"Tester"}', cost_eur: null, tarif_connu: false },
    { type: 'error', content: 'arrêt du test' },
  ]));
  const { result } = renderHook(() => usePrototypeBoardData(false));
  await act(async () => result.current.startDeliberation({ question: 'Ouvrir un second atelier ?', mode: 'cloud' }));
  expect(result.current.run.advisors.analyst).toMatchObject({ tarif_connu: false, cost_eur: null });
  expect(result.current.run.synthesisUsage).toMatchObject({ tarif_connu: false, cost_eur: null });
});

it('conserve la provenance de la synthèse locale après les avis Cloud', async () => {
  vi.mocked(window.localStorage.getItem).mockReturnValue(JSON.stringify({
    version: '2', grants: { 'llm:board': { purpose: 'llm', provider: 'board', timestamp: '2026-12-16T10:00:00Z' } },
  }));
  const provenance = { provider: 'ollama', model: 'qwen2.5:3b', local: true, cost_eur: 0, tarif_connu: true };
  vi.mocked(streamDeliberation).mockImplementation(() => trames([
    { type: 'synthesis_chunk', content: '{"recommendation":"Tester"}', ...provenance },
    { type: 'done', content: 'decision-1' },
  ]));
  const { result } = renderHook(() => usePrototypeBoardData(false));
  await act(async () => result.current.startDeliberation({ question: 'Ouvrir un second atelier ?', mode: 'cloud' }));
  expect(result.current.run.synthesisUsage).toMatchObject(provenance);
});
