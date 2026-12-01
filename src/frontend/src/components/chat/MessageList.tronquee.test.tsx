import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { getConversationMessages, type MessageResponse } from '../../services/api';
import { useChatStore, type Message } from '../../stores/chatStore';
import { MessageList } from './MessageList';

vi.mock('../../services/api', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../services/api')>(),
  getConversationMessages: vi.fn(),
}));

const suivi = vi.hoisted(() => ({ courant: (_enBas: boolean): false | 'auto' | 'smooth' => false }));

vi.mock('react-virtuoso', () => ({
  Virtuoso: ({ data, firstItemIndex = 0, itemContent, followOutput }: {
    data: Message[];
    firstItemIndex?: number;
    itemContent: (index: number, message: Message) => React.ReactNode;
    followOutput: typeof suivi.courant;
  }) => {
    suivi.courant = followOutput;
    return <div>{data.map((message, index) => (
      <div key={message.id}>{itemContent(firstItemIndex + index, message)}</div>
    ))}</div>;
  },
}));

const enregistré = (id: string): MessageResponse => ({
  id, conversation_id: 'c1', role: 'user', content: id, created_at: '2026-11-29T12:00:00Z',
  tokens_in: null, tokens_out: null, model: null,
});
const commande = () => screen.getByRole('button', { name: 'Charger les messages plus anciens' });

describe('MessageList - messages plus anciens', () => {
  beforeEach(() => {
    vi.mocked(getConversationMessages).mockReset();
    useChatStore.setState({
      conversations: [{
        id: 'c1',
        title: 'Fil long',
        messages: [
          { id: 'm1', role: 'user', content: 'dernier', timestamp: new Date() },
        ],
        createdAt: new Date(),
        updatedAt: new Date(),
        messageCount: 3,
        synced: true,
      }],
      currentConversationId: 'c1',
      isStreaming: false,
    });
  });

  it('affiche combien de messages restent à charger, avec une commande accessible', () => {
    render(<MessageList />);
    expect(screen.getByText('2 messages plus anciens non chargés')).toBeVisible();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(commande()).toBeEnabled();
    expect(getConversationMessages).not.toHaveBeenCalled();
  });

  it('charge les messages dans l’ordre sans dupliquer l’ancre ni perdre un nouveau message', async () => {
    let répondre!: (messages: MessageResponse[]) => void;
    vi.mocked(getConversationMessages).mockImplementationOnce(() => new Promise((resolve) => { répondre = resolve; }));
    render(<MessageList />);
    fireEvent.click(commande());
    expect(getConversationMessages).toHaveBeenCalledWith('c1', 101, 'm1');
    expect(screen.getByRole('button', { name: 'Chargement…' })).toBeDisabled();
    act(() => { useChatStore.getState().addMessage({ id: 'nouveau', role: 'user', content: 'En cours' }); });
    expect(screen.getByText('2 messages plus anciens non chargés')).toBeVisible();
    await act(async () => { répondre(['ancien-1', 'ancien-2', 'm1'].map(enregistré)); });
    expect(useChatStore.getState().currentConversation()?.messages.map((m) => m.id)).toEqual([
      'ancien-1', 'ancien-2', 'm1', 'nouveau',
    ]);
    expect(screen.queryByRole('button', { name: /Charger les messages/ })).not.toBeInTheDocument();
  });

  it('laisse les messages visibles et permet de réessayer après un refus', async () => {
    vi.mocked(getConversationMessages)
      .mockRejectedValueOnce(new Error('Service indisponible'))
      .mockResolvedValueOnce(['ancien-1', 'ancien-2', 'm1'].map(enregistré));
    render(<MessageList />);
    fireEvent.click(commande());
    expect(await screen.findByText('Impossible de charger les messages plus anciens.')).toBeVisible();
    expect(useChatStore.getState().currentConversation()?.messages.map((m) => m.id)).toEqual(['m1']);
    fireEvent.click(commande());
    await waitFor(() => expect(screen.queryByRole('button', { name: /Charger les messages/ })).not.toBeInTheDocument());
  });

  it('réutilise le message utilisateur chargé avant une réponse déjà affichée', async () => {
    const conversation = useChatStore.getState().currentConversation()!;
    const réponse: Message = { ...conversation.messages[0], role: 'assistant' };
    useChatStore.setState({ conversations: [{ ...conversation, messages: [réponse], messageCount: 2 }] });
    vi.mocked(getConversationMessages).mockResolvedValueOnce([enregistré('question'), enregistré('m1')]);
    const enregistrer = vi.fn();
    render(<MessageList onSaveAsCommand={enregistrer} />);
    fireEvent.click(commande());
    await waitFor(() => expect(screen.getByText('question')).toBeVisible());
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer comme commande' }));
    expect(enregistrer).toHaveBeenCalledWith('question', 'dernier');
  });

  it('suit une nouvelle fin de fil mais ne défile pas vers le bas après une lecture en tête', async () => {
    vi.mocked(getConversationMessages).mockResolvedValueOnce(['ancien-1', 'ancien-2', 'm1'].map(enregistré));
    render(<MessageList />);
    fireEvent.click(commande());
    await waitFor(() => expect(screen.getByText('ancien-2')).toBeVisible());
    expect(suivi.courant(true)).toBe(false);

    act(() => { useChatStore.getState().addMessage({ id: 'nouveau', role: 'user', content: 'En cours' }); });
    expect(suivi.courant(true)).toBe('smooth');
  });
});
