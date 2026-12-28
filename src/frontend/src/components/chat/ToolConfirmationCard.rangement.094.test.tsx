/** 0.94 : où la personne sera rangée se lit avant l'accord. Le mail « à tous mes clients » suit ce rangement. */
import { render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

beforeEach(() => {
  useChatStore.setState({ currentConversationId: 'fil-test' });
  useToolConfirmationStore.setState({ pending: [] });
});

function carte(args: Record<string, unknown>) {
  useToolConfirmationStore.getState().add({
    confirmation_id: 'c-1', conversationId: 'fil-test', tool_name: 'create_contact', arguments: { last_name: 'Isnard', ...args },
  });
  render(<ToolConfirmationCard />);
}

it('une cliente : la carte dit qu’elle recevra les mails à tous', () => {
  carte({ etape: 'client actif' });
  expect(screen.getByText('Dans tes clients : elle recevra tes mails à tous.')).toBeInTheDocument();
  expect(screen.queryByText(/^Étape/)).toBeNull();
});

it('un simple contact : la carte dit qu’elle ne les recevra pas', () => {
  carte({});
  expect(screen.getByText('Simple contact : elle ne recevra pas tes mails à tous tes clients.')).toBeInTheDocument();
});
