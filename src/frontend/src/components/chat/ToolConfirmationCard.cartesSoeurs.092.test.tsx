/**
 * 0.92, vague de personas du 16/12 (défaut D-01) : « Autoriser toute la tâche »
 * sur l'une de trente cartes de téléchargement nées au même tour. Le moteur
 * exécute les cartes sœurs couvertes et les nomme dans `cartes_couvertes` :
 * l'écran les retire ; une carte qui garde son accord (tâche) reste.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({
  confirmTool: vi.fn(), etatDeLaTache: vi.fn(), arreterLaTache: vi.fn(),
}));
import { confirmTool, etatDeLaTache } from '../../services/api/chat';

const carte = (n: number) => ({
  confirmation_id: `tel-${n}`, conversationId: 'fil-test', tool_name: 'telecharger_donnees_web',
  arguments: { url: `https://releves.exemple.fr/magasin-${n}.csv` }, accord_tache_possible: true, tour: 1,
});

describe('0.92 : les cartes sœurs couvertes par l’accord de tâche', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({ currentConversationId: 'fil-test', addMessage: vi.fn() });
    useToolConfirmationStore.setState({ pending: [], enCours: {} });
    vi.mocked(etatDeLaTache).mockResolvedValue({ en_cours: false, faits: 0, maximum: 25 });
  });

  it('un seul accord retire les cartes que le moteur a prises en charge', async () => {
    vi.mocked(confirmTool).mockResolvedValueOnce({
      status: 'executed', tool_name: 'telecharger_donnees_web', result: 'Le classeur est prêt.',
      cartes_couvertes: ['tel-2', 'tel-3'],
    });
    const magasin = useToolConfirmationStore.getState();
    [1, 2, 3].forEach((n) => magasin.add(carte(n)));
    magasin.add({
      confirmation_id: 'tache-1', conversationId: 'fil-test', tool_name: 'create_task',
      arguments: { title: 'Relancer le fournisseur' }, tour: 1,
    });
    render(<ToolConfirmationCard />);
    expect(screen.getAllByRole('button', { name: 'Autoriser toute la tâche' })).toHaveLength(3);

    fireEvent.click(screen.getAllByRole('button', { name: 'Autoriser toute la tâche' })[0]);

    await waitFor(() => expect(useToolConfirmationStore.getState().pending.map((c) => c.confirmation_id))
      .toEqual(['tache-1']));
    expect(screen.queryByRole('button', { name: 'Autoriser toute la tâche' })).toBeNull();
  });
});
