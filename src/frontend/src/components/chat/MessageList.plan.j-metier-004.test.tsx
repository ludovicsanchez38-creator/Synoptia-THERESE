import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { useImperativeHandle } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { getConversationMessages } from '../../services/api';
import { useChatStore, type Conversation, type Message } from '../../stores/chatStore';
import { useDemoStore } from '../../stores/demoStore';
import { MessageList } from './MessageList';

vi.mock('../../services/api', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../services/api')>(),
  getConversationMessages: vi.fn(),
}));

const scrollToIndex = vi.hoisted(() => vi.fn());

vi.mock('react-virtuoso', () => ({
  Virtuoso: ({ data, ref }: {
    data: Message[];
    ref: React.Ref<{ scrollToIndex: typeof scrollToIndex }>;
  }) => {
    useImperativeHandle(ref, () => ({ scrollToIndex }));
    return <div>{data.at(-1)?.content}</div>;
  },
}));

const date = new Date('2026-11-30T12:00:00Z');

function fil(id: string, nombre: number): Conversation {
  return {
    id,
    title: id,
    createdAt: date,
    updatedAt: date,
    synced: true,
    messages: Array.from({ length: nombre }, (_, index) => ({
      id: `${id}-${index + 1}`,
      role: index % 2 === 0 ? 'user' : 'assistant',
      content: index % 2 === 0 ? `Bilan ${id} ${index + 1}` : `Réponse ${index + 1}`,
      timestamp: date,
    })),
  };
}

function ouvrirPlan() {
  const bouton = screen.getByRole('button', { name: 'Plan de la conversation' });
  fireEvent.click(bouton);
  return { bouton, plan: within(screen.getByRole('navigation', { name: 'Plan de la conversation' })) };
}

describe('Plan des longues conversations', () => {
  beforeEach(() => {
    scrollToIndex.mockClear();
    vi.mocked(getConversationMessages).mockReset();
    useDemoStore.setState({ enabled: false, replacementMap: new Map() });
    useChatStore.setState({ conversations: [fil('atelier', 12)], currentConversationId: 'atelier', isStreaming: false });
  });

  it('déplie les demandes dans l’ordre et atteint une demande virtualisée', () => {
    render(<MessageList />);
    expect(screen.queryByText('Bilan atelier 1')).not.toBeInTheDocument();

    const { bouton, plan } = ouvrirPlan();
    expect(bouton).toHaveAttribute('aria-expanded', 'true');
    expect(plan.getAllByRole('button').map((entree) => entree.textContent)).toEqual([
      'Bilan atelier 1', 'Bilan atelier 3', 'Bilan atelier 5',
      'Bilan atelier 7', 'Bilan atelier 9', 'Bilan atelier 11',
    ]);
    fireEvent.click(plan.getByRole('button', { name: /Bilan atelier 3/ }));
    expect(scrollToIndex).toHaveBeenCalledWith({ index: 2, align: 'center', behavior: 'auto' });

    fireEvent.click(bouton);
    expect(bouton).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('navigation', { name: 'Plan de la conversation' })).not.toBeInTheDocument();
  });

  it('recalcule le saut après le chargement d’une page antérieure', async () => {
    useChatStore.setState({ conversations: [{ ...fil('atelier', 12), messageCount: 14 }] });
    const ancien = {
      conversation_id: 'atelier', created_at: date.toISOString(),
      tokens_in: null, tokens_out: null, model: null,
    };
    vi.mocked(getConversationMessages).mockResolvedValueOnce([
      { ...ancien, id: 'ancien-1', role: 'user', content: 'Préparer les mesures' },
      { ...ancien, id: 'ancien-2', role: 'assistant', content: 'Voici la liste.' },
      { ...ancien, id: 'atelier-1', role: 'user', content: 'Bilan atelier 1' },
    ]);
    render(<MessageList />);
    const { plan } = ouvrirPlan();
    const bilan = plan.getByRole('button', { name: /Bilan atelier 1$/ });
    fireEvent.click(screen.getByRole('button', { name: 'Charger les messages plus anciens' }));
    const premiereDemande = await plan.findByRole('button', { name: /Préparer les mesures/ });
    fireEvent.click(premiereDemande);
    fireEvent.click(bilan);
    expect(scrollToIndex).toHaveBeenNthCalledWith(1, { index: 0, align: 'center', behavior: 'auto' });
    expect(scrollToIndex).toHaveBeenNthCalledWith(2, { index: 2, align: 'center', behavior: 'auto' });
  });

  it('affiche les repères du fil sélectionné et garde le fil court sans plan', () => {
    useChatStore.setState({ conversations: [fil('atelier', 12), fil('relevé', 12), fil('court', 2)] });
    render(<MessageList />);
    ouvrirPlan();
    act(() => useChatStore.getState().loadConversation('relevé'));
    const plan = within(screen.getByRole('navigation', { name: 'Plan de la conversation' }));
    expect(plan.queryByText(/atelier/)).not.toBeInTheDocument();
    fireEvent.click(plan.getByRole('button', { name: /Bilan relevé 7/ }));
    expect(scrollToIndex).toHaveBeenLastCalledWith({ index: 6, align: 'center', behavior: 'auto' });

    act(() => useChatStore.getState().loadConversation('court'));
    expect(screen.queryByRole('button', { name: 'Plan de la conversation' })).not.toBeInTheDocument();
    expect(screen.getByText('Réponse 2')).toBeVisible();
  });

  it('masque aussi les repères accessibles en démonstration et nomme l’envoi sans texte', () => {
    const conversation = fil('atelier', 12);
    conversation.messages[0].content = 'Visite de Brasserie Véritable\n\nà 10 h';
    conversation.messages[2] = { ...conversation.messages[2], content: '', hasAttachments: true };
    useChatStore.setState({ conversations: [conversation] });
    useDemoStore.setState({ enabled: true, replacementMap: new Map([['Brasserie Véritable', 'Client Exemple']]) });
    render(<MessageList />);

    const { plan } = ouvrirPlan();
    expect(plan.getByRole('button', { name: /Visite de Client Exemple à 10 h/ })).toBeVisible();
    expect(plan.queryByRole('button', { name: /Brasserie Véritable/ })).not.toBeInTheDocument();
    expect(plan.getByRole('button', { name: /Fichier joint/ })).toBeVisible();
  });
});
