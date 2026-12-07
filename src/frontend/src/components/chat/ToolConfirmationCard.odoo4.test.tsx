/**
 * Lot odoo4 (essai Odoo 18, 07/12/2026) : la carte d'Odoo montrait
 * « Confirmer l’outil « search_records » d’un connecteur », l'identifiant
 * `0fc69b51__search_records` et un domaine JSON ; un échec disait seulement
 * « Vérifie son accès ».
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { confirmTool } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { MessageBubble } from './MessageBubble';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));
vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, downloadSkillFile: vi.fn(), fetchImageObjectUrl: vi.fn() };
});

const ARGS = {
  model: 'res.partner', domain: [['name', 'ilike', 'Gemini Furniture']],
  _resume_ecran: 'Chercher dans Odoo : contacts dont le nom contient Gemini Furniture',
};

describe('lot odoo4 : Odoo en mots de dirigeant', () => {
  beforeEach(() => {
    useChatStore.setState({ conversations: [], currentConversationId: null });
    useChatStore.getState().createConversation();
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('la carte se lit en une phrase, le détail technique reste accessible', () => {
    const fil = useChatStore.getState().currentConversationId!;
    useToolConfirmationStore.getState().add({
      confirmation_id: 'o-1', conversationId: fil, tool_name: '0fc69b51__search_records', arguments: ARGS,
    });
    const { container } = render(<ToolConfirmationCard />);
    expect(screen.getByText('Chercher dans Odoo : contacts dont le nom contient Gemini Furniture')).toBeInTheDocument();
    expect(screen.queryByText(/Confirmer l’outil « search_records »/)).toBeNull();
    const details = container.querySelector('details');
    expect(details?.querySelector('summary')?.textContent).toBe('Détail technique');
    // Rien de ce qui part n'est caché : nom complet de l'outil et arguments, repliés.
    expect(details?.textContent).toContain('0fc69b51__search_records');
    expect(details?.textContent).toContain('Gemini Furniture');
    expect(details?.textContent).not.toContain('_resume_ecran');
  });

  it('sans phrase du moteur, la carte d’un connecteur reste celle d’avant', () => {
    const fil = useChatStore.getState().currentConversationId!;
    useToolConfirmationStore.getState().add({
      confirmation_id: 'o-2', conversationId: fil, tool_name: '43731338__outil', arguments: { actif: true },
    });
    const { container } = render(<ToolConfirmationCard />);
    expect(screen.getByText('Confirmer l’outil « outil » d’un connecteur')).toBeInTheDocument();
    expect(container.querySelector('details')).toBeNull();
  });

  it('un échec dit sa cause et garde le message d’origine, inerte, sous « Détail technique »', async () => {
    const fil = useChatStore.getState().currentConversationId!;
    vi.mocked(confirmTool).mockResolvedValue({
      status: 'refused', tool_name: '0fc69b51__search_records',
      result: 'Odoo a refusé l’accès : l’utilisateur Odoo de THÉRÈSE n’a pas le droit.',
      detail_technique: 'Access denied: <b>purchase.order</b> [lien](https://exemple.invalid)',
    });
    useToolConfirmationStore.getState().add({
      confirmation_id: 'o-3', conversationId: fil, tool_name: '0fc69b51__search_records', arguments: ARGS,
    });
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: /Confirmer/ }));
    await waitFor(() => expect(useChatStore.getState().currentConversation()?.messages.length).toBe(1));
    const message = useChatStore.getState().currentConversation()!.messages[0];
    expect(message.detailTechnique).toContain('Access denied');
    const { container } = render(<MessageBubble message={message} />);
    const detail = container.querySelector('[data-testid="detail-technique"]');
    expect(detail?.textContent).toBe('Access denied: <b>purchase.order</b> [lien](https://exemple.invalid)');
    expect(detail?.querySelector('b, a')).toBeNull();
    expect(screen.getByText('Détail technique')).toBeInTheDocument();
  });
});
