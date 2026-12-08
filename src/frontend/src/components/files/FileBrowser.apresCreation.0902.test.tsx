/**
 * 0.90.2 (persona Hélène, paquet du 08/12, défaut 2) : volet Fichiers ouvert
 * sur « Chantier Martin », « Crée un dossier ici », nom « Photos », « Créer ».
 * Le dossier existait sur le disque et le fil disait « créé et vérifié », mais
 * le volet affichait encore « Dossier vide », « 0 élément ». Le volet liste
 * bien les sous-dossiers ; personne ne lui disait de relire son dossier après
 * le oui de la carte.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { useVoletFichiersStore } from '../../stores/voletFichiersStore';
import { ToolConfirmationCard } from '../chat/ToolConfirmationCard';
import { FileBrowser } from './FileBrowser';

const mocks = vi.hoisted(() => ({
  getWorkingDirectory: vi.fn(),
  listFiles: vi.fn(),
  readDir: vi.fn(),
  confirmTool: vi.fn(),
}));

vi.mock('../../services/api', () => ({
  getWorkingDirectory: mocks.getWorkingDirectory,
  indexFile: vi.fn(),
  listFiles: mocks.listFiles,
}));
vi.mock('../../services/api/chat', () => ({ confirmTool: mocks.confirmTool }));
vi.mock('@tauri-apps/plugin-fs', () => ({ readDir: mocks.readDir, stat: vi.fn().mockResolvedValue({ size: 1 }) }));
vi.mock('@tauri-apps/api/path', () => ({
  homeDir: vi.fn().mockResolvedValue('/h'),
  resolve: vi.fn(async (...parts: string[]) => parts.join('/')),
  desktopDir: async () => '/h/Desktop',
  documentDir: async () => '/h/Documents',
  dirname: async () => '/h',
}));
vi.mock('@tauri-apps/plugin-dialog', () => ({ open: vi.fn() }));
vi.mock('../../lib/utils', async () => {
  const actual = await vi.importActual<typeof import('../../lib/utils')>('../../lib/utils');
  return { ...actual, isTauri: () => true };
});

const CHANTIER = '/h/Desktop/Chantier Martin';

beforeEach(() => {
  vi.clearAllMocks();
  useVoletFichiersStore.setState({ dossierOuvert: null });
  useChatStore.setState({ currentConversationId: 'fil-test' });
  useToolConfirmationStore.setState({ pending: [], hauteurCalque: 0 });
  mocks.getWorkingDirectory.mockResolvedValue({ path: CHANTIER, exists: true });
  mocks.listFiles.mockResolvedValue([]);
});

describe('0.90.2 : le volet Fichiers montre le dossier créé depuis le fil', () => {
  it('un dossier qui contient un sous-dossier ne se dit jamais vide', async () => {
    mocks.readDir.mockResolvedValue([{ name: 'Photos', isDirectory: true }]);
    render(<FileBrowser />);

    expect(await screen.findByText('Photos')).toBeInTheDocument();
    expect(screen.queryByText('Dossier vide')).toBeNull();
    expect(screen.getByText(/^1\s+élément/)).toBeInTheDocument();
  });

  it('après le oui à « Créer », le volet ouvert relit son dossier sans geste', async () => {
    mocks.readDir.mockResolvedValue([]);
    const volet = within(render(<FileBrowser />).container);
    expect(await volet.findByText('Dossier vide')).toBeInTheDocument();

    // Le disque contient désormais « Photos » ; le moteur l'a créé et vérifié.
    mocks.readDir.mockResolvedValue([{ name: 'Photos', isDirectory: true }]);
    mocks.confirmTool.mockResolvedValueOnce({
      status: 'executed', tool_name: 'creer_dossier_local', message_id: 'm1',
      result: 'Dossier « Photos » créé et vérifié sur le disque.',
      dossier_cree: `${CHANTIER}/Photos`,
    });
    useChatStore.setState({ addMessage: vi.fn() } as never);
    useToolConfirmationStore.getState().add({
      confirmation_id: 'creer', conversationId: 'fil-test', tool_name: 'creer_dossier_local',
      arguments: { chemin: `${CHANTIER}/Photos`, nom: 'Photos' },
    });
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: /Créer/ }));

    await waitFor(() => expect(volet.getByText('Photos')).toBeInTheDocument());
    expect(volet.queryByText('Dossier vide')).toBeNull();
    expect(volet.getByText(/^1\s+élément/)).toBeInTheDocument();
    await waitFor(() => expect(mocks.readDir).toHaveBeenLastCalledWith(CHANTIER));
  });

  it('un refus de création ne relit pas le volet', async () => {
    mocks.readDir.mockResolvedValue([]);
    render(<FileBrowser />);
    expect(await screen.findByText('Dossier vide')).toBeInTheDocument();
    const lectures = mocks.readDir.mock.calls.length;

    mocks.confirmTool.mockResolvedValueOnce({
      status: 'refused', tool_name: 'creer_dossier_local',
      result: 'La création a été refusée. Vérifie que le dossier est toujours accessible en écriture.',
    });
    useChatStore.setState({ addMessage: vi.fn() } as never);
    useToolConfirmationStore.getState().add({
      confirmation_id: 'creer', conversationId: 'fil-test', tool_name: 'creer_dossier_local',
      arguments: { chemin: `${CHANTIER}/Photos`, nom: 'Photos' },
    });
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: /Créer/ }));

    await waitFor(() => expect(useToolConfirmationStore.getState().pending).toHaveLength(0));
    expect(mocks.readDir.mock.calls.length).toBe(lectures);
  });
});
