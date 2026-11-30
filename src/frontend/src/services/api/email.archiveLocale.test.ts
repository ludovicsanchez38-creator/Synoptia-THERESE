import { save } from '@tauri-apps/plugin-dialog';
import { writeFile } from '@tauri-apps/plugin-fs';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { exporterMessage } from './email';

const { apiFetch } = vi.hoisted(() => ({ apiFetch: vi.fn() }));
vi.mock('./core', async (original) => ({
  ...await original<typeof import('./core')>(),
  API_BASE: 'http://127.0.0.1:18501',
  apiFetch,
}));

const nom = 'Courriel-2026-11-30_183000Z.zip';
const octets = new Uint8Array([0x50, 0x4b, 0x03, 0x04]);

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal('__TAURI__', true);
  apiFetch.mockResolvedValue(new Response(octets, { headers: {
    'Content-Type': 'application/zip',
    'Content-Disposition': `attachment; filename="${nom}"`,
  } }));
});

afterEach(() => vi.unstubAllGlobals());

it('enregistre dans le fichier choisi et conserve les octets remis', async () => {
  const destination = `/exemple/${nom}`;
  vi.mocked(save).mockResolvedValueOnce(destination);
  const signal = new AbortController().signal;
  await expect(exporterMessage('compte', '[Travail]/Devis::42', signal)).resolves.toBe('enregistre');
  const [adresse, options] = apiFetch.mock.calls[0];
  const url = new URL(adresse);
  expect(url.pathname).toBe('/api/email/archive');
  expect(url.searchParams.get('account_id')).toBe('compte');
  expect(url.searchParams.get('message_id')).toBe('[Travail]/Devis::42');
  expect(options.signal).toBe(signal);
  expect(save).toHaveBeenCalledWith({ defaultPath: nom });
  expect(writeFile).toHaveBeenCalledWith(destination, octets);
});

it('ignore la destination si la boîte est quittée pendant le dialogue', async () => {
  const controleur = new AbortController();
  vi.mocked(save).mockImplementationOnce(async () => {
    controleur.abort();
    return `/exemple/${nom}`;
  });
  await expect(exporterMessage('compte', '42', controleur.signal)).resolves.toBe('annule');
  expect(writeFile).not.toHaveBeenCalled();
});

it('refuse une réponse qui ne contient pas une archive', async () => {
  apiFetch.mockResolvedValueOnce(Response.json({}));
  await expect(exporterMessage('compte', '42', new AbortController().signal)).rejects.toThrow('copie complète');
  expect(save).not.toHaveBeenCalled();
  expect(writeFile).not.toHaveBeenCalled();
});
