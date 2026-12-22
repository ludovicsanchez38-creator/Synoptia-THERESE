import { act, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useStatusStore } from '../../stores/statusStore';
import { ChatInput } from './ChatInput';

const apiMocks = vi.hoisted(() => ({
  getWorkingDirectory: vi.fn(),
  copyToWorkingDirectory: vi.fn(),
  getLLMConfig: vi.fn(),
  setLLMConfig: vi.fn(),
  streamMessage: vi.fn(),
  streamDeepResearch: vi.fn(),
  indexFile: vi.fn(),
}));

vi.mock('../../services/api/config', () => ({ getWorkingDirectory: apiMocks.getWorkingDirectory }));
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

// 0.93, Plateau (passe 4) : une fois un dossier créé sur le Bureau, tout fichier venu d'ailleurs
// s'affichait en « Échec », avec « Ce fichier ne sera pas utilisé », à côté du bouton qui le lit.
it('un fichier hors du dossier de travail se confirme, il n’échoue pas', async () => {
  apiMocks.indexFile.mockRejectedValue(new Error('Ce fichier est hors des dossiers choisis (dossier de travail).'));
  render(<ChatInput />);
  await joindreFichier();
  expect(await screen.findByRole('button', { name: /Confirmer la copie dans le dossier de travail/ })).toBeInTheDocument();
  expect(screen.getByTestId('index-status-/tmp/rapport.pdf')).toHaveTextContent('À confirmer');
  expect(screen.queryByText('Échec')).toBeNull();
  expect(screen.queryByRole('alert')).toBeNull();
  expect(screen.queryByText(/ne sera pas utilisé/)).toBeNull();
  expect(screen.getByText(/l’original ne bouge pas/)).toBeInTheDocument();
});

it('un vrai échec reste un échec', async () => {
  apiMocks.indexFile.mockRejectedValue(new Error('Index corrompu'));
  render(<ChatInput />);
  await joindreFichier();
  expect(await screen.findByText('Échec')).toBeInTheDocument();
  expect(screen.getByText(/ne sera pas utilisé/)).toBeInTheDocument();
});
