/** 0.93 : des congés du 26 au 3 se lisent en jours sur la carte, pas de minuit à minuit. */
import { render } from '@testing-library/react';
import { expect, it } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

function carte(start: string, end: string, plus: Record<string, unknown> = {}) {
  useChatStore.setState({ currentConversationId: 'fil' });
  useToolConfirmationStore.setState({ pending: [] });
  useToolConfirmationStore.getState().add({
    confirmation_id: 'c', conversationId: 'fil', tool_name: 'create_calendar_event', arguments: { summary: 'Congés', start, end, ...plus },
  });
  return render(<ToolConfirmationCard />).container;
}

it('de minuit à minuit, la carte nomme le premier et le dernier jour', () => {
  const rendu = carte('2026-12-25T23:00:00Z', '2027-01-03T23:00:00Z');
  expect(rendu).toHaveTextContent('Journée entière : du samedi 26 décembre 2026 au dimanche 3 janvier 2027');
  expect(rendu).not.toHaveTextContent('00:00');
});

it('une seule journée, même en été', () => {
  expect(carte('2027-07-13T22:00:00Z', '2027-07-14T22:00:00Z')).toHaveTextContent('Journée entière : mercredi 14 juillet 2027');
});

it('un rendez-vous garde ses heures', () => {
  const rendu = carte('2027-01-12T16:00:00Z', '2027-01-12T17:00:00Z');
  expect(rendu).toHaveTextContent('17:00');
  expect(rendu).not.toHaveTextContent('Journée entière');
});

it('tirée d’un document, la carte à cocher nomme aussi le dernier jour compris', () => {
  const rendu = carte('2027-01-03T23:00:00Z', '2027-01-08T23:00:00Z', {
    _champs_a_valider: ['summary', 'start', 'end'], _documents_d_origine: ['planning.docx'], _provenance_documents: 'documents',
  });
  expect(rendu).toHaveTextContent('Début : lundi 4 janvier 2027');
  expect(rendu).toHaveTextContent('Fin : vendredi 8 janvier 2027');
  expect(rendu).not.toHaveTextContent('00:00');
});
