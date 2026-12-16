import { afterEach, expect, it, vi } from 'vitest';
import { apiFetch } from './core';
import { exporterDebat } from './board';

vi.mock('./core', () => ({ API_BASE: '', apiFetch: vi.fn() }));
const { save, writeFile } = vi.hoisted(() => ({ save: vi.fn(), writeFile: vi.fn() }));
vi.mock('@tauri-apps/plugin-dialog', () => ({ save }));
vi.mock('@tauri-apps/plugin-fs', () => ({ writeFile }));
afterEach(() => {
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

it('n’écrit le Markdown qu’au chemin choisi et conserve les accents', async () => {
  vi.stubGlobal('__TAURI_INTERNALS__', {});
  const texte = '# Débat\nArrêté par le dirigeant.';
  vi.mocked(apiFetch).mockImplementation(async () => new Response(texte));
  save.mockResolvedValueOnce(null).mockResolvedValueOnce('/dossier/atelier.md');
  expect(await exporterDebat('exemple')).toBe('cancelled');
  expect(writeFile).not.toHaveBeenCalled();
  expect(await exporterDebat('exemple')).toBe('desktop_saved');
  expect(apiFetch).toHaveBeenLastCalledWith('/api/board/debats/exemple/markdown');
  expect(writeFile).toHaveBeenCalledOnce();
  const [chemin, octets] = writeFile.mock.calls[0];
  expect(chemin).toBe('/dossier/atelier.md');
  expect(Array.from(octets)).toEqual(Array.from(new TextEncoder().encode(texte)));
  expect(new TextDecoder().decode(octets)).toBe(texte);
});

it('ne télécharge jamais un corps d’erreur comme un débat', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response('Refus', { status: 404 }));
  await expect(exporterDebat('absent')).rejects.toThrow(/exporter/i);
  expect(save).not.toHaveBeenCalled();
  expect(writeFile).not.toHaveBeenCalled();
});

it('propose seulement le fichier de ce débat dans le navigateur et libère son URL', async () => {
  const fichier = new Blob(['# Mon débat'], { type: 'text/markdown' });
  vi.mocked(apiFetch).mockResolvedValueOnce({ ok: true, blob: async () => fichier } as Response);
  const creer = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:debat');
  const liberer = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
  const clic = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    expect(this.download).toBe('debat-exemple.md');
    expect(this.href).toBe('blob:debat');
  });
  try {
    expect(await exporterDebat('exemple')).toBe('browser_download_started');
    expect(creer).toHaveBeenCalledWith(fichier);
    expect(clic).toHaveBeenCalledOnce();
    expect(liberer).toHaveBeenCalledWith('blob:debat');
    expect(document.querySelector('[download]')).toBeNull();
  } finally {
    vi.restoreAllMocks();
  }
});
