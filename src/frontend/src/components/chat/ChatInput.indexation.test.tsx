/**
 * BUG-155 (27/07/2026) - Indexation d'une pièce jointe : annulation réelle.
 *
 * L'appel était émis sans délai maximal ET sans signal d'annulation : retirer
 * la pièce jointe laissait le traitement tourner côté backend, et rien ne
 * permettait de l'interrompre. Le testeur a fermé THÉRÈSE pour s'en sortir.
 *
 * BUG-158 - L'état d'indexation doit se voir (indicateur animé) et l'échec
 * doit être lisible à l'écran, pas seulement pour les lecteurs d'écran.
 */
import { open } from '@tauri-apps/plugin-dialog';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useStatusStore } from '../../stores/statusStore';
import { ChatInput } from './ChatInput';

const apiMocks = vi.hoisted(() => ({
  getWorkingDirectory: vi.fn(),
  setWorkingDirectory: vi.fn(),
  copyToWorkingDirectory: vi.fn(),
  getLLMConfig: vi.fn(),
  setLLMConfig: vi.fn(),
  streamMessage: vi.fn(),
  streamDeepResearch: vi.fn(),
  indexFile: vi.fn(),
}));

vi.mock('../../services/api/config', () => ({ getWorkingDirectory: apiMocks.getWorkingDirectory, setWorkingDirectory: apiMocks.setWorkingDirectory }));
vi.mock('../../services/api/files', () => ({ copyToWorkingDirectory: apiMocks.copyToWorkingDirectory }));
vi.mock('../../lib/utils', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../lib/utils')>(),
  isTauri: () => true,
}));

const dropMock = vi.hoisted(() => ({ onDrop: null as null | ((files: unknown[]) => Promise<void>) }));

vi.mock('../../services/api', () => ({
  ...apiMocks,
  ApiError: class ApiError extends Error {
    status = 500;
  },
}));
vi.mock('../../hooks/useAutosave', () => ({
  useAutosave: () => ({ saveDraft: vi.fn(), restoreDraft: vi.fn(() => ''), clearDraft: vi.fn(), lastSavedAt: null }),
}));
vi.mock('../../hooks/useFileDrop', () => ({
  useFileDrop: (options: { onDrop: (files: unknown[]) => Promise<void> }) => {
    dropMock.onDrop = options.onDrop;
    return { isDragging: false };
  },
}));
vi.mock('./SlashCommandsMenu', () => ({
  SlashCommandsMenu: () => null,
  detectSlashCommand: () => false,
}));
vi.mock('./ActionChips', () => ({ ActionChips: () => null }));
vi.mock('../files/DropZone', () => ({
  InlineDropZone: () => null,
  FileChip: ({ name, onRemove }: { name: string; onRemove: () => void }) => (
    <span>
      {name}
      <button type="button" onClick={onRemove} aria-label={`Retirer ${name}`}>
        Retirer
      </button>
    </span>
  ),
}));
vi.mock('./VoiceDictationButton', () => ({ VoiceDictationButton: () => null }));

const FICHIER = { path: '/tmp/rapport.pdf', name: 'rapport.pdf', mimeType: 'application/pdf', size: 12_000_000 };

async function joindreFichier() {
  // Ne pas attendre la fin du dépôt : l'indexation peut rester en cours (c'est
  // précisément le cas testé). On laisse seulement React appliquer les états.
  await act(async () => {
    void dropMock.onDrop?.([FICHIER]);
    await Promise.resolve();
    await Promise.resolve();
  });
}

describe('ChatInput - indexation des pièces jointes', () => {
  it('B-1213 : un PDF sans fragment explique la marche à suivre et ne devient jamais prêt', async () => {
    apiMocks.indexFile.mockResolvedValue({ chunk_count: 0 });
    render(<ChatInput />);
    await joindreFichier();
    expect(await screen.findByText(/texte sélectionnable/)).toBeInTheDocument();
    expect(screen.queryByText('Prêt')).toBeNull();
    expect(screen.queryByRole('button', { name: /Réessayer l’indexation/ })).toBeNull();
    expect(screen.getByTestId('index-status-/tmp/rapport.pdf')).toHaveAttribute('role', 'alert');
  });

  beforeEach(() => {
    vi.clearAllMocks();
    dropMock.onDrop = null;
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'ollama',
      model: 'gemma4-tia:latest',
      available_models: ['gemma4-tia:latest'],
      available: true,
    });
    useStatusStore.setState({ connectionState: 'connected' });
    useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  });

  it('indexe la pièce du brouillon provisoirement avec un signal d’annulation', async () => {
    apiMocks.indexFile.mockImplementation(() => new Promise(() => {}));
    render(<ChatInput />);
    await joindreFichier();

    expect(apiMocks.indexFile).toHaveBeenCalledTimes(1);
    expect(apiMocks.indexFile).toHaveBeenCalledWith(
      FICHIER.path, expect.any(AbortSignal), undefined, true,
    );
    const signal = apiMocks.indexFile.mock.calls[0][1] as AbortSignal | undefined;
    expect(signal).toBeInstanceOf(AbortSignal);
    expect(signal?.aborted).toBe(false);
  });

  it('D27 : une pièce prête puis retirée reste provisoire dans un fil enregistré', async () => {
    const id = useChatStore.getState().createConversation();
    useChatStore.setState((state) => ({
      conversations: state.conversations.map((fil) => (
        fil.id === id ? { ...fil, synced: true } : fil
      )),
    }));
    apiMocks.indexFile.mockResolvedValue({ chunk_count: 1 });
    render(<ChatInput />);
    await joindreFichier();

    expect(await screen.findByText('Prêt')).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('Retirer rapport.pdf'));

    expect(screen.queryByText('Prêt')).not.toBeInTheDocument();
    expect(apiMocks.indexFile).toHaveBeenCalledExactlyOnceWith(
      FICHIER.path, expect.any(AbortSignal), undefined, true,
    );
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
  });

  it('retirer la pièce jointe interrompt réellement l’indexation en cours', async () => {
    apiMocks.indexFile.mockImplementation(() => new Promise(() => {}));
    render(<ChatInput />);
    await joindreFichier();

    const signal = apiMocks.indexFile.mock.calls[0][1] as AbortSignal;
    expect(signal.aborted).toBe(false);

    await act(async () => {
      screen.getByLabelText('Retirer rapport.pdf').click();
    });

    expect(signal.aborted).toBe(true);
  });

  it('l’indexation en cours est signalée comme active, pas comme un bouton', async () => {
    apiMocks.indexFile.mockImplementation(() => new Promise(() => {}));
    render(<ChatInput />);
    await joindreFichier();

    const etat = screen.getByTestId('index-status-/tmp/rapport.pdf');
    expect(etat).toHaveTextContent('Indexation');
    expect(etat.querySelector('[data-testid="index-spinner"]')).not.toBeNull();
    expect(etat.tagName).not.toBe('BUTTON');
  });

  it('affiche la cause de l’échec à l’écran, pas seulement aux lecteurs d’écran', async () => {
    apiMocks.indexFile.mockRejectedValue(new Error('Format PDF protégé par mot de passe'));
    render(<ChatInput />);
    await joindreFichier();

    await waitFor(() => {
      expect(screen.getByText(/Format PDF protégé par mot de passe/)).toBeInTheDocument();
    });
    const cause = screen.getByText(/Format PDF protégé par mot de passe/);
    expect(cause.className).not.toContain('sr-only');
  });

  it('une annulation ne s’affiche pas comme un échec d’indexation', async () => {
    let rejeter: ((raison: unknown) => void) | null = null;
    apiMocks.indexFile.mockImplementation(
      () => new Promise((_resolve, reject) => {
        rejeter = reject;
      }),
    );
    render(<ChatInput />);
    await joindreFichier();

    await act(async () => {
      screen.getByLabelText('Retirer rapport.pdf').click();
      rejeter?.(new DOMException('Aborted', 'AbortError'));
      await Promise.resolve();
    });

    expect(screen.queryByText(/Échec/)).toBeNull();
  });
});


it('R1-6 : un refus de périmètre propose une copie confirmée et aucun nouvel essai identique', async () => {
  apiMocks.getLLMConfig.mockResolvedValue({ provider: 'ollama', model: 'local', available_models: ['local'] });
  apiMocks.indexFile.mockRejectedValue(new Error('Ce fichier est hors des dossiers choisis.'));
  render(<ChatInput />);
  await joindreFichier();
  expect(await screen.findByRole('button', { name: /Confirmer la copie dans le dossier de travail/ })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /Réessayer l’indexation/ })).toBeNull();
});


it('R1-6 : ouvre le sélecteur dans le dossier de travail', async () => {
  apiMocks.getWorkingDirectory.mockResolvedValue({ path: '/travail', exists: true });
  vi.mocked(open).mockResolvedValueOnce(null);
  render(<ChatInput />);
  const bouton = screen.getByRole('button', { name: 'Joindre un fichier' });
  await waitFor(() => expect(bouton).toBeEnabled());
  fireEvent.click(bouton);
  await waitFor(() => expect(open).toHaveBeenCalledWith(expect.objectContaining({ defaultPath: '/travail' })));
});

it('R1-6 : confirme la copie puis indexe le nouveau chemin', async () => {
  apiMocks.copyToWorkingDirectory.mockResolvedValue({ path: '/travail/rapport-copie.pdf' });
  apiMocks.indexFile.mockRejectedValueOnce(new Error('Ce fichier est hors des dossiers choisis.')).mockResolvedValueOnce(undefined);
  render(<ChatInput />);
  await joindreFichier();
  expect(apiMocks.copyToWorkingDirectory).not.toHaveBeenCalled();
  fireEvent.click(await screen.findByRole('button', { name: /Confirmer la copie dans le dossier de travail/ }));
  await waitFor(() => expect(apiMocks.copyToWorkingDirectory).toHaveBeenCalledWith('/tmp/rapport.pdf'));
  await waitFor(() => expect(apiMocks.indexFile).toHaveBeenLastCalledWith('/travail/rapport-copie.pdf', expect.any(AbortSignal), undefined, true));
});

describe('Pièce hors du projet sans dossier de travail disponible', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMocks.getWorkingDirectory.mockResolvedValue({ path: null, exists: false });
    apiMocks.indexFile.mockRejectedValueOnce(new Error('Ce fichier est hors des dossiers choisis.'));
    apiMocks.getLLMConfig.mockResolvedValue({ provider: 'ollama', model: 'local', available_models: ['local'] });
    useStatusStore.setState({ connectionState: 'connected' });
    useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  });

  async function choisir() {
    fireEvent.click(await screen.findByRole('button', { name: 'Choisir mon dossier de travail' }));
    await waitFor(() => expect(open).toHaveBeenCalledWith(expect.objectContaining({ directory: true, multiple: false })));
  }

  it('propose le choix ici, puis laisse la copie à confirmer sur le dossier choisi', async () => {
    vi.mocked(open).mockResolvedValueOnce('/atelier');
    apiMocks.setWorkingDirectory.mockImplementationOnce(async () => {
      const dossier = { path: '/atelier', exists: true };
      apiMocks.getWorkingDirectory.mockResolvedValue(dossier);
      return dossier;
    });
    apiMocks.copyToWorkingDirectory.mockResolvedValueOnce({ path: '/atelier/rapport-copie.pdf' });
    apiMocks.indexFile.mockResolvedValueOnce({ chunk_count: 1 });
    render(<ChatInput />);
    await joindreFichier();
    expect(await screen.findByText(/connecteur Fichiers/)).toBeInTheDocument();
    expect(apiMocks.setWorkingDirectory).not.toHaveBeenCalled();
    await choisir();
    expect(await screen.findByText(/\/atelier/)).toBeInTheDocument();
    expect(apiMocks.setWorkingDirectory).toHaveBeenCalledWith('/atelier');
    expect(apiMocks.copyToWorkingDirectory).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole('button', { name: /Confirmer la copie dans le dossier de travail/ }));
    expect(await screen.findByText('Prêt')).toBeInTheDocument();
    expect(apiMocks.copyToWorkingDirectory).toHaveBeenCalledWith('/tmp/rapport.pdf');
    expect(apiMocks.indexFile).toHaveBeenLastCalledWith('/atelier/rapport-copie.pdf', expect.any(AbortSignal), undefined, true);
  });

  it('annuler le choix garde la pièce en attente sans changer de dossier', async () => {
    vi.mocked(open).mockResolvedValueOnce(null);
    render(<ChatInput />);
    await joindreFichier();
    await choisir();
    expect(await screen.findByRole('button', { name: 'Choisir mon dossier de travail' })).toBeEnabled();
    expect(screen.getByText('À confirmer')).toBeInTheDocument();
    expect(apiMocks.setWorkingDirectory).not.toHaveBeenCalled();
    expect(apiMocks.copyToWorkingDirectory).not.toHaveBeenCalled();
  });

  it('un dossier inaccessible ou refusé se remplace sur place et conserve les avertissements', async () => {
    apiMocks.getWorkingDirectory.mockResolvedValue({ path: '/ancien', exists: false });
    vi.mocked(open).mockResolvedValueOnce('/inaccessible').mockResolvedValueOnce('/atelier');
    apiMocks.setWorkingDirectory.mockRejectedValueOnce(new Error('Choisis un dossier dédié.'))
      .mockResolvedValueOnce({ path: '/atelier', exists: true, avertissement_facturation: 'Les PDF de devis peuvent échouer.' });
    render(<ChatInput />);
    await joindreFichier();
    await choisir();
    expect(await screen.findByText('Choisis un dossier dédié.')).toBeInTheDocument();
    await choisir();
    expect(await screen.findByText('Les PDF de devis peuvent échouer.')).toBeInTheDocument();
    expect(screen.queryByText('Choisis un dossier dédié.')).toBeNull();
    expect(apiMocks.copyToWorkingDirectory).not.toHaveBeenCalled();
  });
});

it('un changement de dossier avant le clic demande un nouvel accord sur le bon chemin', async () => {
  vi.clearAllMocks();
  apiMocks.getWorkingDirectory.mockResolvedValueOnce({ path: '/premier', exists: true })
    .mockResolvedValue({ path: '/second', exists: true });
  apiMocks.indexFile.mockRejectedValueOnce(new Error('Ce fichier est hors des dossiers choisis.'));
  render(<ChatInput />);
  await joindreFichier();
  expect(await screen.findByText(/\/premier/)).toBeInTheDocument();
  fireEvent.click(await screen.findByRole('button', { name: /Confirmer la copie dans le dossier de travail/ }));
  expect(await screen.findByText(/\/second/)).toBeInTheDocument();
  expect(apiMocks.copyToWorkingDirectory).not.toHaveBeenCalled();
  expect(screen.getByText('À confirmer')).toBeInTheDocument();
});

it('si le dossier ne peut pas être vérifié, aucune copie ne part à l’aveugle', async () => {
  vi.clearAllMocks();
  apiMocks.getWorkingDirectory.mockRejectedValueOnce(new Error('Lecture indisponible'))
    .mockResolvedValue({ path: '/retrouve', exists: true });
  apiMocks.indexFile.mockRejectedValueOnce(new Error('Ce fichier est hors des dossiers choisis.'));
  render(<ChatInput />);
  await joindreFichier();
  fireEvent.click(await screen.findByRole('button', { name: /Vérifier le dossier de travail/ }));
  expect(await screen.findByText(/\/retrouve/)).toBeInTheDocument();
  expect(apiMocks.copyToWorkingDirectory).not.toHaveBeenCalled();
});
