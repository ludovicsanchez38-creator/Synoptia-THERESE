/**
 * 0.91 lot écran5 (Nadia, Camille, vague 5) : après « Confirmer », le reçu
 * était bien dans le fil mais hors de la vue, sous la réponse, tant qu'une
 * carte attendait (bande étroite au-dessus de la carte, fil qui ne suit plus
 * le bas) ou après un retour dans la conversation pendant la reprise. Il ne
 * se voyait qu'au rechargement. Confirmer ramène maintenant le fil en bas,
 * une fois le reçu dans le fil, et seulement dans le fil ouvert.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { confirmTool } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

const FICHIER = { file_id: 'f-cr', file_name: 'Compte rendu.docx', format: 'docx', file_size: 4321 };
const RECU = 'Document DOCX créé : Compte rendu.docx.';

function ecouterLeRetourEnBas() {
  const vus: string[][] = [];
  const ecouteur = () => {
    // Ce que contient le fil au moment où l'écran est ramené en bas.
    vus.push((useChatStore.getState().currentConversation()?.messages ?? []).map((m) => m.content));
  };
  window.addEventListener('therese:scroll-chat-bottom', ecouteur);
  return { vus, arreter: () => window.removeEventListener('therese:scroll-chat-bottom', ecouteur) };
}

describe('0.91 lot écran5 : le reçu d’une carte confirmée se voit sans recharger', () => {
  let ecoute: ReturnType<typeof ecouterLeRetourEnBas>;

  beforeEach(() => {
    useChatStore.setState({ conversations: [], currentConversationId: null });
    useChatStore.getState().createConversation();
    useToolConfirmationStore.setState({ pending: [], enCours: {} });
    vi.mocked(confirmTool).mockResolvedValue({
      status: 'executed', tool_name: 'generate_document', message_id: 'msg-recu-cr',
      result: RECU, skill_files: [FICHIER],
    } as Awaited<ReturnType<typeof confirmTool>>);
    ecoute = ecouterLeRetourEnBas();
  });

  afterEach(() => ecoute.arreter());

  it('document confirmé pendant qu’une seconde carte attend (Nadia) : le fil revient en bas sur le reçu', async () => {
    const fil = useChatStore.getState().currentConversationId!;
    useChatStore.getState().addMessage({ role: 'user', content: 'Prépare-moi un compte rendu de visite en Word.' }, fil);
    useToolConfirmationStore.getState().add({
      confirmation_id: 'doc-1', conversationId: fil, tool_name: 'generate_document',
      arguments: { format: 'docx', content: '# Compte rendu' },
    });
    useToolConfirmationStore.getState().add({
      confirmation_id: 'rdv-1', conversationId: fil, tool_name: 'create_calendar_event',
      arguments: { summary: 'Contre-visite', start: '2026-12-08T14:00:00', end: '2026-12-08T15:00:00' },
    });
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getAllByRole('button', { name: /Confirmer/ })[0]);

    await waitFor(() => expect(ecoute.vus.length).toBeGreaterThan(0));
    expect(ecoute.vus[0]).toContain(RECU);
    // La carte du rendez-vous attend toujours.
    expect(useToolConfirmationStore.getState().pending.map((c) => c.confirmation_id)).toEqual(['rdv-1']);
  });

  it('retour dans la conversation pendant la reprise (Camille) : confirmer ramène aussi en bas', async () => {
    const fil = useChatStore.getState().currentConversationId!;
    useChatStore.getState().addMessage({ role: 'user', content: 'Cherche puis fais un PowerPoint.' }, fil);
    useChatStore.getState().createConversation();
    useChatStore.getState().loadConversation(fil);
    useToolConfirmationStore.getState().add({
      confirmation_id: 'doc-2', conversationId: fil, tool_name: 'generate_document',
      arguments: { format: 'pptx', content: '# Aides' },
    });
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: /Confirmer/ }));

    await waitFor(() => expect(ecoute.vus.length).toBeGreaterThan(0));
    expect(ecoute.vus[0]).toContain(RECU);
  });

  it('le reçu d’une conversation quittée entre dans son fil sans déplacer celle qui est ouverte', async () => {
    const fil = useChatStore.getState().currentConversationId!;
    useToolConfirmationStore.getState().add({
      confirmation_id: 'doc-3', conversationId: fil, tool_name: 'generate_document',
      arguments: { format: 'docx', content: '# Compte rendu' },
    });
    render(<ToolConfirmationCard />);
    let liberer: (v: Awaited<ReturnType<typeof confirmTool>>) => void = () => undefined;
    vi.mocked(confirmTool).mockReturnValueOnce(new Promise((resolve) => { liberer = resolve; }));
    fireEvent.click(screen.getByRole('button', { name: /Confirmer/ }));
    useChatStore.getState().createConversation();
    liberer({
      status: 'executed', tool_name: 'generate_document', message_id: 'msg-recu-3',
      result: RECU, skill_files: [FICHIER],
    } as Awaited<ReturnType<typeof confirmTool>>);

    await waitFor(() => expect(
      useChatStore.getState().conversations.find((c) => c.id === fil)?.messages.map((m) => m.content),
    ).toContain(RECU));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(ecoute.vus).toEqual([]);
  });
});
