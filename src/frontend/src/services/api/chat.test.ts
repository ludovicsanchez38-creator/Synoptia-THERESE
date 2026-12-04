/**
 * THÉRÈSE v2 - Tests services/api/chat.ts (revue finale, 07/07/2026)
 *
 * Verrouille le fix jumeau du finding bloquant 2 de la revue de branche
 * `feat/atelier-documentaire` : `exportConversation` doit fetcher une URL
 * ABSOLUE (`API_BASE` + `download_url`), pas le chemin relatif renvoyé par
 * le backend. Même bug que `documents.ts::downloadExportedDocument`
 * (`apiFetch` ne préfixe jamais, pas de proxy Vite).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mockApiFetch = vi.fn();
const mockRequest = vi.fn();
const { save, writeFile } = vi.hoisted(() => ({ save: vi.fn(), writeFile: vi.fn() }));

vi.mock('@tauri-apps/api/path', () => ({
  documentDir: async () => '/profil/Documents',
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

describe('exportConversation', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('fetche une URL ABSOLUE (API_BASE + download_url), pas le chemin relatif seul', async () => {
    mockRequest.mockResolvedValueOnce({
      success: true,
      format: 'md',
      file_name: 'conversation.md',
      download_url: '/api/skills/download/xyz789',
    });
    const blob = new Blob(['# Export conversation'], { type: 'text/markdown' });
    mockApiFetch.mockResolvedValueOnce({ ok: true, blob: () => Promise.resolve(blob) });

    const createObjectURLSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:conv');
    const revokeObjectURLSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);

    await exportConversation('conv-1', 'md');

    expect(mockApiFetch).toHaveBeenCalledWith(
      'http://127.0.0.1:17293/api/skills/download/xyz789'
    );

    clickSpy.mockRestore();
    revokeObjectURLSpy.mockRestore();
    createObjectURLSpy.mockRestore();
  });

  it.each(['md', 'docx'] as const)('enregistre le fichier %s natif à la destination choisie', async (format) => {
    vi.stubGlobal('__TAURI_INTERNALS__', {});
    mockRequest.mockResolvedValueOnce({
      file_name: `Suivi général_12345678.${format}`,
      download_url: '/api/skills/download/12345678',
    });
    const octets = new Uint8Array([0x50, 0x4b, 0xff]);
    mockApiFetch.mockResolvedValueOnce({ ok: true, arrayBuffer: async () => octets.buffer });
    save.mockResolvedValueOnce(`/profil/Documents/Copie.${format}`);

    await exportConversation('conv-1', format);

    expect(save).toHaveBeenCalledWith({
      defaultPath: `/profil/Documents/Suivi général_12345678.${format}`,
      filters: [{ name: format === 'md' ? 'Markdown' : 'Document Word', extensions: [format] }],
    });
    expect(writeFile).toHaveBeenCalledExactlyOnceWith(`/profil/Documents/Copie.${format}`, octets);
  });

  it('ne copie aucun fichier quand la boîte native est annulée', async () => {
    vi.stubGlobal('__TAURI_INTERNALS__', {});
    mockRequest.mockResolvedValueOnce({ file_name: 'Suivi.md', download_url: '/api/skills/download/12345678' });
    const arrayBuffer = vi.fn();
    mockApiFetch.mockResolvedValueOnce({ ok: true, arrayBuffer });
    save.mockResolvedValueOnce(null);

    await exportConversation('conv-1', 'md');

    expect(arrayBuffer).not.toHaveBeenCalled();
    expect(writeFile).not.toHaveBeenCalled();
  });
});
