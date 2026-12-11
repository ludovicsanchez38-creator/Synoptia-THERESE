import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { FileBrowser } from './FileBrowser';

const mocks = vi.hoisted(() => ({
  getWorkingDirectory: vi.fn(),
  indexFile: vi.fn(),
  listFiles: vi.fn(),
  open: vi.fn(),
  readDir: vi.fn(),
  stat: vi.fn(),
}));

vi.mock('../../services/api', () => ({
  getWorkingDirectory: mocks.getWorkingDirectory,
  indexFile: mocks.indexFile,
  listFiles: mocks.listFiles,
}));

vi.mock('@tauri-apps/plugin-fs', () => ({
  readDir: mocks.readDir,
  stat: mocks.stat,
}));

vi.mock('@tauri-apps/api/path', () => ({
  homeDir: vi.fn().mockResolvedValue('/Users/ludo'),
  resolve: vi.fn(async (...parts: string[]) => parts.join('/')),
}));

vi.mock('@tauri-apps/plugin-dialog', () => ({ open: mocks.open }));

vi.mock('../../lib/utils', async () => {
  const actual = await vi.importActual<typeof import('../../lib/utils')>('../../lib/utils');
  return { ...actual, isTauri: () => true };
});

const dossierConfigure = '/Volumes/Clients/Synoptia';

const metadata = {
  id: 'file-319',
  path: `${dossierConfigure}/brief.md`,
  name: 'brief.md',
  extension: '.md',
  size: 42,
  mime_type: 'text/markdown',
  chunk_count: 3,
  indexed_at: '2026-09-04T08:00:00Z',
  created_at: '2026-09-04T08:00:00Z',
};

beforeEach(() => {
  vi.clearAllMocks();
  mocks.getWorkingDirectory.mockResolvedValue({ path: dossierConfigure, exists: true });
  mocks.listFiles.mockResolvedValue([]);
  mocks.stat.mockResolvedValue({ size: 42 });
});

describe('B-318 : dossier configuré hors du home', () => {
  it('ne revient pas silencieusement au home et propose de renouveler l’autorisation', async () => {
    mocks.readDir.mockRejectedValueOnce(new Error('forbidden path'));

    render(<FileBrowser />);

    expect(await screen.findByRole('alert')).toHaveTextContent(dossierConfigure);
    expect(screen.getByRole('button', { name: 'Autoriser ce dossier' })).toBeInTheDocument();
    expect(mocks.readDir).toHaveBeenCalledTimes(1);
    expect(mocks.readDir).not.toHaveBeenCalledWith('/Users/ludo');
  });

  it.each([
    ['Dossier vide', ''],
    ['Aucun résultat', 'brief'],
  ])('n’affiche pas « %s » quand la lecture est refusée', async (etatVide, filtre) => {
    mocks.readDir.mockRejectedValueOnce(new Error('forbidden path'));
    render(<FileBrowser />);

    await screen.findByRole('alert');
    fireEvent.change(screen.getByRole('textbox', { name: 'Filtrer les fichiers' }), { target: { value: filtre } });

    expect(screen.queryByText(etatVide)).not.toBeInTheDocument();
    expect(screen.queryByText(/^0 élément/)).not.toBeInTheDocument();
  });

  it('relit le dossier après sa sélection explicite', async () => {
    mocks.readDir
      .mockRejectedValueOnce(new Error('scope lost'))
      .mockResolvedValueOnce([{ name: 'brief.md', isDirectory: false }]);
    mocks.open.mockResolvedValue(dossierConfigure);

    render(<FileBrowser />);

    fireEvent.click(await screen.findByRole('button', { name: 'Autoriser ce dossier' }));

    expect(await screen.findByText('brief.md')).toBeInTheDocument();
    expect(screen.getByText('1 élément')).toBeInTheDocument();
    expect(mocks.open).toHaveBeenCalledWith(expect.objectContaining({
      directory: true,
      defaultPath: dossierConfigure,
    }));
    expect(mocks.readDir).toHaveBeenLastCalledWith(dossierConfigure);
  });
});

describe('B-319 : retour visible de l’indexation', () => {
  beforeEach(() => {
    mocks.readDir.mockResolvedValue([{ name: 'brief.md', isDirectory: false }]);
  });

  it.each([0, 1])('garde chaque fichier en cours quand l’indexation %i finit la première', async (premierTermine) => {
    const fichiers = [metadata, { ...metadata, id: 'file-320', name: 'devis.txt', path: `${dossierConfigure}/devis.txt` }];
    mocks.readDir.mockResolvedValue(fichiers.map(({ name }) => ({ name, isDirectory: false })));
    const terminer: ((fichier: typeof metadata) => void)[] = [];
    mocks.indexFile
      .mockImplementationOnce(() => new Promise<typeof metadata>((resolve) => { terminer[0] = resolve; }))
      .mockImplementationOnce(() => new Promise<typeof metadata>((resolve) => { terminer[1] = resolve; }));

    render(<FileBrowser />);

    const boutons = await screen.findAllByRole('button', { name: 'Indexer ce fichier' });
    fireEvent.click(boutons[0]);
    fireEvent.click(boutons[1]);
    expect(mocks.indexFile.mock.calls).toEqual(fichiers.map(({ path }) => [path]));
    expect(boutons[0]).toBeDisabled();
    expect(boutons[1]).toBeDisabled();

    terminer[premierTermine](fichiers[premierTermine]);
    expect(await screen.findByRole('button', { name: 'Réindexer ce fichier' })).toBeEnabled();
    const encoreEnCours = 1 - premierTermine;
    expect(boutons[encoreEnCours]).toBeDisabled();
    fireEvent.click(boutons[encoreEnCours]);
    expect(mocks.indexFile).toHaveBeenCalledTimes(2);

    terminer[encoreEnCours](fichiers[encoreEnCours]);
    await waitFor(() => expect(boutons[encoreEnCours]).toBeEnabled());
    expect(screen.getAllByText('Indexé · 3 fragments')).toHaveLength(2);
  });

  it('affiche l’état persistant déjà connu du serveur', async () => {
    mocks.listFiles.mockResolvedValue([metadata]);

    render(<FileBrowser />);

    expect(await screen.findByText('Indexé · 3 fragments')).toBeInTheDocument();
  });

  it('confirme l’indexation et conserve le nombre de fragments dans la ligne', async () => {
    mocks.indexFile.mockResolvedValue({ ...metadata, chunk_count: 4 });

    render(<FileBrowser />);

    fireEvent.click(await screen.findByTitle('Indexer ce fichier'));

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('brief.md');
      expect(screen.getByRole('status')).toHaveTextContent('4 fragments');
    });
    expect(screen.getByText('Indexé · 4 fragments')).toBeInTheDocument();
    expect(screen.getByTitle('Réindexer ce fichier')).toBeInTheDocument();
  });

  it('garde le refus de lecture associé au dossier quand une indexation précédente échoue', async () => {
    let refuserIndexation!: (erreur: Error) => void;
    mocks.indexFile.mockReturnValueOnce(new Promise((_, reject) => {
      refuserIndexation = reject;
    }));
    const dossierInaccessible = '/Volumes/Clients/Archives';
    let archivesAutorisees = false;
    mocks.open.mockResolvedValueOnce(dossierInaccessible);
    mocks.readDir.mockImplementation(async (dossier: string) => {
      if (dossier === dossierInaccessible && !archivesAutorisees) throw new Error('scope lost');
      return [{ name: dossier === dossierInaccessible ? 'devis.txt' : 'brief.md', isDirectory: false }];
    });

    render(<FileBrowser />);

    fireEvent.click(await screen.findByRole('button', { name: 'Indexer ce fichier' }));
    fireEvent.click(screen.getByRole('button', { name: 'Ouvrir un dossier' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(dossierInaccessible);

    refuserIndexation(new Error('indexation indisponible'));
    expect(await screen.findByText(/index.*brief\.md/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Autoriser ce dossier' }).closest('[role="alert"]'))
      .toHaveTextContent(dossierInaccessible);

    mocks.open.mockImplementationOnce(async () => {
      archivesAutorisees = true;
      return dossierInaccessible;
    });
    fireEvent.click(screen.getByRole('button', { name: 'Autoriser ce dossier' }));
    expect(await screen.findByRole('button', { name: 'Choisir le fichier devis.txt' })).toBeInTheDocument();
  });
});

it('retrouve un nom accentué quelle que soit la casse ou la présence de l’accent', async () => {
  mocks.readDir.mockResolvedValue([
    { name: 'Épure.txt', isDirectory: false },
    { name: 'Ambre.txt', isDirectory: false },
  ]);
  render(<FileBrowser />);
  expect(await screen.findByText('Épure.txt')).toBeInTheDocument();

  const filtre = screen.getByRole('textbox', { name: 'Filtrer les fichiers' });
  for (const saisie of ['Épure', 'epure', 'EPURE']) {
    fireEvent.change(filtre, { target: { value: saisie } });
    expect(screen.getByText('Épure.txt')).toBeInTheDocument();
    expect(screen.queryByText('Ambre.txt')).not.toBeInTheDocument();
  }

  fireEvent.change(filtre, { target: { value: '' } });
  expect(screen.getByText('Épure.txt')).toBeInTheDocument();
  expect(screen.getByText('Ambre.txt')).toBeInTheDocument();
});
