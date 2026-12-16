import { act, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { PrivacyTab } from '../settings/PrivacyTab';
import { hasCloudConsent } from '../../lib/consent';
import { flushConsentDecisions } from '../../lib/consentSync';
import { request } from '../../services/api/core';
import { installLocalStorageStub } from '../../test/localStorage-stub';
import { fil, ouverture } from './exempleDebat.testUtils';
import { categoriesDebat } from './filDebat';
import { usePrototypeBoardData } from './usePrototypeBoardData';
import type { BoardMode } from '../../services/api/board';

vi.mock('../settings/VoiceLocalSection', () => ({ VoiceLocalSection: () => null }));
vi.mock('../../services/api/core', () => ({ request: vi.fn() }));
vi.mock('../../services/api/data', () => ({ listBackups: vi.fn().mockResolvedValue([]) }));
vi.mock('../../services/api/rgpd', () => ({
  getPurgeSettings: vi.fn().mockResolvedValue({ enabled: true, months: 36 }),
}));
const flux = vi.hoisted(() => vi.fn());
vi.mock('../../services/api/board', () => ({
  lancerDebat: vi.fn().mockResolvedValue({ debat_id: 'essai' }),
  fluxDebat: flux, listAdvisors: vi.fn(), listBoardDecisions: vi.fn(),
}));

beforeEach(() => {
  vi.clearAllMocks();
  installLocalStorageStub();
  localStorage.setItem('therese:data-profile', 'profil de recette');
  vi.mocked(request).mockResolvedValue({});
});

async function lancer(mode: BoardMode = 'cloud') {
  let clore!: () => void;
  const attente = new Promise<void>(resolve => { clore = resolve; });
  flux.mockImplementationOnce(async function* () {
    yield { ...ouverture, mode };
    await attente;
    yield { ...fil.at(-1), seq: 2 };
  });
  const { result } = renderHook(() => usePrototypeBoardData(false));
  const carte = {
    ...ouverture, mode, empreinte: 'essai', categories: mode === 'cloud' ? [...categoriesDebat] : [],
  };
  await act(async () => result.current.startDeliberation({ question: ouverture.sujet, mode }, carte));
  await waitFor(() => expect(result.current.run.debat?.fil).toHaveLength(1));
  return async () => {
    await act(async () => clore());
    await waitFor(() => expect(result.current.run.status).toBe('complete'));
  };
}

it('permet de retirer l’accord du débat en cours sans accord durable ni accord Avis rapide', async () => {
  const terminer = await lancer();
  render(<PrivacyTab />);
  const retirer = await screen.findByRole('button', { name: 'Révoquer' });
  expect(retirer).toHaveAccessibleDescription(/Débat en cours/);
  expect(hasCloudConsent('llm', 'board-debat')).toBe(false);
  expect(hasCloudConsent('llm', 'board')).toBe(false);
  expect(request).not.toHaveBeenCalled();
  await act(async () => { fireEvent.click(retirer); await flushConsentDecisions(); });
  expect(request).toHaveBeenCalledOnce();
  expect(JSON.parse(String(vi.mocked(request).mock.calls[0][1]?.body)))
    .toMatchObject({ purpose: 'llm', provider: 'board-debat', granted: false });
  expect(screen.getByRole('heading', { name: 'Consentements cloud' })).toHaveFocus();
  expect(screen.queryByText(/Débat en cours/)).toBeNull();
  await terminer();
});

it('suit l’ouverture et la fin dans Confidentialité, sans accord pour un débat local', async () => {
  render(<PrivacyTab />);
  await screen.findByRole('heading', { name: 'Consentements cloud' });
  const terminerLocal = await lancer('sovereign');
  expect(screen.queryByText(/Débat en cours/)).toBeNull();
  await terminerLocal();
  const terminer = await lancer();
  expect(await screen.findByText(/Débat en cours/)).toBeVisible();
  await terminer();
  expect(screen.queryByText(/Débat en cours/)).toBeNull();
  expect(request).not.toHaveBeenCalled();
});
