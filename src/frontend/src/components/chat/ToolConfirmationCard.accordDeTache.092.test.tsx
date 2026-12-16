/**
 * 0.92 (décision de Ludo du 16/12) : un seul accord au début pour toute la
 * tâche, sur la carte de recherche ; pendant la tâche, le compte des étapes
 * faites (25 au plus) et un bouton d'arrêt. Hors accord, la carte d'avant.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { MessageBubble } from './MessageBubble';
import { PORTEE_DE_L_ACCORD_DE_TACHE, ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({
  confirmTool: vi.fn(), etatDeLaTache: vi.fn(), arreterLaTache: vi.fn(),
}));
import { arreterLaTache, confirmTool, etatDeLaTache } from '../../services/api/chat';

const CARTE = {
  confirmation_id: 'rech-1', conversationId: 'fil-test', tool_name: 'web_search',
  arguments: { query: 'cours action Fictiva dernier trimestre' },
  accord_tache_possible: true,
};

describe('0.92 : accord de tâche sur la carte de recherche', () => {
  const addMessage = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({ currentConversationId: 'fil-test', addMessage });
    useToolConfirmationStore.setState({ pending: [], enCours: {} });
    vi.mocked(etatDeLaTache).mockResolvedValue({ en_cours: false, faits: 0, maximum: 25 });
  });

  it('la carte dit ce que couvre l’accord, en mots d’usage', () => {
    useToolConfirmationStore.getState().add(CARTE);
    render(<ToolConfirmationCard />);
    const bouton = screen.getByRole('button', { name: 'Autoriser toute la tâche' });
    expect(bouton).toHaveAccessibleDescription(PORTEE_DE_L_ACCORD_DE_TACHE);
    expect(screen.getByRole('button', { name: 'Confirmer' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Annuler' })).toBeEnabled();
  });

  it('une carte que le moteur ne marque pas ne propose rien de nouveau', () => {
    useToolConfirmationStore.getState().add({ ...CARTE, confirmation_id: 'r-2', accord_tache_possible: undefined });
    useToolConfirmationStore.getState().add({
      confirmation_id: 'mail-1', conversationId: 'fil-test', tool_name: 'send_email',
      arguments: { to: 'client@exemple.fr', subject: 'Cours', body: 'Voici.' }, accord_tache_possible: true,
    });
    render(<ToolConfirmationCard />);
    expect(screen.queryByRole('button', { name: 'Autoriser toute la tâche' })).toBeNull();
    expect(screen.queryByText(PORTEE_DE_L_ACCORD_DE_TACHE)).toBeNull();
  });

  it('« Confirmer » garde l’accord d’une seule recherche', async () => {
    vi.mocked(confirmTool).mockResolvedValueOnce({ status: 'executed', tool_name: 'web_search', result: 'Voici.' });
    useToolConfirmationStore.getState().add(CARTE);
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer' }));
    await waitFor(() => expect(confirmTool).toHaveBeenCalledTimes(1));
    expect(vi.mocked(confirmTool).mock.calls[0][2]).not.toHaveProperty('accord_tache');
  });

  it('l’accord de tâche part au moteur, puis le compte et l’arrêt s’affichent', async () => {
    let terminer: (valeur: Awaited<ReturnType<typeof confirmTool>>) => void = () => undefined;
    vi.mocked(confirmTool).mockReturnValueOnce(new Promise((resolve) => { terminer = resolve; }));
    vi.mocked(etatDeLaTache).mockResolvedValue({ en_cours: true, faits: 3, maximum: 25 });
    vi.mocked(arreterLaTache).mockResolvedValue({ arretee: true });
    useToolConfirmationStore.getState().add(CARTE);
    render(<ToolConfirmationCard />);

    fireEvent.click(screen.getByRole('button', { name: 'Autoriser toute la tâche' }));

    await waitFor(() => expect(confirmTool).toHaveBeenCalledTimes(1));
    expect(confirmTool).toHaveBeenCalledWith('rech-1', true, { conversation_id: 'fil-test', accord_tache: true });
    expect(await screen.findByText('THÉRÈSE avance : 3 étapes faites sur 25 au plus.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Arrêter' }));
    expect(arreterLaTache).toHaveBeenCalledWith('fil-test');
    expect(await screen.findByText('Arrêt demandé : l’étape en cours se termine.')).toBeInTheDocument();

    await act(async () => {
      terminer({
        status: 'executed', tool_name: 'web_search',
        result: 'Tâche arrêtée à ta demande, après 3 étapes faites. Déjà fait : 3 recherches sur le web.',
        tache: { faits: 3, maximum: 25, arretee: true },
      });
    });
    await waitFor(() => expect(useToolConfirmationStore.getState().pending).toEqual([]));
    expect(addMessage).toHaveBeenCalledWith(expect.objectContaining({
      role: 'assistant', content: expect.stringContaining('Tâche arrêtée à ta demande'),
    }), 'fil-test');
  });
});

it('0.92 : la réponse en cours montre le compte des étapes, puis le retire', () => {
  const message = {
    id: 'm1', role: 'assistant' as const, timestamp: new Date(), content: 'Je cherche.', isStreaming: true,
    compteEtapes: { faits: 2, maximum: 25 },
  };
  const { rerender } = render(<MessageBubble message={message} />);
  expect(screen.getByTestId('compte-etapes')).toHaveTextContent('2 étapes faites sur 25 au plus');
  rerender(<MessageBubble message={{ ...message, compteEtapes: { faits: 1, maximum: 25 } }} />);
  expect(screen.getByTestId('compte-etapes')).toHaveTextContent('1 étape faite sur 25 au plus');
  rerender(<MessageBubble message={{ ...message, isStreaming: false }} />);
  expect(screen.queryByTestId('compte-etapes')).toBeNull();
});
