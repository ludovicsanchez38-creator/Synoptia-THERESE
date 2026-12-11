/** 17 octies (0.91) : un bloc ```questions devient une carte ; sans bloc, rien ne change. */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { EVENEMENT_REPONDRE_QUESTIONS } from '../../lib/questionsTherese';
import { MessageBubble } from './MessageBubble';

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, downloadSkillFile: vi.fn(), fetchImageObjectUrl: vi.fn() };
});

const BLOC = 'Il me faut une précision.\n\n```questions\n[{"intitule": "Quel format ?", "choix": ["Word", "PowerPoint", "Excel"]}]\n```';

function messageAssistant(contenu: string) {
  useChatStore.setState({ conversations: [], currentConversationId: null });
  useChatStore.getState().createConversation();
  const id = useChatStore.getState().addMessage({ role: 'assistant', content: contenu });
  return useChatStore.getState().currentConversation()!.messages.find((m) => m.id === id)!;
}

const ecouteur = vi.fn();
afterEach(() => { window.removeEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur); ecouteur.mockReset(); });

it('affiche la carte à la place du bloc, et un clic envoie la réponse', () => {
  window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur);
  render(<MessageBubble message={messageAssistant(BLOC)} />);
  expect(screen.getByRole('group', { name: 'Questions de THÉRÈSE' })).toBeInTheDocument();
  expect(screen.getByText('Il me faut une précision.')).toBeInTheDocument();
  expect(screen.queryByText(/"intitule"/)).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Excel' }));
  expect(ecouteur).toHaveBeenCalledTimes(1);
  expect((ecouteur.mock.calls[0][0] as CustomEvent<string>).detail).toBe('Excel');
});

it('sans bloc questions, le message s’affiche comme avant', () => {
  render(<MessageBubble message={messageAssistant('1. Quel format ?\n2. Quel titre ?')} />);
  expect(screen.queryByRole('group', { name: 'Questions de THÉRÈSE' })).toBeNull();
  expect(screen.getByText('Quel format ?')).toBeInTheDocument();
});

it('0.91 (Karim) : un bloc questions vide ne montre ni carte ni code, et le gras se rend', () => {
  const { container } = render(<MessageBubble message={messageAssistant(
    'Voici les infos demandées.\n\n```questions\n{"questions": []}\n```\n\nJ’ai préparé le classeur **Planning**.',
  )} />);
  expect(screen.queryByRole('group', { name: 'Questions de THÉRÈSE' })).toBeNull();
  expect(screen.queryByText(/"questions"/)).toBeNull();
  expect(container.querySelector('pre')).toBeNull();
  expect(container.querySelector('strong')?.textContent).toBe('Planning');
});

it('la carte se fige quand la conversation a continué', () => {
  const message = messageAssistant(BLOC);
  useChatStore.getState().addMessage({ role: 'user', content: 'Word' });
  render(<MessageBubble message={message} />);
  expect(screen.getByRole('button', { name: 'Word' })).toBeDisabled();
});

it('pendant le flux, le bloc en cours d’écriture ne s’affiche pas en JSON brut', () => {
  const message = { ...messageAssistant(BLOC), isStreaming: true };
  render(<MessageBubble message={message} />);
  expect(screen.getByText('Il me faut une précision.')).toBeInTheDocument();
  expect(screen.queryByText(/intitule/)).toBeNull();
});

it('le bouton Copier rend les questions en texte lisible, jamais le JSON du bloc', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  render(<MessageBubble message={messageAssistant(BLOC)} />);
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: /copier/i })); });
  expect(writeText).toHaveBeenCalledWith('Il me faut une précision.\n\n- Quel format ? (Word, PowerPoint, Excel)');
});

it('copie sans interprétation le JSON fourni par l’utilisateur avec ses sources', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  const exemple = '- Emplacement réservé [sources/stand.md]\n\n```json\n'
    + '{"questions":[{"intitule":"Où ?","choix":["Adresse","Nom"]}]}\n```';
  const message = { ...messageAssistant(exemple), role: 'user' as const };
  render(<MessageBubble message={message} />);
  expect(screen.queryByRole('group', { name: 'Questions de THÉRÈSE' })).toBeNull();
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: /copier/i })); });
  expect(writeText).toHaveBeenCalledWith(exemple);
});
