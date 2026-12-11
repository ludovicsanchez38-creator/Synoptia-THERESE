/**
 * 0.91, points 17 nonies et 17 duodecies (« PPT sur l'élevage des vaches au
 * Brésil ») : les recherches d'un même tour arrivent en une seule carte, et
 * l'accord renvoie les actions préparées pendant la reprise (le document à
 * créer), qui deviennent à leur tour des cartes.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));
import { confirmTool } from '../../services/api/chat';

const LOT = {
  confirmation_id: 'lot-1', conversationId: 'fil-test', tool_name: 'web_search',
  arguments: {
    recherches: [{ query: 'élevage bovin Brésil' }, { query: 'cheptel Brésil 2025' }],
    _web_messages: [{ role: 'user', content: 'PPT sur les vaches au Brésil' }],
    _outils_du_tour: ['generate_document', 'web_search'],
  },
};

describe('0.91 : une carte pour un lot de recherches', () => {
  const addMessage = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({ currentConversationId: 'fil-test', addMessage });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('montre une seule carte avec chaque requête, sans clé technique', () => {
    useToolConfirmationStore.getState().add(LOT);
    render(<ToolConfirmationCard />);
    expect(screen.getAllByTestId('tool-confirmation')).toHaveLength(1);
    expect(screen.getByText('Confirmer 2 recherches sur le web')).toBeInTheDocument();
    expect(screen.getByText('élevage bovin Brésil')).toBeInTheDocument();
    expect(screen.getByText('cheptel Brésil 2025')).toBeInTheDocument();
    expect(screen.queryByText(/recherches :/)).toBeNull();
    expect(screen.queryByText(/"query"/)).toBeNull();
  });

  it('une seule recherche garde la carte d’avant', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'r-1', conversationId: 'fil-test', tool_name: 'web_search',
      arguments: { query: 'aide apprenti 2026' },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('Confirmer la recherche sur le web')).toBeInTheDocument();
    expect(screen.getByText('aide apprenti 2026')).toBeInTheDocument();
  });

  it('annonce le maximum demandé avant de lancer une recherche', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'r-maximum', conversationId: 'fil-test', tool_name: 'web_search',
      arguments: { query: 'aides à la rénovation énergétique', max_results: 5 },
    });
    render(<ToolConfirmationCard />);

    const libelle = screen.getByText('Nombre maximal de résultats :');
    expect(libelle.nextElementSibling).toHaveTextContent(/^5$/);
    expect(screen.queryByText('Nombre de résultats :')).not.toBeInTheDocument();
    expect(confirmTool).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Confirmer' })).toBeEnabled();
  });

  it('après l’accord, les actions préparées par la reprise deviennent des cartes', async () => {
    vi.mocked(confirmTool).mockResolvedValueOnce({
      status: 'executed', tool_name: 'web_search',
      result: 'Le plan est prêt : confirme la carte pour créer la présentation.',
      confirmations: [{
        confirmation_id: 'doc-1', tool_name: 'generate_document',
        arguments: { format: 'pptx', content: '# Le cheptel brésilien' },
      }],
    });
    useToolConfirmationStore.getState().add(LOT);
    render(<ToolConfirmationCard />);

    fireEvent.click(screen.getByText('Confirmer'));

    await waitFor(() => expect(confirmTool).toHaveBeenCalledTimes(1));
    expect(confirmTool).toHaveBeenCalledWith('lot-1', true, { conversation_id: 'fil-test' });
    await waitFor(() => {
      const enAttente = useToolConfirmationStore.getState().pending;
      expect(enAttente.map((c) => c.confirmation_id)).toEqual(['doc-1']);
      expect(enAttente[0].conversationId).toBe('fil-test');
    });
    expect(addMessage).toHaveBeenCalledWith(
      expect.objectContaining({ content: 'Le plan est prêt : confirme la carte pour créer la présentation.' }),
      'fil-test',
    );
    expect(await screen.findByText('Confirmer la création du document')).toBeInTheDocument();
  });
});
