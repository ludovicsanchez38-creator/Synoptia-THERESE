/**
 * 0.93 : un PowerPoint mis en page par le modèle demande une à deux minutes.
 * Sans un mot, la carte tournait en silence ; un fichier prêt tout de suite,
 * lui, n'affiche rien.
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { confirmTool } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ATTENTE_DE_LA_MISE_EN_PAGE, ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({
  confirmTool: vi.fn(),
  etatDeLaTache: vi.fn().mockResolvedValue({ en_cours: false, faits: 0, maximum: 25 }),
  arreterLaTache: vi.fn(),
}));

function carte(outil: string, args: Record<string, unknown>) {
  useToolConfirmationStore.getState().add({
    confirmation_id: 'c1', conversationId: 'fil-test', tool_name: outil, arguments: args,
  });
  render(<ToolConfirmationCard />);
}

describe('attente d’un document', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [], enCours: {} });
    vi.mocked(confirmTool).mockReturnValue(new Promise(() => undefined));
  });
  afterEach(() => vi.useRealTimers());

  it('se dit après quelques secondes, pas avant', async () => {
    carte('generate_document', { format: 'pptx', title: 'Garage', content: '## Garage' });
    fireEvent.click(screen.getByRole('button', { name: /Confirmer/ }));
    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(screen.queryByText(ATTENTE_DE_LA_MISE_EN_PAGE)).not.toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(4000); });
    expect(screen.getByText(ATTENTE_DE_LA_MISE_EN_PAGE)).toHaveAttribute('role', 'status');
  });

  it('ne se dit pas pour une autre action', async () => {
    carte('create_task', { title: 'Rappeler Paul' });
    fireEvent.click(screen.getByRole('button', { name: /Confirmer/ }));
    await act(async () => { await vi.advanceTimersByTimeAsync(20000); });
    expect(screen.queryByText(ATTENTE_DE_LA_MISE_EN_PAGE)).not.toBeInTheDocument();
  });
});
