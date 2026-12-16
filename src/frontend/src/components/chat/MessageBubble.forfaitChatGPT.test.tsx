import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { MessageBubble } from './MessageBubble';
import type { Message } from '../../stores/chatStore';

it('distingue la consommation du forfait de la facture API du même modèle', () => {
  const message: Message = {
    id: 'rep', role: 'assistant', timestamp: new Date(), content: 'Réponse de la lune',
    usage: { provider: 'chatgpt', input_tokens: 60, output_tokens: 5, model: 'gpt-6.2-sol' },
  };
  const { container, rerender } = render(<MessageBubble message={message} />);
  expect(screen.getByText('Forfait ChatGPT')).toBeInTheDocument();
  expect(container).toHaveTextContent('65 tokens');
  expect(container).not.toHaveTextContent(/[$€]|tarif inconnu/);
  rerender(<MessageBubble message={{ ...message, provider: 'openai', usage: {
    provider: 'openai', input_tokens: 60, output_tokens: 5, model: 'gpt-6.2-sol', cost_eur: 1.5,
  } }} />);
  expect(screen.queryByText('Forfait ChatGPT')).toBeNull();
  expect(container).toHaveTextContent(/1[,.]50/);
});
