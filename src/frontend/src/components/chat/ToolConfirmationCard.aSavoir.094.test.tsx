import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

afterEach(() => useToolConfirmationStore.setState({ pending: [] }));

function montrer(aSavoir?: string) {
  useChatStore.setState({ currentConversationId: 'fil' });
  useToolConfirmationStore.setState({
    pending: [{
      confirmation_id: 'c1', tool_name: 'create_calendar_event', conversationId: 'fil',
      arguments: {
        summary: 'Zoé Vidal', start: '2027-01-06T13:00:00Z', end: '2027-01-06T14:00:00Z', ...(aSavoir ? { a_savoir: aSavoir } : {}),
        _confirmation_destination: { calendar_id: 'local', calendar_name: 'Mon calendrier', provider: 'local' },
      },
    }],
  } as never);
  render(<ToolConfirmationCard />);
}

describe('Carte d’un rendez-vous (relecture du 28/12/2026)', () => {
  it('dit avant le oui ce qui mérite un regard', () => {
    montrer('À vérifier : mercredi 6 janvier 2027, tu parlais de : mardi 5 janvier 2027.');
    expect(screen.getByText('À vérifier : mercredi 6 janvier 2027, tu parlais de : mardi 5 janvier 2027.')).toBeInTheDocument();
  });

  it('ne dit rien de plus quand tout est clair', () => {
    montrer();
    expect(screen.getByText('Zoé Vidal')).toBeInTheDocument();
    expect(screen.queryByText(/À savoir/)).toBeNull();
  });
});
