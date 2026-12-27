import { save } from '@tauri-apps/plugin-dialog';
import { writeFile } from '@tauri-apps/plugin-fs';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { enregistrerPieceRecue } from './email';

const { apiFetch, documentDir, join } = vi.hoisted(() => ({
  apiFetch: vi.fn(), documentDir: vi.fn(), join: vi.fn(),
}));
vi.mock('./core', async (original) => ({
  ...await original<typeof import('./core')>(),
  API_BASE: 'http://127.0.0.1:18304',
  apiFetch,
}));
vi.mock('@tauri-apps/api/path', () => ({ documentDir, join }));

const octets = new Uint8Array([0x50, 0x4b, 0x03, 0x04]);
const piece = { id: '2', filename: 'Bon été.pdf', size: octets.length, content_type: 'application/pdf' };
const copier = (signal = new AbortController().signal) => enregistrerPieceRecue('atelier', 'INBOX::42', piece, signal);

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal('__TAURI__', true);
  apiFetch.mockResolvedValue(new Response(octets));
  documentDir.mockResolvedValue('/essai/Documents');
  join.mockImplementation(async (dossier, nom) => dossier + '/' + nom);
});

afterEach(() => vi.unstubAllGlobals());

it('Enregistrer propose Documents et respecte la destination choisie', async () => {
  vi.mocked(save).mockResolvedValueOnce('/autre/Copie.pdf');
  expect(await copier()).toBe(true);
  expect(save).toHaveBeenCalledWith({ defaultPath: '/essai/Documents/Bon été.pdf' });
  expect(writeFile).toHaveBeenCalledExactlyOnceWith('/autre/Copie.pdf', octets);
});

it('sans dossier Documents, conserve le dialogue avec le nom seul', async () => {
  documentDir.mockRejectedValueOnce(new Error('Dossier inconnu'));
  vi.mocked(save).mockResolvedValueOnce(null);
  expect(await copier()).toBe(false);
  expect(save).toHaveBeenCalledWith({ defaultPath: piece.filename });
  expect(writeFile).not.toHaveBeenCalled();
});

it('quitter le compte pendant la recherche du dossier interrompt la copie', async () => {
  const controleur = new AbortController();
  documentDir.mockImplementationOnce(async () => {
    controleur.abort();
    return '/essai/Documents';
  });
  vi.mocked(save).mockResolvedValueOnce('/autre/Copie.pdf');
  expect(await copier(controleur.signal)).toBe(false);
  expect(save).not.toHaveBeenCalled();
  expect(writeFile).not.toHaveBeenCalled();
});
