import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { FileMetadata, Project } from '../../services/api';

const api = vi.hoisted(() => ({ listProjectFiles: vi.fn(), uploadProjectFile: vi.fn(), deleteFile: vi.fn() }));
vi.mock('../../services/api', async () => ({
  ...await vi.importActual<typeof import('../../services/api')>('../../services/api'),
  ...api,
  listContacts: vi.fn().mockResolvedValue([]),
}));
vi.mock('./ProjectSyncSection', () => ({ ProjectSyncSection: () => null }));
import { ProjectModal } from './ProjectModal';

function attente<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}
const projet = (id: string) => ({ id, name: `Projet ${id}`, status: 'active' }) as Project;
const fichier = (id: string) => ({ id, name: `${id}.pdf`, extension: '.pdf', size: 123, path: `/tmp/${id}.pdf` }) as FileMetadata;
const liste = (id: string) => ({ files: [fichier(id)], total: 1, truncated: false });
const props = { isOpen: true, onClose: vi.fn() };

function attendreTexteVisible(texte: string) {
  // Le contenu peut être monté avant la première image visible du dialogue.
  return waitFor(() => {
    const element = screen.getByText(texte);
    expect(element).toBeVisible();
    return element;
  });
}

describe('B-940 : les fichiers restent attachés au projet affiché', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('ignore la réponse tardive de A après la réponse de B', async () => {
    const a = attente<ReturnType<typeof liste>>();
    const b = attente<ReturnType<typeof liste>>();
    api.listProjectFiles.mockImplementation((id: string) => id === 'A' ? a.promise : b.promise);
    const { rerender } = render(<ProjectModal {...props} project={projet('A')} />);
    rerender(<ProjectModal {...props} project={projet('B')} />);
    await act(async () => b.resolve(liste('fichier-B')));
    expect(screen.getByText('fichier-B.pdf')).toBeInTheDocument();
    await act(async () => a.resolve(liste('fichier-A')));
    expect(screen.queryByText('fichier-A.pdf')).not.toBeInTheDocument();
    expect(screen.getByText('fichier-B.pdf')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Supprimer le fichier fichier-A.pdf' })).toBeNull();
    expect(api.deleteFile).not.toHaveBeenCalled();
  });

  it('retire les fichiers de A dès que B est ouvert, même si B ne répond pas encore', async () => {
    api.listProjectFiles.mockResolvedValueOnce(liste('fichier-A')).mockReturnValue(new Promise(() => {}));
    const { rerender } = render(<ProjectModal {...props} project={projet('A')} />);
    await screen.findByText('fichier-A.pdf');
    rerender(<ProjectModal {...props} project={projet('B')} />);
    expect(screen.queryByText('fichier-A.pdf')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Supprimer le fichier fichier-A.pdf' })).toBeNull();
  });

  it('réinitialise le champ natif pour permettre de choisir le même fichier dans B', async () => {
    api.listProjectFiles.mockResolvedValue(liste('fichier'));
    const { container, rerender } = render(<ProjectModal {...props} project={projet('A')} />);
    await screen.findByText('fichier.pdf');
    const input = container.querySelector<HTMLInputElement>('input[type=file]')!;
    // jsdom ne possède pas de sélecteur natif. La preuve Chromium indépendante
    // utilise une vraie sélection ; ici on vérifie la remise à zéro du champ.
    Object.defineProperty(input, 'value', { configurable: true, writable: true, value: 'C:\\fakepath\\devis.pdf' });
    rerender(<ProjectModal {...props} project={projet('B')} />);
    expect(input.value).toBe('');
  });

  it('ignore une lecture achevée après fermeture puis réouverture du même projet', async () => {
    const ancienne = attente<ReturnType<typeof liste>>();
    api.listProjectFiles.mockReturnValueOnce(ancienne.promise).mockResolvedValue(liste('version-courante'));
    const a = projet('A');
    const { rerender } = render(<ProjectModal {...props} project={a} />);
    rerender(<ProjectModal {...props} isOpen={false} project={a} />);
    rerender(<ProjectModal {...props} project={a} />);
    await screen.findByText('version-courante.pdf');
    await act(async () => ancienne.resolve(liste('version-perimee')));
    expect(screen.queryByText('version-perimee.pdf')).not.toBeInTheDocument();
    expect(screen.getByText('version-courante.pdf')).toBeInTheDocument();
  });

  it('un upload commencé dans A ne recharge pas ses fichiers dans B à sa fin', async () => {
    const upload = attente<void>();
    api.uploadProjectFile.mockReturnValue(upload.promise);
    api.listProjectFiles.mockImplementation((id: string) => Promise.resolve(liste(`fichier-${id}`)));
    const { container, rerender } = render(<ProjectModal {...props} project={projet('A')} />);
    await screen.findByText('fichier-A.pdf');
    fireEvent.change(container.querySelector('input[type=file]')!, { target: { files: [new File(['test'], 'ajout.pdf')] } });
    expect(api.uploadProjectFile).toHaveBeenCalledWith(expect.any(File), 'A');
    rerender(<ProjectModal {...props} project={projet('B')} />);
    await screen.findByText('fichier-B.pdf');
    await act(async () => upload.resolve());
    expect(api.listProjectFiles.mock.calls.map(([id]) => id)).toEqual(['A', 'B']);
    expect(screen.getByText('fichier-B.pdf')).toBeInTheDocument();
    expect(screen.queryByText('fichier-A.pdf')).not.toBeInTheDocument();
  });
});

describe('n-B-030 : reprendre la lecture des fichiers d’un projet', () => {
  beforeEach(() => {
    api.listProjectFiles.mockReset();
    api.uploadProjectFile.mockReset();
  });

  it('signale la panne à l’ouverture et recharge la pièce depuis la même fiche', async () => {
    const relecture = attente<ReturnType<typeof liste>>();
    api.listProjectFiles.mockRejectedValueOnce(new Error('Panne de test')).mockReturnValueOnce(relecture.promise);
    render(<ProjectModal {...props} project={projet('A')} />);

    const alerte = await attendreTexteVisible('Impossible de charger les fichiers du projet.');
    fireEvent.click(within(alerte.closest<HTMLElement>('[role="alert"]')!).getByRole('button', { name: 'Réessayer' }));
    expect(screen.getByText('Chargement des fichiers du projet…')).toBeVisible();
    expect(api.listProjectFiles.mock.calls).toEqual([['A'], ['A']]);

    await act(async () => relecture.resolve(liste('pièce-retrouvée')));
    expect(screen.getByText('pièce-retrouvée.pdf')).toBeVisible();
    expect(screen.queryByText('Impossible de charger les fichiers du projet.')).toBeNull();
  });

  it('garde la pièce connue si le rafraîchissement échoue après un import', async () => {
    api.listProjectFiles.mockResolvedValueOnce(liste('pièce-connue'))
      .mockRejectedValueOnce(new Error('Panne après import'))
      .mockResolvedValueOnce(liste('pièce-importée'));
    api.uploadProjectFile.mockResolvedValue(undefined);
    const { container } = render(<ProjectModal {...props} project={projet('A')} />);
    await screen.findByText('pièce-connue.pdf');

    fireEvent.change(container.querySelector('input[type=file]')!, {
      target: { files: [new File(['test'], 'pièce-importée.pdf')] },
    });

    const alerte = await attendreTexteVisible('Impossible de charger les fichiers du projet.');
    expect(screen.getByText('pièce-connue.pdf')).toBeVisible();
    fireEvent.click(within(alerte.closest<HTMLElement>('[role="alert"]')!).getByRole('button', { name: 'Réessayer' }));
    await attendreTexteVisible('pièce-importée.pdf');
  });

  it('ignore un échec reçu après l’ouverture d’un autre projet', async () => {
    let rejeter!: (raison: Error) => void;
    const ancienne = new Promise<never>((_, reject) => { rejeter = reject; });
    api.listProjectFiles.mockReturnValueOnce(ancienne).mockResolvedValueOnce(liste('pièce-du-projet-B'));
    const { rerender } = render(<ProjectModal {...props} project={projet('A')} />);
    rerender(<ProjectModal {...props} project={projet('B')} />);
    await attendreTexteVisible('pièce-du-projet-B.pdf');

    await act(async () => rejeter(new Error('Ancienne panne')));
    expect(screen.queryByText('Impossible de charger les fichiers du projet.')).toBeNull();
    expect(screen.getByText('pièce-du-projet-B.pdf')).toBeVisible();
  });
});

describe('n-B-031 : relire les fichiers après un import en échec', () => {
  beforeEach(() => {
    api.listProjectFiles.mockReset();
    api.uploadProjectFile.mockReset();
  });

  it('affiche la pièce acceptée avant le refus de la suivante et conserve le message du refus', async () => {
    api.listProjectFiles.mockResolvedValueOnce(liste('pièce-connue')).mockResolvedValueOnce({
      files: [fichier('pièce-connue'), fichier('pièce-acceptée')],
      total: 2,
      truncated: false,
    });
    api.uploadProjectFile.mockResolvedValueOnce(fichier('pièce-acceptée'))
      .mockRejectedValueOnce(new Error('La deuxième pièce est indisponible.'));
    const { container } = render(<ProjectModal {...props} project={projet('A')} />);
    await screen.findByText('pièce-connue.pdf');
    const pièces = ['pièce-acceptée.pdf', 'pièce-refusée.pdf', 'pièce-suivante.pdf']
      .map((nom) => new File(['test'], nom));

    fireEvent.change(container.querySelector('input[type=file]')!, { target: { files: pièces } });

    await attendreTexteVisible('La deuxième pièce est indisponible.');
    await attendreTexteVisible('pièce-acceptée.pdf');
    expect(screen.getByText('pièce-connue.pdf')).toBeVisible();
    expect(screen.queryByText('pièce-refusée.pdf')).toBeNull();
    expect(api.uploadProjectFile.mock.calls).toEqual([[pièces[0], 'A'], [pièces[1], 'A']]);
    expect(api.listProjectFiles.mock.calls).toEqual([['A'], ['A']]);
  });

  it('relit la liste même si la réponse du seul import a été perdue après son enregistrement', async () => {
    api.listProjectFiles.mockResolvedValueOnce({ files: [], total: 0, truncated: false })
      .mockResolvedValueOnce(liste('pièce-enregistrée'));
    api.uploadProjectFile.mockRejectedValueOnce(new Error('La réponse de l’import est indisponible.'));
    const { container } = render(<ProjectModal {...props} project={projet('A')} />);
    await act(async () => {});

    fireEvent.change(container.querySelector('input[type=file]')!, {
      target: { files: [new File(['test'], 'pièce-enregistrée.pdf')] },
    });

    await attendreTexteVisible('La réponse de l’import est indisponible.');
    await attendreTexteVisible('pièce-enregistrée.pdf');
    expect(api.uploadProjectFile).toHaveBeenCalledTimes(1);
  });
});
