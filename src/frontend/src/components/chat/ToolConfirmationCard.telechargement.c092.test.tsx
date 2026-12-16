/**
 * 0.92 (choix 3 de Ludo du 16/12) : l'outil qui télécharge un CSV ou un JSON
 * reste soumis à une carte. Elle dit en français ce qui va se passer et
 * montre l'adresse complète avant que rien ne sorte.
 */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

describe('0.92 : la carte du téléchargement de données', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('titre en français et adresse complète, sans le nom technique', () => {
    const adresse = 'https://donnees.exemple/cours.csv?symbole=EXMP&periode=trimestre';
    useToolConfirmationStore.getState().add({
      confirmation_id: 't-1', conversationId: 'fil-test',
      tool_name: 'telecharger_donnees_web',
      arguments: { url: adresse },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('Confirmer le téléchargement des données')).toBeInTheDocument();
    expect(screen.getByText(/^Adresse web/)).toBeInTheDocument();
    expect(screen.getByText(adresse)).toBeInTheDocument();
    expect(screen.queryByText(/telecharger_donnees_web/)).toBeNull();
  });
});
