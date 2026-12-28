import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { confirmTool } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({
  confirmTool: vi.fn().mockResolvedValue({ status: 'executed', tool_name: 'send_email', result: 'Envoi simulé' }),
}));

const liste = Array.from({ length: 10 }, (_, n) => `client${n}@exemple.test`);

function proposer(destinataires: Record<string, unknown>, id = 'lettre') {
  useToolConfirmationStore.getState().add({
    confirmation_id: id, conversationId: 'atelier', tool_name: 'send_email',
    arguments: { ...destinataires, subject: 'Ouverture', body: 'Demain à 9 h.' },
  });
}

describe('Visibilité des adresses avant envoi', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({ currentConversationId: 'atelier' });
    useToolConfirmationStore.setState({ pending: [], enCours: {} });
  });

  it.each([
    { to: liste.join(', ') },
    { to: liste },
    { to: liste.join(' ; ') },
    { to: liste[0], cc: liste.slice(1).join(', ') },
  ])('attend un choix pour les dix adresses visibles, cas %#', async adresses => {
    proposer(adresses);
    render(<ToolConfirmationCard />);
    const envoi = screen.getByRole('button', { name: 'Envoyer' });
    expect(envoi).toBeDisabled();
    fireEvent.click(envoi);
    expect(confirmTool).not.toHaveBeenCalled();
    const choix = screen.getByRole('checkbox', { name: /10 adresses/ });
    expect(choix).not.toBeChecked();
    for (const adresse of liste) expect(document.body).toHaveTextContent(adresse);
    fireEvent.click(choix);
    expect(envoi).toBeEnabled();
    fireEvent.click(choix);
    expect(envoi).toBeDisabled();
    fireEvent.click(choix);
    fireEvent.click(envoi);
    await waitFor(() => expect(confirmTool).toHaveBeenCalledWith(
      'lettre', true, expect.objectContaining({ conversation_id: 'atelier', accord_adresses_visibles: true }),
    ));
    expect(confirmTool).toHaveBeenCalledTimes(1);
  });

  it('ne transmet aucun accord lors de l’annulation', async () => {
    proposer({ to: liste });
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('lettre', false, expect.not.objectContaining({
      accord_adresses_visibles: true,
    })));
  });

  it.each([
    { to: liste[0] },
    { to: '', _cci_ecran: { nombre: 10, adresses: liste, sans_adresse: [] } },
  ])('ne demande rien de plus pour une adresse ou une copie cachée', adresses => {
    proposer(adresses);
    render(<ToolConfirmationCard />);
    expect(screen.queryByRole('checkbox')).toBeNull();
    expect(screen.getByRole('button', { name: 'Envoyer' })).toBeEnabled();
  });
});

describe('Visibilité quand la pièce du mail n’est pas encore vérifiée', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({ currentConversationId: 'atelier' });
    useToolConfirmationStore.setState({ pending: [], enCours: {} });
  });

  it('ne propose ni envoi ni accord pour les deux adresses avant de retrouver la pièce', () => {
    proposer({ to: liste.slice(0, 2), attachments: ['tarifs.pdf'] });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('tarifs.pdf')).toBeVisible();
    expect(screen.queryByRole('button', { name: /Envoyer|Confirmer/i })).toBeNull();
    expect(screen.queryByRole('checkbox', { name: /adresses/ })).toBeNull();
    expect(screen.getByRole('button', { name: 'Annuler' })).toBeEnabled();
    expect(confirmTool).not.toHaveBeenCalled();
  });
});
