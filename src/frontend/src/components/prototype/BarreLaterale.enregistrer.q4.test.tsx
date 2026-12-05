/**
 * THÉRÈSE 0.90, Q4 de Ludo (05/12) : épingler ou renommer une conversation
 * que le moteur n'a pas encore enregistrée l'enregistre d'abord, puis
 * l'épingle ou la renomme côté moteur (jusqu'ici, le geste restait local et
 * se perdait au rechargement).
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../../services/api/chat', async (original) => ({
  ...(await original<typeof import('../../services/api/chat')>()),
  createConversation: vi.fn(async (title?: string) => ({ id: 'srv-1', title, created_at: '', updated_at: '', message_count: 0 })),
  epinglerConversation: vi.fn(async (_id: string, epinglee: boolean) => ({ pinned_at: epinglee ? '2026-12-05T16:00:00Z' : null })),
  renameConversation: vi.fn(async () => ({})),
}));

import * as api from '../../services/api/chat';
import { useChatStore, type Conversation } from '../../stores/chatStore';
import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { BarreLaterale, type BasDeBarre } from './BarreLaterale';

const bas: BasDeBarre = {
  onControleDesDonnees: vi.fn(), controleOuvert: false, onParametres: vi.fn(), onProfil: vi.fn(),
  etatDuProfil: 'loaded', nomAffiche: 'Ludo', espace: 'Synoptïa',
};

function monter() {
  render(
    <BarreLaterale
      repliee={false}
      onBasculer={vi.fn()}
      entreesDuHaut={[]}
      rubriques={[]}
      outils={[]}
      onOuvrirConversation={vi.fn()}
      conversationOuverte={false}
      onToutesLesConversations={vi.fn()}
      bas={bas}
    />,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  _clearEscapeHandlers();
  useChatStore.setState({
    conversations: [{
      id: 'local-1', title: 'Devis Orion', messages: [], createdAt: new Date(), updatedAt: new Date(), synced: false,
    } as Conversation],
    currentConversationId: 'local-1',
  });
});

describe('Q4 : épingler ou renommer enregistre d’abord la conversation', () => {
  it('épingler : la conversation est enregistrée, puis épinglée sous son identité du moteur', async () => {
    monter();
    fireEvent.click(screen.getByRole('button', { name: 'Actions pour Devis Orion' }));
    await act(async () => { fireEvent.click(screen.getByRole('menuitem', { name: 'Épingler' })); });

    expect(api.createConversation).toHaveBeenCalledWith('Devis Orion', 'local-1');
    await waitFor(() => expect(api.epinglerConversation).toHaveBeenCalledWith('srv-1', true));
    const conversation = useChatStore.getState().conversations[0];
    expect(conversation.id).toBe('srv-1');
    expect(conversation.synced).toBe(true);
    expect(conversation.pinnedAt).toBe('2026-12-05T16:00:00Z');
    expect(useChatStore.getState().currentConversationId).toBe('srv-1');
  });

  it('renommer : la conversation est enregistrée sous son nouveau titre, puis renommée au moteur', async () => {
    monter();
    fireEvent.click(screen.getByRole('button', { name: 'Actions pour Devis Orion' }));
    fireEvent.click(screen.getByRole('menuitem', { name: 'Renommer' }));
    const champ = screen.getByLabelText('Nouveau titre de la conversation');
    fireEvent.change(champ, { target: { value: 'Devis Orion v2' } });
    await act(async () => { fireEvent.keyDown(champ, { key: 'Enter' }); });

    expect(api.createConversation).toHaveBeenCalledWith('Devis Orion v2', 'local-1');
    await waitFor(() => expect(api.renameConversation).toHaveBeenCalledWith('srv-1', 'Devis Orion v2'));
    expect(useChatStore.getState().conversations[0]).toMatchObject({ id: 'srv-1', synced: true, title: 'Devis Orion v2' });
  });

  it('un enregistrement refusé rend l’état précédent et le dit', async () => {
    vi.mocked(api.createConversation).mockRejectedValueOnce(new Error('hors ligne'));
    monter();
    fireEvent.click(screen.getByRole('button', { name: 'Actions pour Devis Orion' }));
    await act(async () => { fireEvent.click(screen.getByRole('menuitem', { name: 'Épingler' })); });

    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('n’a pas pu être épinglée'));
    expect(api.epinglerConversation).not.toHaveBeenCalled();
    expect(useChatStore.getState().conversations[0]).toMatchObject({ id: 'local-1', synced: false });
    expect(useChatStore.getState().conversations[0].pinnedAt ?? null).toBeNull();
  });
});
