import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { useStatusStore } from '../../stores/statusStore';
import { ChatInput } from './ChatInput';

const api = vi.hoisted(() => ({
  getLLMConfig: vi.fn(),
  streamMessage: vi.fn(),
}));
vi.mock('../../services/api', () => ({ ...api, ApiError: class ApiError extends Error {} }));
vi.mock('../../lib/consent', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../lib/consent')>(),
  hasCloudConsent: () => true,
}));

beforeEach(() => {
  vi.clearAllMocks();
  api.getLLMConfig.mockResolvedValue({ provider: 'openrouter', model: 'openai/gpt-oss-120b', available: true });
  useStatusStore.setState({ connectionState: 'connected' });
  useChatStore.setState({
    conversations: [{
      id: 'fil', title: 'Conversation', messages: [], synced: true,
      createdAt: new Date(), updatedAt: new Date(),
    }],
    currentConversationId: 'fil', isStreaming: false, queuedPrompt: null,
  });
});

it('attend avant de relancer avec la même demande et une seule réponse dans le fil', async () => {
  api.streamMessage.mockImplementationOnce(async function* () {
    yield {
      type: 'error', content: 'Trop de requêtes sur OpenRouter. Patiente avant de réessayer.',
      conversation_id: 'fil', message_id: 'source', retry_after_seconds: 1,
    };
  }).mockImplementationOnce(async function* () {
    yield { type: 'text', content: 'Relance prête.', conversation_id: 'fil' };
    yield { type: 'done', conversation_id: 'fil' };
  });
  render(<ChatInput />);
  const champ = await screen.findByTestId('chat-message-input');
  await waitFor(() => expect(champ).toBeEnabled());
  fireEvent.change(champ, { target: { value: 'Prépare une relance.' } });
  fireEvent.click(screen.getByTestId('chat-send-btn'));

  expect(await screen.findByText(/Trop de requêtes sur OpenRouter/)).toBeVisible();
  const bouton = screen.getByRole('button', { name: 'Relancer la réponse' });
  expect(bouton).toBeDisabled();
  fireEvent.keyDown(champ, { key: 'Enter' });
  expect(api.streamMessage).toHaveBeenCalledTimes(1);
  await waitFor(() => expect(bouton).toBeEnabled(), { timeout: 2500 });
  fireEvent.click(bouton);
  await waitFor(() => expect(useChatStore.getState().currentConversation()?.messages.map((m) => m.content))
    .toEqual(['Prépare une relance.', 'Relance prête.']));
  expect(api.streamMessage.mock.calls[1][0]).toMatchObject({ resume_message_id: 'source', conversation_id: 'fil' });
});
