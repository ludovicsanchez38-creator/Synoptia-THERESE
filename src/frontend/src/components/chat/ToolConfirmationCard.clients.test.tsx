import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ToolConfirmationCard } from './ToolConfirmationCard';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { useChatStore } from '../../stores/chatStore';
import { confirmTool } from '../../services/api/chat';

vi.mock('../../services/api/chat', () => ({
  confirmTool: vi.fn().mockResolvedValue({ status: 'executed', tool_name: 'send_email', result: 'Envoi accepté' }),
}));

describe('Écrire à tous mes clients', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'boutique' });
    useToolConfirmationStore.setState({ pending: [] });
    vi.clearAllMocks();
  });

  function afficher(nombre: number, sansAdresse: string[]) {
    const adresses = Array.from({ length: nombre }, (_, i) => `client${i}@exemple.test`);
    useToolConfirmationStore.getState().add({
      confirmation_id: 'fermeture', conversationId: 'boutique', tool_name: 'send_email',
      arguments: {
        _confirmation_destination: { account: 'contact@boutique.test' },
        _cci_ecran: { nombre, adresses, sans_adresse: sansAdresse },
        subject: 'Congés', body: 'La boutique sera fermée lundi.',
      },
    });
    render(<ToolConfirmationCard />);
  }

  it.each(['Envoyer', 'Annuler'])('avant %s le nombre et les absents sont visibles', async choix => {
    afficher(248, ['Zoé', 'Éloi']);
    expect(screen.getAllByTestId('tool-confirmation')).toHaveLength(1);
    expect(screen.getByText('248 destinataires en copie cachée')).toBeVisible();
    expect(screen.getByText(/2 clients sans adresse valide/)).toBeVisible();
    expect(screen.getByText('contact@boutique.test')).toBeVisible();
    expect(screen.getByText('Congés')).toBeVisible();
    expect(screen.getByText('La boutique sera fermée lundi.')).toBeVisible();
    expect(screen.queryByText(/^À\s*:/)).toBeNull();
    fireEvent.click(screen.getByText('Vérifier les adresses'));
    expect(screen.getByText('client247@exemple.test')).toBeVisible();
    expect(screen.getByText('Zoé')).toBeVisible();
    expect(screen.getByText('Éloi')).toBeVisible();
    expect(confirmTool).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: choix }));
    await waitFor(() => expect(confirmTool).toHaveBeenCalledExactlyOnceWith(
      'fermeture', choix === 'Envoyer', { conversation_id: 'boutique' },
    ));
  });

  it('ne promet pas plusieurs destinataires si deux clients partagent une adresse', () => {
    afficher(1, []);
    expect(screen.getByText('1 destinataire en copie cachée')).toBeVisible();
    expect(screen.queryByText(/sans adresse valide/)).toBeNull();
  });
});
