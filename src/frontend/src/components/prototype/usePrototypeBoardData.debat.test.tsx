import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { fil, ouverture } from './exempleDebat.testUtils';
import { useAccordDebat } from './accordTemporaire';
import { categoriesDebat } from './filDebat';
import { usePrototypeBoardData } from './usePrototypeBoardData';
import type { EvenementDebat, PreparationDebat } from '../../services/api/board';

const api = vi.hoisted(() => ({
  lancerDebat: vi.fn(), fluxDebat: vi.fn(), intervenirDebat: vi.fn(), arreterDebat: vi.fn(),
  streamDeliberation: vi.fn(), listAdvisors: vi.fn(), listBoardDecisions: vi.fn(),
}));
vi.mock('../../services/api/board', async original => ({
  ...await original<typeof import('../../services/api/board')>(), ...api,
}));

const carte: PreparationDebat = { ...ouverture, empreinte: 'nouvelle', categories: [...categoriesDebat] };
const demande = { question: ouverture.sujet, context: 'Huit places', mode: ouverture.mode };

beforeEach(() => {
  vi.clearAllMocks();
  api.lancerDebat.mockResolvedValue({ debat_id: ouverture.debat_id });
  api.listAdvisors.mockResolvedValue([]);
  api.listBoardDecisions.mockResolvedValue([]);
  api.fluxDebat.mockImplementation(async function* () { yield* fil; });
});

it('ne substitue pas l’accord d’Avis rapide et remet la carte en jeu au deuxième débat', async () => {
  const { result } = renderHook(() => usePrototypeBoardData(false));
  expect(api.lancerDebat).not.toHaveBeenCalled();
  for (const empreinte of ['première', 'deuxième']) {
    await act(async () => result.current.startDeliberation(demande, { ...carte, empreinte }));
    await waitFor(() => expect(result.current.run.status).toBe('complete'));
    expect(api.lancerDebat).toHaveBeenLastCalledWith(demande, { ...carte, empreinte });
    expect(result.current.run.debat?.fil).toEqual(fil);
    expect(result.current.run.decisionId).toBe(ouverture.debat_id);
    expect(result.current.run.phase).toBe('Débat terminé');
    act(() => result.current.resetRun());
    expect(result.current.run.status).toBe('idle');
  }
  expect(api.listBoardDecisions).toHaveBeenCalledTimes(2);
  expect(api.lancerDebat).toHaveBeenCalledTimes(2);
  expect(api.streamDeliberation).not.toHaveBeenCalled();
});

it('rend le refus au formulaire sans lancer un autre format ni effacer la saisie', async () => {
  api.lancerDebat.mockRejectedValueOnce(new Error('Prépare le débat à nouveau.'));
  const { result } = renderHook(() => usePrototypeBoardData(false));
  await act(async () => {
    await expect(result.current.startDeliberation(demande, carte)).rejects.toThrow('Prépare le débat à nouveau.');
  });
  expect(result.current.run.status).toBe('idle');
  expect(api.fluxDebat).not.toHaveBeenCalled();
  expect(api.streamDeliberation).not.toHaveBeenCalled();
});

it('garde le même débat en arrière-plan, interdit un second départ et reçoit l’arrêt du moteur', async () => {
  let liberer!: () => void;
  const attente = new Promise<void>(resolve => { liberer = resolve; });
  const fin: EvenementDebat = { type: 'fin', seq: 40, t: ouverture.t, raison: 'arret' };
  api.fluxDebat.mockImplementation(async function* () {
    yield* fil.slice(0, 38);
    await attente;
    yield fil[38];
    yield fin;
  });
  const { result, rerender } = renderHook((ouvert: boolean) => usePrototypeBoardData(ouvert), { initialProps: true });
  await act(async () => { await result.current.startDeliberation(demande, carte); });
  await waitFor(() => expect(result.current.run.debat?.fil).toHaveLength(38));
  rerender(false);
  await act(async () => result.current.startDeliberation(demande));
  expect(api.streamDeliberation).not.toHaveBeenCalled();
  expect(result.current.run.status).toBe('running');
  rerender(true);
  expect(api.fluxDebat).toHaveBeenCalledOnce();
  const intervention = fil[38];
  if (intervention.type !== 'intervention') throw new Error('Intervention absente');
  api.intervenirDebat.mockResolvedValueOnce(intervention);
  await act(async () => { await result.current.run.debat!.intervenir(intervention.texte); });
  expect(api.intervenirDebat).toHaveBeenCalledWith(ouverture.debat_id, intervention.texte);
  expect(result.current.run.debat?.fil).toHaveLength(39);
  await act(async () => { await result.current.run.debat!.arreter(); });
  expect(api.arreterDebat).toHaveBeenCalledWith(ouverture.debat_id);
  expect(result.current.run.status).toBe('running');
  await act(async () => { liberer(); });
  await waitFor(() => expect(result.current.run.phase).toBe('Débat arrêté'));
  expect(result.current.run.debat?.fil).toEqual([...fil.slice(0, 39), fin]);
  expect(api.lancerDebat).toHaveBeenCalledOnce();
});

it('reprend à la dernière séquence continue sans renvoyer le lancement', async () => {
  api.fluxDebat.mockImplementationOnce(async function* () { yield* fil.slice(0, 26); });
  api.fluxDebat.mockImplementationOnce(async function* () { yield* fil.slice(25); });
  const { result } = renderHook(() => usePrototypeBoardData(false));
  await act(async () => result.current.startDeliberation(demande, carte));
  await waitFor(() => expect(result.current.run.status).toBe('complete'));
  expect(api.fluxDebat.mock.calls.map(c => c[1])).toEqual([0, 26]);
  expect(api.lancerDebat).toHaveBeenCalledOnce();
  expect(result.current.run.debat?.fil).toEqual(fil);
});

it('signale un refus définitif du flux et rend la main sans relancer', async () => {
  api.fluxDebat.mockImplementationOnce(async function* () {
    yield ouverture;
    throw Object.assign(new Error('Débat introuvable.'), { status: 404 });
  });
  const { result } = renderHook(() => usePrototypeBoardData(false));
  await act(async () => result.current.startDeliberation(demande, carte));
  await waitFor(() => expect(result.current.run.status).toBe('error'));
  expect(result.current.run.error).toBe('Débat introuvable.');
  expect(result.current.run.debat?.fil).toEqual([ouverture]);
  act(() => result.current.resetRun());
  expect(result.current.run.status).toBe('idle');
  expect(api.lancerDebat).toHaveBeenCalledOnce();
});

const enCours = {
  id: ouverture.debat_id, question: ouverture.sujet, context: 'Huit places', created_at: ouverture.t,
  debat: true, raison: null, confidence: 'low', recommendation: 'Débat en cours.',
};

it.each(['cloud', 'sovereign'] as const)('retrouve le direct %s à la réouverture de Décision sans lancer de nouveau débat', async mode => {
  const debut = { ...ouverture, mode };
  api.listBoardDecisions.mockResolvedValueOnce([{ ...enCours, mode }]);
  let clore!: () => void;
  const attente = new Promise<void>(resolve => { clore = resolve; });
  api.fluxDebat.mockImplementation(async function* () {
    yield debut;
    yield* fil.slice(1, 38);
    await attente;
    yield { type: 'fin', seq: 40, t: ouverture.t, raison: 'arret' };
  });
  const { result, rerender } = renderHook((ouvert: boolean) => usePrototypeBoardData(ouvert), { initialProps: false });
  expect(api.fluxDebat).not.toHaveBeenCalled();
  rerender(true);
  await waitFor(() => expect(result.current.run.status).toBe('running'));
  expect(result.current.run).toMatchObject({ question: ouverture.sujet, context: 'Huit places', mode, decisionId: enCours.id });
  expect(result.current.run.debat?.fil).toEqual([debut, ...fil.slice(1, 38)]);
  const accord = renderHook(useAccordDebat);
  expect(accord.result.current).toEqual(mode === 'cloud' ? { id: enCours.id, timestamp: ouverture.t } : null);
  expect(api.fluxDebat).toHaveBeenCalledWith(enCours.id, 0, expect.any(AbortSignal));
  api.listBoardDecisions.mockResolvedValueOnce([{ ...enCours, mode }]);
  await act(async () => result.current.refresh());
  await act(async () => result.current.startDeliberation(demande, carte));
  expect(api.fluxDebat).toHaveBeenCalledOnce();
  expect(api.lancerDebat).not.toHaveBeenCalled();
  expect(api.streamDeliberation).not.toHaveBeenCalled();
  const intervention = fil[38];
  if (intervention.type !== 'intervention') throw new Error('Intervention absente');
  api.intervenirDebat.mockResolvedValueOnce(intervention);
  await act(async () => result.current.run.debat!.intervenir(intervention.texte));
  expect(result.current.run.debat?.fil.at(-1)).toEqual(intervention);
  await act(async () => result.current.run.debat!.arreter());
  expect(api.arreterDebat).toHaveBeenCalledWith(enCours.id);
  await act(async () => clore());
  await waitFor(() => expect(result.current.run.phase).toBe('Débat arrêté'));
  expect(result.current.run.debat?.fil).toHaveLength(40);
  expect(accord.result.current).toBeNull();
  expect(api.lancerDebat).not.toHaveBeenCalled();
});

it('ne rejoint ni une décision de la 0.91, ni un débat clos ou interrompu', async () => {
  api.listBoardDecisions.mockResolvedValueOnce([
    { ...enCours, mode: 'cloud', debat: false },
    { ...enCours, mode: 'cloud', raison: 'termine' },
    { ...enCours, mode: 'sovereign', raison: 'interrompu' },
  ]);
  const { result } = renderHook(() => usePrototypeBoardData(true));
  await waitFor(() => expect(result.current.resource.status).toBe('ready'));
  expect(result.current.run.status).toBe('idle');
  expect(api.fluxDebat).not.toHaveBeenCalled();
  expect(api.lancerDebat).not.toHaveBeenCalled();
});
