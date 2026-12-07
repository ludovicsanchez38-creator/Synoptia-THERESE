/**
 * 0.91 (lot cartes, persona Camille) : une carte de questions suivie d'une
 * réponse de THÉRÈSE (reprise après une carte confirmée) reste utilisable ;
 * elle ne se fige qu'après un message de la personne, et dit alors pourquoi.
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { EVENEMENT_REPONDRE_QUESTIONS } from '../../lib/questionsTherese';
import { MessageBubble } from './MessageBubble';

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, downloadSkillFile: vi.fn(), fetchImageObjectUrl: vi.fn() };
});

const BLOC = 'Quelques précisions.\n\n```questions\n[{"intitule": "Quel angle ?", "choix": ["Aides", "Coûts"]}, {"intitule": "Combien de diapositives ?", "choix": ["6", "10"]}]\n```';

function messageAssistant(contenu: string) {
  useChatStore.setState({ conversations: [], currentConversationId: null });
  useChatStore.getState().createConversation();
  const id = useChatStore.getState().addMessage({ role: 'assistant', content: contenu });
  return useChatStore.getState().currentConversation()!.messages.find((m) => m.id === id)!;
}

const ecouteur = vi.fn();
afterEach(() => { window.removeEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur); ecouteur.mockReset(); });

it('après une réponse de THÉRÈSE (reprise), les questions s’envoient encore', () => {
  window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur);
  const message = messageAssistant(BLOC);
  useChatStore.getState().addMessage({ role: 'assistant', content: 'Recherches faites, valide la carte.' });
  render(<MessageBubble message={message} />);
  fireEvent.click(screen.getByRole('button', { name: 'Aides' }));
  fireEvent.click(screen.getByRole('button', { name: '6' }));
  const envoyer = screen.getByRole('button', { name: 'Envoyer les réponses' });
  expect(envoyer).toBeEnabled();
  fireEvent.click(envoyer);
  expect(ecouteur).toHaveBeenCalledTimes(1);
});

it('après un message de la personne, la carte figée le dit au lieu d’un bouton grisé', () => {
  const message = messageAssistant(BLOC);
  useChatStore.getState().addMessage({ role: 'user', content: 'Fais au plus simple' });
  render(<MessageBubble message={message} />);
  expect(screen.getByRole('button', { name: 'Aides' })).toBeDisabled();
  expect(screen.queryByRole('button', { name: 'Envoyer les réponses' })).toBeNull();
  expect(screen.getByText(/La conversation a continué/)).toBeInTheDocument();
});
