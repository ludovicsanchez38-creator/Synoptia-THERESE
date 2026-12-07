/** 17 octies (0.91) : une réponse cliquée dans la carte des questions part comme un message tapé. */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { usePanelStore } from '../../stores/panelStore';
import { useStatusStore } from '../../stores/statusStore';
import { useAccessibilityStore } from '../../stores/accessibilityStore';

const apiMocks = vi.hoisted(() => ({
  getLLMConfig: vi.fn(),
  setLLMConfig: vi.fn(),
  streamMessage: vi.fn(),
  streamDeepResearch: vi.fn(),
  indexFile: vi.fn(),
  cancelGeneration: vi.fn(),
  createConversation: vi.fn().mockResolvedValue({ id: 'conv-serveur', title: 'Nouvelle conversation' }),
}));
vi.mock('../../services/api', () => ({ ...apiMocks, ApiError: class ApiError extends Error { status = 500; } }));
const variablesMocks = vi.hoisted(() => ({ previewVariables: vi.fn() }));
vi.mock('../../services/api/variables', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ...variablesMocks,
}));
vi.mock('../../hooks/useFileDrop', () => ({ useFileDrop: () => ({ isDragging: false }) }));
vi.mock('./SlashCommandsMenu', () => ({ SlashCommandsMenu: () => null, detectSlashCommand: () => false }));
vi.mock('./ActionChips', () => ({ ActionChips: () => null }));
vi.mock('../files/DropZone', () => ({ InlineDropZone: () => null, FileChip: () => null }));
vi.mock('./VoiceDictationButton', () => ({ VoiceDictationButton: () => null }));

import { ChatInput } from './ChatInput';
import { repondreAuxQuestions } from '../../lib/questionsTherese';

const conversation = (id: string, title: string) => ({
  id, title, messages: [], messageCount: 2, createdAt: new Date(), updatedAt: new Date(), synced: true,
});

function champ() {
  return screen.getByTestId('chat-message-input') as HTMLTextAreaElement;
}

describe('17 octies : réponse aux questions de Thérèse', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const stockage: Record<string, string> = {};
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => stockage[k] ?? null,
      setItem: (k: string, v: string) => { stockage[k] = v; },
      removeItem: (k: string) => { delete stockage[k]; },
      clear: () => { for (const k of Object.keys(stockage)) delete stockage[k]; },
    });
    apiMocks.getLLMConfig.mockResolvedValue({ provider: 'ollama', model: 'qwen3:8b', available_models: [], available: true });
    apiMocks.streamMessage.mockImplementation(async function* () { /* aucun événement */ });
    variablesMocks.previewVariables.mockImplementation(async (texte: string) => ({ resolved: texte, unknown: [], errors: [], variables_revision: 'r1' }));
    useStatusStore.setState({ connectionState: 'connected' });
    usePanelStore.setState({ showSettings: false, requestedSettingsTab: null });
    useAccessibilityStore.setState({ showKeyboardHints: true });
    useChatStore.setState({
      conversations: [conversation('orion', 'Orion')],
      currentConversationId: 'orion', isStreaming: false, queuedPrompt: null,
    } as never);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('la réponse cliquée est envoyée une fois, avec son texte', async () => {
    render(<ChatInput />);
    await screen.findByTestId('chat-message-input');
    await act(async () => { await Promise.resolve(); });
    await act(async () => {
      repondreAuxQuestions('Quel format ? Word\nQuel titre ? Bilan 2026');
      await new Promise((r) => setTimeout(r, 300));
    });
    expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(apiMocks.streamMessage.mock.calls[0])).toContain('Quel format ? Word\\nQuel titre ? Bilan 2026');
  });

  it('une réponse vide ne part pas', async () => {
    render(<ChatInput />);
    await screen.findByTestId('chat-message-input');
    await act(async () => { await Promise.resolve(); });
    await act(async () => {
      repondreAuxQuestions('   ');
      await new Promise((r) => setTimeout(r, 200));
    });
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    expect(champ().value).toBe('');
  });

  it('un brouillon en cours n’est jamais écrasé : la réponse ne part pas et la carte le sait', async () => {
    render(<ChatInput />);
    await screen.findByTestId('chat-message-input');
    await act(async () => { await Promise.resolve(); });
    fireEvent.change(champ(), { target: { value: 'Mon brouillon important' } });
    let envoye = true;
    await act(async () => {
      envoye = repondreAuxQuestions('Word');
      await new Promise((r) => setTimeout(r, 200));
    });
    expect(envoye).toBe(false);
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    expect(champ().value).toBe('Mon brouillon important');
  });
});
