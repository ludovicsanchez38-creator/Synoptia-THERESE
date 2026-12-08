/**
 * 0.91 lot écran4 (Camille, Mistral) : « Confirmer » sur « Confirmer 5
 * recherches sur le web », une autre conversation 30 s, puis retour : la carte
 * déjà confirmée revenait avec « Confirmer » actif pendant que la reprise
 * tournait au moteur. L'état « en cours » vivait dans la carte, perdu quand
 * elle est démontée. Il vit maintenant dans le magasin des cartes.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { confirmTool } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

type Reponse = Awaited<ReturnType<typeof confirmTool>>;

describe('0.91 lot écran4 : une carte déjà confirmée ne redevient pas cliquable', () => {
  beforeEach(() => {
    vi.mocked(confirmTool).mockReset();
    useChatStore.setState({ conversations: [], currentConversationId: null });
    useToolConfirmationStore.setState({ pending: [], enCours: {} });
  });

  it('au retour dans la conversation, « Confirmer » reste inactif et un second clic ne rejoue rien', async () => {
    useChatStore.getState().createConversation();
    const fil = useChatStore.getState().currentConversationId!;
    let repondre: (r: Reponse) => void = () => undefined;
    vi.mocked(confirmTool).mockImplementation(() => new Promise<Reponse>((r) => { repondre = r; }));
    useToolConfirmationStore.getState().add({
      confirmation_id: 'web-1', conversationId: fil, tool_name: 'web_search',
      arguments: { queries: ['aides apprenti 2026', 'aide unique apprentissage', 'prime embauche', 'Opco', 'France Travail'] },
    });
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: /Confirmer/ }));
    expect(confirmTool).toHaveBeenCalledTimes(1);

    // Une autre conversation : la carte du premier fil n'est plus rendue.
    act(() => { useChatStore.getState().createConversation(); });
    await waitFor(() => expect(screen.queryByTestId('tool-confirmation')).toBeNull());
    // Retour : la carte remonte (nouveau montage), toujours en cours.
    act(() => { useChatStore.setState({ currentConversationId: fil }); });
    const bouton = await screen.findByRole('button', { name: /Confirmer/ });
    expect(bouton).toBeDisabled();
    expect(screen.getByRole('button', { name: /Annuler/ })).toBeDisabled();
    // Un clic forcé (bouton actif par erreur) ne repart pas au moteur.
    fireEvent.click(bouton);
    fireEvent.click(screen.getByRole('button', { name: /Annuler/ }));
    expect(confirmTool).toHaveBeenCalledTimes(1);

    // La reprise rend la carte suivante : elle s'ouvre, cliquable, et l'ancienne part.
    await act(async () => {
      repondre({
        status: 'executed', tool_name: 'web_search', result: 'Recherches faites.',
        confirmation: { confirmation_id: 'doc-1', tool_name: 'generate_document',
          arguments: { format: 'pptx', content: '# Aides' } },
      } as unknown as Reponse);
    });
    await waitFor(() => expect(useToolConfirmationStore.getState().pending.map((p) => p.confirmation_id)).toEqual(['doc-1']));
    expect(useToolConfirmationStore.getState().enCours).toEqual({});
    expect(screen.getByRole('button', { name: /Confirmer/ })).not.toBeDisabled();
    // Le résultat de la reprise est rattaché au premier fil, même quitté entre-temps.
    expect(useChatStore.getState().conversations.find((c) => c.id === fil)?.messages.map((m) => m.content))
      .toEqual(['Recherches faites.']);
  });
});
