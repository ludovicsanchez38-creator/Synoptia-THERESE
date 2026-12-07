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
