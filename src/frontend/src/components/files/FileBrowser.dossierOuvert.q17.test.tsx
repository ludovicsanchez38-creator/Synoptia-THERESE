/**
 * Point 17 quinquies (0.91) : « crée un dossier TEST THERESE dans ce
 * répertoire », volet Fichiers ouvert sur /Users/synoptia. Le dossier du
 * volet restait dans l'état local de FileBrowser : le chat ne pouvait pas
 * le transmettre au modèle. Le volet publie le dossier qu'il a pu lire, et
 * la requête du chat le porte dans `repertoire_ouvert`.
 */
import { render, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { champsDuVoletFichiers, useVoletFichiersStore } from '../../stores/voletFichiersStore';
import { FileBrowser } from './FileBrowser';

const mocks = vi.hoisted(() => ({
  getWorkingDirectory: vi.fn(),
  listFiles: vi.fn(),
  readDir: vi.fn(),
}));

vi.mock('../../services/api', () => ({
  getWorkingDirectory: mocks.getWorkingDirectory,
  indexFile: vi.fn(),
  listFiles: mocks.listFiles,
}));
vi.mock('@tauri-apps/plugin-fs', () => ({ readDir: mocks.readDir, stat: vi.fn().mockResolvedValue({ size: 1 }) }));
vi.mock('@tauri-apps/api/path', () => ({
  homeDir: vi.fn().mockResolvedValue('/Users/synoptia'),
  resolve: vi.fn(async (...parts: string[]) => parts.join('/')),
}));
vi.mock('@tauri-apps/plugin-dialog', () => ({ open: vi.fn() }));
vi.mock('../../lib/utils', async () => {
  const actual = await vi.importActual<typeof import('../../lib/utils')>('../../lib/utils');
  return { ...actual, isTauri: () => true };
});

beforeEach(() => {
  vi.clearAllMocks();
  useVoletFichiersStore.setState({ dossierOuvert: null });
  mocks.getWorkingDirectory.mockResolvedValue(null);
  mocks.listFiles.mockResolvedValue([]);
});

describe('17 quinquies : le dossier du volet suit la demande du chat', () => {
  it('le volet publie le dossier qu’il a pu lire, la requête le porte', async () => {
    mocks.readDir.mockResolvedValue([{ name: 'Documents', isDirectory: true }]);
    render(<FileBrowser />);

    await waitFor(() => expect(useVoletFichiersStore.getState().dossierOuvert).toBe('/Users/synoptia'));
    expect(champsDuVoletFichiers()).toEqual({ repertoire_ouvert: '/Users/synoptia' });
  });

  it('un dossier illisible n’est pas publié', async () => {
    mocks.readDir.mockRejectedValue(new Error('forbidden path'));
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    render(<FileBrowser />);

    await waitFor(() => expect(mocks.readDir).toHaveBeenCalled());
    expect(useVoletFichiersStore.getState().dossierOuvert).toBeNull();
    expect(champsDuVoletFichiers()).toEqual({});
  });

  it('le volet fermé ne désigne plus aucun dossier', async () => {
    mocks.readDir.mockResolvedValue([]);
    const { unmount } = render(<FileBrowser />);
    await waitFor(() => expect(useVoletFichiersStore.getState().dossierOuvert).toBe('/Users/synoptia'));

    unmount();
    expect(useVoletFichiersStore.getState().dossierOuvert).toBeNull();
  });
});
