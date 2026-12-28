/** 0.93 : la carte dit en mots ce qui sera programmé ou surveillé. */
import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

function carte(tool_name: string, args: Record<string, unknown>) {
  useChatStore.setState({ currentConversationId: 'fil' });
  useToolConfirmationStore.setState({ pending: [] });
  useToolConfirmationStore.getState().add({ confirmation_id: 'c', conversationId: 'fil', tool_name, arguments: args });
  return render(<ToolConfirmationCard />);
}

it('un mail avec réponse attendue montre la date en toutes lettres', () => {
  const { container } = carte('send_email', { to: 'a@example.test', subject: 'Devis', body: 'Bonjour', prevenir_sans_reponse_le: '2026-12-25' });
  expect(container).toHaveTextContent('Me prévenir sans réponse le');
  expect(container).toHaveTextContent('vendredi 25 décembre 2026');
});

it('un point et un rappel se lisent sans code', () => {
  const { container, unmount } = carte('programmer', { type: 'point', heure: '08:00', jours: '12345' });
  expect(screen.getByText('Confirmer la programmation')).toBeInTheDocument();
  expect(container).toHaveTextContent('Point du jour qui revient');
  expect(container).toHaveTextContent('du lundi au vendredi');
  unmount();
  const rappel = carte('programmer', { type: 'rappel', heure: '14:00', date: '2026-12-22', texte: 'Rappeler le meunier' }).container;
  expect(rappel).toHaveTextContent('mardi 22 décembre 2026');
  expect(rappel).toHaveTextContent('Rappeler le meunier');
});

it('montre le mail à surveiller et son compte avant accord', () => {
  const { container } = carte('programmer', {
    type: 'alerte_sans_reponse', date: '2026-12-29', destinataire: 'berengere@example.test',
    mail_suivi: '« Choix du tissu », envoyé le 22 décembre depuis atelier@example.test',
  });
  expect(container).toHaveTextContent('Mail à surveiller');
  expect(container).toHaveTextContent('Choix du tissu');
  expect(container).toHaveTextContent('atelier@example.test');
  expect(container).toHaveTextContent('berengere@example.test');
  expect(container).toHaveTextContent('mardi 29 décembre 2026');
  expect(container).not.toHaveTextContent('mail_suivi');
});
