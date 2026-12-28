import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { confirmTool } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({
  confirmTool: vi.fn().mockResolvedValue({ status: 'cancelled', tool_name: 'send_email' }),
}));

beforeEach(() => {
  vi.clearAllMocks();
  useChatStore.setState({ currentConversationId: 'fil' });
  useToolConfirmationStore.setState({ pending: [] });
});

it('montre chaque nom sans proposer un envoi ou un aperçu du fichier', async () => {
  for (const nom of ['a.pdf', 'b.pdf']) {
    useToolConfirmationStore.getState().add({
      confirmation_id: nom, conversationId: 'fil', tool_name: 'send_email',
      arguments: { to: 'zoe@exemple.test', subject: 'Pose', body: 'Bonjour Zoé', attachments: [nom] },
    });
  }
  render(<ToolConfirmationCard />);
  expect(screen.queryByRole('button', { name: /envoyer|confirmer|voir le pdf/i })).toBeNull();
  expect(screen.getAllByText(/aucun fichier n’est joint/i)).toHaveLength(2);
  expect(screen.getByText('a.pdf')).toBeTruthy();
  expect(screen.getByText('b.pdf')).toBeTruthy();
  const choix = screen.getAllByRole('button', { name: 'Annuler' });
  expect(choix).toHaveLength(2);
  fireEvent.click(choix[0]);
  await waitFor(() => expect(confirmTool).toHaveBeenCalledTimes(1));
  expect(vi.mocked(confirmTool).mock.calls[0][1]).toBe(false);
  await waitFor(() => expect(screen.getAllByRole('button', { name: 'Annuler' })).toHaveLength(1));
});
