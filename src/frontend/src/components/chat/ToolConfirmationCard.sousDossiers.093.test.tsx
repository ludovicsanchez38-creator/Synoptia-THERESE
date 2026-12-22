import { render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

beforeEach(() => {
  useChatStore.setState({ currentConversationId: 'fil-test' });
  useToolConfirmationStore.setState({ pending: [], hauteurCalque: 0 });
});

it('montre les sous-dossiers avant de les créer', () => {
  useToolConfirmationStore.getState().add({
    confirmation_id: 'chantiers', conversationId: 'fil-test', tool_name: 'creer_dossier_local',
    arguments: { chemin: '/p/Bureau/Chantiers', nom: 'Chantiers', sous_dossiers: ['Volx', 'Tilleuls'] },
  });
  render(<ToolConfirmationCard />);
  expect(screen.getByTestId('tool-confirmation')).toHaveTextContent('Sous-dossiers : Volx, Tilleuls');
});
