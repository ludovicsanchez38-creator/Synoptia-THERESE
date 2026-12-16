/**
 * 0.92, réglages de Ludo du 16/12 à 20 h 08 (carte val-2026-12-16-12) :
 * l'accord se propose aussi sur une page à lire ou un fichier à télécharger,
 * la carte dit la phrase choisie, une carte propose 25 étapes de plus, et le
 * compte s'affiche quand une tâche reprend après un oui en cours de route.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { PORTEE_DE_L_ACCORD_DE_TACHE, PORTEE_DE_LA_POURSUITE, ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({
  confirmTool: vi.fn(), etatDeLaTache: vi.fn(), arreterLaTache: vi.fn(),
}));
import { confirmTool, etatDeLaTache } from '../../services/api/chat';

const TELECHARGEMENT = {
  confirmation_id: 'tel-1', conversationId: 'fil-test', tool_name: 'telecharger_donnees_web',
  arguments: { url: 'https://cours.fictiva-investisseurs.example/historique.csv' },
  accord_tache_possible: true,
};

describe('0.92 : réglages de l’accord de tâche', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({ currentConversationId: 'fil-test', addMessage: vi.fn() });
    useToolConfirmationStore.setState({ pending: [], enCours: {} });
    vi.mocked(etatDeLaTache).mockResolvedValue({ en_cours: false, faits: 0, maximum: 25 });
  });

  it('la phrase de la carte est celle choisie par Ludo, mot pour mot', () => {
    expect(PORTEE_DE_L_ACCORD_DE_TACHE).toBe(
      'Toute la tâche : THÉRÈSE enchaîne les recherches, lit les pages ou télécharge les données qu’elle '
      + 'trouve et crée le fichier demandé sans autre carte, 25 étapes au plus. Un mail, un rendez-vous ou '
      + 'un envoi par un connecteur te sera toujours demandé.',
    );
  });

  it.each([
    ['telecharger_donnees_web', TELECHARGEMENT],
    ['browser_navigate', { ...TELECHARGEMENT, confirmation_id: 'nav-1', tool_name: 'browser_navigate' }],
  ])('une carte %s marquée par le moteur propose l’accord de tâche', async (_nom, carte) => {
    vi.mocked(confirmTool).mockResolvedValueOnce({ status: 'executed', tool_name: carte.tool_name, result: 'Fait.' });
    useToolConfirmationStore.getState().add(carte);
    render(<ToolConfirmationCard />);
    const bouton = screen.getByRole('button', { name: 'Autoriser toute la tâche' });
    expect(bouton).toHaveAccessibleDescription(PORTEE_DE_L_ACCORD_DE_TACHE);
    fireEvent.click(bouton);
    await waitFor(() => expect(confirmTool).toHaveBeenCalledWith(
      carte.confirmation_id, true, { conversation_id: 'fil-test', accord_tache: true }));
  });

  it('la carte « 25 étapes de plus » dit ce qu’elle accorde', async () => {
    vi.mocked(confirmTool).mockResolvedValueOnce({ status: 'executed', tool_name: 'poursuivre_la_tache', result: 'Suite.' });
    useToolConfirmationStore.getState().add({
      confirmation_id: 'suite-1', conversationId: 'fil-test', tool_name: 'poursuivre_la_tache',
      arguments: { etapes: 25, deja_faites: 25 },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('Continuer la tâche : 25 étapes de plus')).toBeInTheDocument();
    expect(screen.getByText(PORTEE_DE_LA_POURSUITE)).toBeInTheDocument();
    expect(screen.queryByText('etapes')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer' }));
    await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('suite-1', true, { conversation_id: 'fil-test' }));
  });

  it('le oui sur une carte née pendant la tâche montre le compte de la tâche qui reprend', async () => {
    vi.mocked(confirmTool).mockReturnValueOnce(new Promise(() => undefined));
    vi.mocked(etatDeLaTache).mockResolvedValue({ en_cours: true, faits: 2, maximum: 25 });
    useToolConfirmationStore.getState().add({
      confirmation_id: 'mail-1', conversationId: 'fil-test', tool_name: 'send_email',
      arguments: { to: 'client@exemple.fr', subject: 'Cours', body: 'Voici.' },
    });
    render(<ToolConfirmationCard />);
    expect(screen.queryByRole('button', { name: 'Autoriser toute la tâche' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /Envoyer|Confirmer/ }));
    expect(await screen.findByText('THÉRÈSE avance : 2 étapes faites sur 25 au plus.')).toBeInTheDocument();
  });
});
