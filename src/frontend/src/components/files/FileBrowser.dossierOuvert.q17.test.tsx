/**
 * Point 17 quinquies (0.91) : « crée un dossier TEST THERESE dans ce
 * répertoire », volet Fichiers ouvert sur /Users/synoptia. Le dossier du
 * volet restait dans l'état local de FileBrowser : le chat ne pouvait pas
 * le transmettre au modèle. Le volet publie le dossier qu'il a pu lire, et
 * la requête du chat le porte dans `repertoire_ouvert`.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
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

function lectureDifferee() {
  type Entree = { name: string; isDirectory: boolean };
  let resolve!: (entrees: Entree[]) => void;
  let reject!: (erreur: Error) => void;
  const promise = new Promise<Entree[]>((resoudre, rejeter) => {
    resolve = resoudre;
    reject = rejeter;
  });
  return { promise, resolve, reject };
}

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

  it.each(['aboutit', 'échoue'])('garde le dossier affiché quand une lecture précédente %s en retard', async (issue) => {
    const ancienneLecture = lectureDifferee();
    mocks.getWorkingDirectory.mockResolvedValue({ path: '/profil/Devis', exists: true });
    mocks.readDir.mockResolvedValueOnce([{ name: 'devis.txt', isDirectory: false }]);
    render(<FileBrowser />);

    expect(await screen.findByText('devis.txt')).toBeInTheDocument();
    mocks.readDir.mockReturnValueOnce(ancienneLecture.promise);
    fireEvent.click(screen.getByRole('button', { name: 'Actualiser' }));
    expect(mocks.readDir).toHaveBeenLastCalledWith('/profil/Devis');

    mocks.readDir.mockResolvedValueOnce([{ name: 'factures.txt', isDirectory: false }]);
    fireEvent.click(screen.getByRole('button', { name: 'Remonter' }));
    expect(await screen.findByText('factures.txt')).toBeInTheDocument();

    await act(async () => {
      if (issue === 'aboutit') ancienneLecture.resolve([{ name: 'devis.txt', isDirectory: false }]);
      else ancienneLecture.reject(new Error('Lecture interrompue'));
    });
    expect(screen.getByText('factures.txt')).toBeInTheDocument();
    expect(screen.queryByText('devis.txt')).toBeNull();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(champsDuVoletFichiers()).toEqual({ repertoire_ouvert: '/profil' });
  });

  it('un volet fermé ignore une lecture encore en cours', async () => {
    const lecture = lectureDifferee();
    mocks.readDir.mockReturnValueOnce(lecture.promise);
    const { unmount } = render(<FileBrowser />);
    await waitFor(() => expect(mocks.readDir).toHaveBeenCalled());

    unmount();
    await act(async () => lecture.resolve([]));
    expect(champsDuVoletFichiers()).toEqual({});
  });
});
