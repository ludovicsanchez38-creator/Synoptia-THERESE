import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useCommandsStore } from '../../stores/commandsStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { useStatusStore } from '../../stores/statusStore';
import { ChatInput } from './ChatInput';

const api = vi.hoisted(() => ({
  getLLMConfig: vi.fn(),
  createConversation: vi.fn(),
  streamMessage: vi.fn(),
  streamDeepResearch: vi.fn(),
}));

vi.mock('../../services/api', () => ({ ...api, ApiError: class ApiError extends Error {} }));
vi.mock('../../hooks/useAutosave', () => ({
  useAutosave: () => ({ saveDraft: vi.fn(), restoreDraft: () => '', clearDraft: vi.fn(), lastSavedAt: null }),
}));
vi.mock('../../hooks/useFileDrop', () => ({ useFileDrop: () => ({ isDragging: false }) }));
vi.mock('../files/DropZone', () => ({ InlineDropZone: () => null, FileChip: () => null }));
vi.mock('./ActionChips', () => ({ ActionChips: () => null }));
vi.mock('./VoiceDictationButton', () => ({ VoiceDictationButton: () => null }));

describe('BUG-139 : navigation locale depuis le composeur', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: vi.fn() });
    api.getLLMConfig.mockResolvedValue({
      provider: 'ollama',
      model: 'gemma4-tia:latest',
      available_models: ['gemma4-tia:latest'],
      available: true,
    });
    useStatusStore.setState({ connectionState: 'connected' });
    useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false, queuedPrompt: null });
    useCommandsStore.setState({ commands: [] });
    useNavigationStore.getState().retourAccueil();
  });

  it.each([
    ['/email', /^\/ouvrir email\b/i, 'email', 'clic'],
    ['/pipeline', /^\/ouvrir pipeline\b/i, 'crm', 'clic'],
    ['/crm', /^\/ouvrir pipeline\b/i, 'crm', 'clic'],
    ['/crm', /^\/ouvrir pipeline\b/i, 'crm', 'Entrée'],
  ] as const)('ouvre la vue proposée par %s via %s (%s, %s)', async (saisie, libelle, vue, geste) => {
    render(<ChatInput />);
    const champ = screen.getByTestId('chat-message-input');
    await waitFor(() => expect(champ).toBeEnabled());

    fireEvent.change(champ, { target: { value: saisie } });
    const suggestion = screen.getByRole('button', { name: libelle });
    if (geste === 'clic') fireEvent.click(suggestion);
    else fireEvent.keyDown(champ, { key: 'Enter', code: 'Enter' });

    expect(useNavigationStore.getState().activeView).toBe(vue);
    expect(champ).toHaveValue('');
    expect(api.createConversation).not.toHaveBeenCalled();
    expect(api.streamMessage).not.toHaveBeenCalled();
    expect(api.streamDeepResearch).not.toHaveBeenCalled();
  });
});
