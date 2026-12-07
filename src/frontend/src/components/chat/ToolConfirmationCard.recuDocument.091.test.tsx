/**
 * 0.91 lot reçu : après « Confirmer » sur la carte d'un document, le moteur
 * écrit le reçu dans le fil et rend son identifiant. L'interface affiche ce
 * message-là, sous cet identifiant : la sauvegarde le retrouve en base et
 * n'en importe plus de copie sans provenance, et le rechargement ne le double pas.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { formatMessageFromResponse } from '../../hooks/useConversationSync';
import { confirmTool } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

const FICHIER = { file_id: 'f-recu', file_name: 'Suivi factures.xlsx', format: 'xlsx', file_size: 1234 };

describe('0.91 lot reçu : un seul reçu de document, celui du moteur', () => {
  beforeEach(() => {
    useChatStore.setState({ conversations: [], currentConversationId: null });
    useChatStore.getState().createConversation();
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('garde l’identifiant du moteur et le fichier, et le rechargement ne double rien', async () => {
    const fil = useChatStore.getState().currentConversationId!;
    vi.mocked(confirmTool).mockResolvedValue({
      status: 'executed', tool_name: 'generate_document', message_id: 'msg-recu-1',
      result: 'Document XLSX créé : Suivi factures.xlsx.', skill_files: [FICHIER],
    } as Awaited<ReturnType<typeof confirmTool>>);
    useToolConfirmationStore.getState().add({
      confirmation_id: 'doc-1', conversationId: fil, tool_name: 'generate_document',
      arguments: { format: 'xlsx', content: '| a |' },
    });
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: /Confirmer/ }));
    await waitFor(() => expect(useChatStore.getState().currentConversation()?.messages.length).toBe(1));
    const recu = useChatStore.getState().currentConversation()!.messages[0];
    expect(recu.id).toBe('msg-recu-1');
    expect(recu.content).toBe('Document XLSX créé : Suivi factures.xlsx.');
    expect(recu.skillFiles).toEqual([FICHIER]);

    // Rechargement : le fil revient du moteur, le même message, son fichier compris.
    const relu = formatMessageFromResponse({
      id: 'msg-recu-1', conversation_id: fil, role: 'assistant', model: 'recu-confirme',
      content: 'Document XLSX créé : Suivi factures.xlsx.', created_at: new Date().toISOString(),
      extra_data: JSON.stringify({ skill_files: [FICHIER], provenance_documents: 'sans_document' }),
    } as Parameters<typeof formatMessageFromResponse>[0]);
    useChatStore.getState().setConversationMessages(fil, [relu]);
    const apres = useChatStore.getState().currentConversation()!.messages;
    expect(apres.map((m) => m.id)).toEqual(['msg-recu-1']);
    expect(apres[0].skillFiles).toEqual([FICHIER]);
  });
});
