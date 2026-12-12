/**
 * Tour 11 (relecture 10) : l'avis s'affiche avec le message, la copie ne
 * reprend que le contenu, et le rechargement le relit dans `extra_data`.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { MessageBubble } from './MessageBubble';
import { formatMessageFromResponse } from '../../hooks/useConversationSync';

const AVIS = '*(1 ancienne préférence ou correction attend ta confirmation dans Mémoire.)*';

it('affiche l’avis hors du contenu et ne le copie pas', async () => {
  const ecrire = vi.fn().mockResolvedValue(undefined);
  Object.assign(navigator, { clipboard: { writeText: ecrire } });
  render(<MessageBubble message={{ id: 'm1', role: 'assistant', content: 'Bonjour Paul,', timestamp: new Date(), avis: [AVIS] }} />);
  expect(screen.getByRole('note')).toHaveTextContent('1 ancienne préférence ou correction attend ta confirmation dans Mémoire.');
  fireEvent.click(screen.getByTitle('Copier le message'));
  await waitFor(() => expect(ecrire).toHaveBeenCalledWith('Bonjour Paul,'));
});

it('relit les avis conservés à part au rechargement', () => {
  const message = formatMessageFromResponse({
    id: 'm1', conversation_id: 'c', role: 'assistant', content: 'Bonjour Paul,', created_at: '2026-10-30T10:00:00Z',
    extra_data: JSON.stringify({ avis: [AVIS], provenance_documents: 'sans_document' }),
  } as never);
  expect(message.content).toBe('Bonjour Paul,');
  expect(message.avis).toEqual([AVIS]);
});

it('montre l’attente jusqu’au premier texte et conserve les avis durables (j-lite-127)', () => {
  const message = {
    id: 'm1', role: 'assistant' as const, timestamp: new Date(), content: '', isStreaming: true,
    avis: [AVIS], avisAttente: 'Le modèle local tarde à répondre.',
  };
  const { rerender } = render(<MessageBubble message={message} />);
  expect(screen.getByRole('note')).toHaveTextContent(message.avisAttente);
  rerender(<MessageBubble message={{ ...message, content: 'OK.' }} />);
  expect(screen.getByRole('note')).not.toHaveTextContent(message.avisAttente);
  expect(screen.getByRole('note')).toHaveTextContent(AVIS);
  rerender(<MessageBubble message={{ ...message, content: 'OK.', isStreaming: false }} />);
  expect(screen.getByRole('note')).not.toHaveTextContent(message.avisAttente);
  expect(screen.getByRole('note')).toHaveTextContent(AVIS);
});

it('retire aussi l’attente quand le flux est arrêté avant le premier mot (j-lite-127)', () => {
  const message = {
    id: 'm2', role: 'assistant' as const, timestamp: new Date(), content: '', isStreaming: true,
    avisAttente: 'Le modèle local tarde à répondre.',
  };
  const { rerender } = render(<MessageBubble message={message} />);
  expect(screen.getByRole('note')).toHaveTextContent(message.avisAttente);
  rerender(<MessageBubble message={{ ...message, isStreaming: false }} />);
  expect(screen.queryByRole('note')).toBeNull();
});
