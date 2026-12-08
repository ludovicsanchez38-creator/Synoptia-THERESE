/**
 * THÉRÈSE 0.90.2 - export de conversation sans dossier Documents déclaré.
 *
 * Campagne sur le paquet Linux du 08/12 (Karim) : sur un compte sans
 * `user-dirs`, `documentDir()` échoue ; l'export affichait « a échoué »
 * alors que le fichier était prêt et que la fenêtre d'enregistrement
 * suffisait. Repli : dossier personnel, puis nom seul.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mockApiFetch = vi.fn();
const mockRequest = vi.fn();
const { save, writeFile, documentDir, homeDir } = vi.hoisted(() => ({
  save: vi.fn(), writeFile: vi.fn(), documentDir: vi.fn(), homeDir: vi.fn(),
}));

vi.mock('@tauri-apps/api/path', () => ({
  documentDir,
  homeDir,
  join: async (...segments: string[]) => segments.join('/'),
}));
vi.mock('@tauri-apps/plugin-dialog', () => ({ save }));
vi.mock('@tauri-apps/plugin-fs', () => ({ writeFile }));
vi.mock('./core', async () => {
  const actual = await vi.importActual<typeof import('./core')>('./core');
  return {
    ...actual,
    API_BASE: 'http://127.0.0.1:17293',
    apiFetch: (...args: unknown[]) => mockApiFetch(...args),
    request: (...args: unknown[]) => mockRequest(...args),
  };
});

import { exportConversation } from './chat';

const FILTRES = [{ name: 'Markdown', extensions: ['md'] }];

describe('exportConversation sans dossier Documents', () => {
  const octets = new Uint8Array([0x23, 0x20]);

  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal('__TAURI_INTERNALS__', {});
    mockRequest.mockResolvedValue({ file_name: 'Suivi.md', download_url: '/api/skills/download/12345678' });
    mockApiFetch.mockResolvedValue({ ok: true, arrayBuffer: async () => octets.buffer });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('propose le dossier personnel quand Documents est introuvable', async () => {
    documentDir.mockRejectedValueOnce(new Error('unknown path'));
    homeDir.mockResolvedValueOnce('/profil');
    save.mockResolvedValueOnce('/profil/Suivi.md');

    await exportConversation('conv-1', 'md');

    expect(save).toHaveBeenCalledWith({ defaultPath: '/profil/Suivi.md', filters: FILTRES });
    expect(writeFile).toHaveBeenCalledExactlyOnceWith('/profil/Suivi.md', octets);
  });

  it('ouvre quand même la fenêtre, avec le nom seul, si aucun dossier ne répond', async () => {
    documentDir.mockRejectedValueOnce(new Error('unknown path'));
    homeDir.mockRejectedValueOnce(new Error('unknown path'));
    save.mockResolvedValueOnce('/ailleurs/Suivi.md');

    await exportConversation('conv-1', 'md');

    expect(save).toHaveBeenCalledWith({ defaultPath: 'Suivi.md', filters: FILTRES });
    expect(writeFile).toHaveBeenCalledExactlyOnceWith('/ailleurs/Suivi.md', octets);
  });

  it('garde Documents quand il existe', async () => {
    documentDir.mockResolvedValueOnce('/profil/Documents');
    save.mockResolvedValueOnce(null);

    await exportConversation('conv-1', 'md');

    expect(save).toHaveBeenCalledWith({ defaultPath: '/profil/Documents/Suivi.md', filters: FILTRES });
    expect(homeDir).not.toHaveBeenCalled();
  });
});
