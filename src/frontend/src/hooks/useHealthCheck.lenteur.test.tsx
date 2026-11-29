import { act, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ConnectionStatus } from '../components/ui/ConnectionStatus';
import { API_BASE, apiFetch } from '../services/api/core';
import { useStatusStore } from '../stores/statusStore';
import { useHealthCheck } from './useHealthCheck';

const moteurLent = 'L’ordinateur est peut-être très chargé';

function Indicateur() {
  useHealthCheck();
  return <ConnectionStatus />;
}

function réponse(status = 200) {
  return new Response(JSON.stringify({ status: 'healthy', version: '0.85.0' }), { status });
}

function attendreRéponse(_url: string, { signal }: RequestInit, délai?: number) {
  return new Promise<Response>((resolve, reject) => {
    const timer = délai === undefined ? undefined : setTimeout(() => resolve(réponse()), délai);
    signal?.addEventListener('abort', () => {
      clearTimeout(timer);
      reject(signal.reason);
    }, { once: true });
  });
}

const avancer = (durée: number) => act(() => vi.advanceTimersByTimeAsync(durée));

describe('Surveillance du moteur sur un poste lent', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useStatusStore.setState(useStatusStore.getInitialState());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('signale une sonde en cours et accepte une réponse au-delà de 30 s', async () => {
    const fetch = vi.fn()
      .mockImplementationOnce(() => new Promise((resolve) => setTimeout(() => resolve(réponse()), 34_000)))
      .mockResolvedValueOnce(réponse());
    vi.stubGlobal('fetch', fetch);
    render(<Indicateur />);

    await avancer(4999);
    expect(screen.getByText('Démarrage du moteur...')).toBeVisible();
    await avancer(1);
    expect(screen.getByText(moteurLent)).toBeVisible();
    expect(useStatusStore.getState().notifications).toEqual([]);

    await avancer(29_000);
    expect(useStatusStore.getState().latency).toBe(34_000);
    expect(screen.getByText(moteurLent)).toBeVisible();
    expect(fetch).toHaveBeenCalledTimes(1);
    await avancer(30_000);
    expect(screen.getByText('Moteur actif')).toBeVisible();
  });

  it('accorde un délai borné aux appels ordinaires pendant la lenteur, et respecte un délai explicite', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockImplementationOnce(() => new Promise((resolve) => setTimeout(() => resolve(réponse()), 12_000)))
      .mockImplementationOnce((url: string, init: RequestInit) => attendreRéponse(url, init, 34_000))
      .mockImplementationOnce(attendreRéponse));
    const { unmount } = render(<Indicateur />);
    await avancer(12_000);

    const lecture = apiFetch(`${API_BASE}/api/config/stats`).then(
      (resultat) => resultat.status,
      (erreur: unknown) => erreur,
    );
    const courte = apiFetch(`${API_BASE}/api/config/stats`, { timeoutMs: 2_000 }).catch((erreur: unknown) => erreur);
    await avancer(2_000);
    expect(await courte).toMatchObject({ name: 'TimeoutError' });
    await avancer(32_000);
    expect(await lecture).toBe(200);
    unmount();
  });

  it('déclare le moteur indisponible au terme de 45 s, puis reprend dès la sonde suivante', async () => {
    const fetch = vi.fn()
      .mockImplementationOnce(() => new Promise(() => {}))
      .mockResolvedValueOnce(réponse());
    vi.stubGlobal('fetch', fetch);
    render(<Indicateur />);

    await avancer(44_999);
    expect(screen.getByText(moteurLent)).toBeVisible();
    expect(fetch).toHaveBeenCalledTimes(1);
    await avancer(1);
    expect(screen.getByText('Erreur du moteur')).toBeVisible();
    expect(fetch.mock.calls[0][1].signal.aborted).toBe(true);
    await avancer(2_000);
    expect(screen.getByText('Moteur actif')).toBeVisible();
  });

  it('signale toujours les cinq refus rapides et garde la reconnexion active', async () => {
    const fetch = vi.fn()
      .mockImplementation(() => Promise.resolve(réponse(503)));
    vi.stubGlobal('fetch', fetch);
    render(<Indicateur />);

    await avancer(8000);
    expect(screen.getByText('Moteur arrêté')).toBeVisible();
    expect(screen.queryByText(moteurLent)).toBeNull();
    expect(useStatusStore.getState().notifications).toEqual([
      expect.objectContaining({ title: 'Moteur local indisponible', type: 'error' }),
    ]);
    fetch.mockImplementation(() => Promise.resolve(réponse()));
    await avancer(30_000);
    expect(screen.getByText('Moteur actif')).toBeVisible();
  });
});
