/**
 * Quatrième vague (Karim, Mistral, 08/12, N1) : la carte d'un document sans
 * format n'avait aucune ligne « Format » et le Word partait par défaut. Le
 * moteur refuse désormais un tel appel ; la carte, elle, dit toujours le
 * format en toutes lettres, PDF compris.
 */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

describe('N1 : la ligne Format ne manque jamais', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('PDF en toutes lettres', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'doc-pdf', conversationId: 'fil-test',
      tool_name: 'generate_document',
      arguments: { format: 'pdf', content: '# Compte rendu' },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('Document PDF (.pdf)')).toBeInTheDocument();
  });

  it('format absent : la ligne reste et le dit', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'doc-sans', conversationId: 'fil-test',
      tool_name: 'generate_document',
      arguments: { content: '# Diapositive 1 — Titre et contexte' },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByText(/^Format/)).toBeInTheDocument();
    expect(screen.getByText('non précisé')).toBeInTheDocument();
  });
});
