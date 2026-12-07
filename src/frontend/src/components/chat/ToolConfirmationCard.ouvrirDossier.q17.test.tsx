/**
 * Point 17 quinquies (0.91), oui de Ludo (carte val-2026-12-07-14, q4) : le
 * dossier du volet devient le dossier de travail, sur confirmation. La carte
 * dit « Ouvrir ce dossier à THÉRÈSE ? », montre le chemin et le dossier à
 * créer ; le non laisse une phrase dans le fil.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));
import { confirmTool } from '../../services/api/chat';

vi.mock('@tauri-apps/api/path', () => ({
  desktopDir: async () => '/essai/Bureau', documentDir: async () => '/essai/Documents', dirname: vi.fn(),
}));
vi.mock('@tauri-apps/plugin-dialog', () => ({ open: vi.fn() }));

const CHEMIN = '/Users/synoptia/Projets';

function poserLaCarte(nom?: string) {
  useToolConfirmationStore.getState().add({
    confirmation_id: 'ouvrir', conversationId: 'fil-test', tool_name: 'ouvrir_dossier_volet',
    arguments: nom ? { chemin: CHEMIN, nom } : { chemin: CHEMIN },
  });
}

describe('17 quinquies : ouvrir le dossier du volet à THÉRÈSE', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('la carte se lit en français, chemin et dossier à créer visibles', () => {
    poserLaCarte('TEST THERESE');
    render(<ToolConfirmationCard />);

    expect(screen.getByText('Ouvrir ce dossier à THÉRÈSE ?')).toBeInTheDocument();
    expect(screen.getByText(CHEMIN)).toBeInTheDocument();
    expect(screen.getByText('TEST THERESE')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ouvrir ce dossier' })).toBeInTheDocument();
    expect(screen.queryByText(/ouvrir_dossier_volet/)).toBeNull();
  });

  it('le oui confirme sans sélecteur et laisse le reçu dans le fil', async () => {
    vi.mocked(confirmTool).mockResolvedValue({
      status: 'executed', tool_name: 'ouvrir_dossier_volet',
      result: `${CHEMIN} est maintenant le dossier de travail de THÉRÈSE. Dossier « TEST THERESE » créé et vérifié sur le disque.`,
    } as never);
    const addMessage = vi.spyOn(useChatStore.getState(), 'addMessage');
    poserLaCarte('TEST THERESE');
    render(<ToolConfirmationCard />);

    fireEvent.click(screen.getByRole('button', { name: 'Ouvrir ce dossier' }));

    await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('ouvrir', true, {
      conversation_id: 'fil-test', dossier_choisi: undefined,
    }));
    await waitFor(() => expect(useToolConfirmationStore.getState().pending).toHaveLength(0));
    expect(addMessage).toHaveBeenCalledWith(expect.objectContaining({
      content: expect.stringContaining('créé et vérifié'), gesteLocal: true,
    }), 'fil-test');
  });

  it('le non laisse une phrase dans le fil', async () => {
    vi.mocked(confirmTool).mockResolvedValue({
      status: 'cancelled', tool_name: 'ouvrir_dossier_volet',
      result: 'Rien n’a changé : THÉRÈSE n’a pas accès à ce dossier et aucun dossier n’a été créé.',
    } as never);
    const addMessage = vi.spyOn(useChatStore.getState(), 'addMessage');
    poserLaCarte();
    render(<ToolConfirmationCard />);

    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));

    await waitFor(() => expect(addMessage).toHaveBeenCalledWith(expect.objectContaining({
      role: 'assistant', content: expect.stringContaining('Rien n’a changé'),
    }), 'fil-test'));
    expect(useToolConfirmationStore.getState().pending).toHaveLength(0);
  });
});
