import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { confirmTool } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

const options = [
  { id: 'un', montant: '400,00 €', date: '27/12/2026', extrait: 'J’ai encaissé 400 € hier', reste: '608,00 €' },
  { id: 'deux', montant: '608,00 €', date: '28/12/2026', extrait: 'Les 608 € promis pour aujourd’hui manquent toujours', reste: '400,00 €' },
];

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(confirmTool).mockResolvedValue({ status: 'executed', result: 'Enregistré.' } as never);
  useChatStore.setState({ currentConversationId: 'fil' });
  useToolConfirmationStore.setState({ pending: [], enCours: {} });
  useToolConfirmationStore.getState().add({
    confirmation_id: 'carte', conversationId: 'fil', tool_name: 'modifier_ou_annuler',
    arguments: {
      geste: 'modifier', element: 'Paiement de la facture FACT-2026-001 de Zoé', avant: 'Reste dû 1 008,00 €',
      _choix_versement: options,
    },
  });
});

it('attend un choix explicite, même au retour dans le fil', () => {
  const { unmount } = render(<ToolConfirmationCard />);
  expect(screen.getByText(/FACT-2026-001/)).toBeInTheDocument();
  expect(screen.getByText(/1 008,00/)).toBeInTheDocument();
  expect(screen.getByRole('group', { name: /Quel montant as-tu reçu/ })).toBeVisible();
  expect(screen.getAllByRole('radio', { checked: false })).toHaveLength(2);
  expect(screen.getByRole('button', { name: /Enregistrer/ })).toBeDisabled();
  fireEvent.click(screen.getByRole('radio', { name: /400,00 €.*27\/12\/2026.*encaissé/ }));
  expect(screen.getByRole('status')).toHaveTextContent(/400,00 €.*27\/12\/2026.*608,00 €/);
  unmount();
  render(<ToolConfirmationCard />);
  expect(screen.getAllByRole('radio', { checked: false })).toHaveLength(2);
  expect(screen.getByRole('button', { name: /Enregistrer/ })).toBeDisabled();
  expect(confirmTool).not.toHaveBeenCalled();
});

it('annule sans rien choisir', async () => {
  render(<ToolConfirmationCard />);
  fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
  await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('carte', false, { conversation_id: 'fil' }));
});

it.each([0, 1])('relit puis confirme le choix %s une seule fois', async (rang) => {
  render(<ToolConfirmationCard />);
  fireEvent.click(screen.getAllByRole('radio')[1 - rang]);
  const option = options[rang];
  fireEvent.click(screen.getByRole('radio', { name: new RegExp(option.extrait) }));
  const bilan = screen.getByRole('status');
  expect(bilan).toHaveTextContent(option.reste);
  expect(bilan).toHaveTextContent(option.date);
  expect(confirmTool).not.toHaveBeenCalled();
  const bouton = screen.getByRole('button', { name: 'Enregistrer ' + option.montant });
  expect(bouton).toHaveAccessibleDescription(bilan.textContent!);
  fireEvent.click(bouton);
  fireEvent.click(bouton);
  await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('carte', true, {
    conversation_id: 'fil', choix_versement: option.id,
  }));
  expect(confirmTool).toHaveBeenCalledOnce();
});
