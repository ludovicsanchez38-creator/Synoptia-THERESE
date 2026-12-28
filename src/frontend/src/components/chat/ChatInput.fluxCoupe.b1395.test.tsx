import * as consentements from '../../lib/consent';
/**
 * B-1395 (persona Zoé, cycle 13) : un flux coupé (rechargement, moteur
 * arrêté) écrivait l'exception brute du navigateur, « network error », comme
 * réponse de Thérèse. Le composeur passe désormais par messageDErreurDuFlux.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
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
vi.mock('../../hooks/useFileDrop', () => ({ useFileDrop: () => ({ isDragging: false }) }));
vi.mock('./SlashCommandsMenu', () => ({ SlashCommandsMenu: () => null, detectSlashCommand: () => false }));
vi.mock('./ActionChips', () => ({ ActionChips: () => null }));
vi.mock('../files/DropZone', () => ({ InlineDropZone: () => null, FileChip: () => null }));
vi.mock('./VoiceDictationButton', () => ({ VoiceDictationButton: () => null }));

import { ChatInput } from './ChatInput';

describe('ChatInput - une coupure du flux se dit en français (B-1395)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => undefined, removeItem: () => undefined, clear: () => undefined });
    apiMocks.getLLMConfig.mockResolvedValue({ provider: 'ollama', model: 'gemma4-tia:latest', available_models: [], available: true });
    useStatusStore.setState({ connectionState: 'connected' });
    usePanelStore.setState({ showSettings: false, requestedSettingsTab: null });
    useAccessibilityStore.setState({ showKeyboardHints: true });
    useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false, queuedPrompt: null } as never);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('garde la saisie commencée avant que la première carte arrive', async () => {
    let liberer!: () => void;
    const attente = new Promise<void>(resolve => { liberer = resolve; });
    apiMocks.streamMessage.mockImplementation(async function* () {
      await attente;
      yield { type: 'confirmation_required', conversation_id: 'conv-serveur',
        confirmation: { confirmation_id: 'attente', tool_name: 'create_contact', arguments: { first_name: 'Zoé' } } };
    });
    render(<ChatInput />);
    const champ = await screen.findByTestId('chat-message-input');
    fireEvent.change(champ, { target: { value: 'Ajoute Zoé.' } });
    fireEvent.keyDown(champ, { key: 'Enter' });
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledOnce());
    fireEvent.change(champ, { target: { value: 'Et son adresse' } });
    liberer();
    await waitFor(() => expect(useChatStore.getState().isStreaming).toBe(false));
    expect(champ).toHaveValue('Et son adresse');
  });

  it('la bulle de Thérèse ne contient pas « network error »', async () => {
    apiMocks.streamMessage.mockImplementation(async function* () {
      yield { type: 'text', content: '', conversation_id: 'conv-1' };
      throw new TypeError('network error');
    });
    render(<ChatInput />);
    const champ = await screen.findByTestId('chat-message-input');
    fireEvent.change(champ, { target: { value: 'Zoé : réponds juste OK.' } });
    fireEvent.keyDown(champ, { key: 'Enter' });

    await waitFor(() => {
      const messages = useChatStore.getState().conversations[0]?.messages ?? [];
      const reponse = messages.find((m) => m.role === 'assistant');
      expect(reponse?.content ?? '').toMatch(/^Réponse interrompue/);
    });
    const messages = useChatStore.getState().conversations[0]?.messages ?? [];
    expect(messages.some((m) => m.content.includes('network error'))).toBe(false);
  });

  // 0.94 : seul le forfait ChatGPT gardait le texte déjà lu ; ailleurs, une lettre presque finie s'effaçait devant l'erreur.
  it.each(['ollama', 'mistral'])('une coupure chez %s n’efface pas le texte déjà lu', async (provider) => {
    apiMocks.getLLMConfig.mockResolvedValue({ provider, model: 'modele-essai', available_models: ['modele-essai'], available: true });
    const accord = vi.spyOn(consentements, 'hasCloudConsent').mockReturnValue(true);
    apiMocks.streamMessage.mockImplementation(async function* () {
      yield { type: 'text', content: 'Voici tes impayés : Martin, Vidal', conversation_id: 'conv-1' };
      yield { type: 'text', content: '\n\nRéponse coupée : il en manque la fin.', conversation_id: 'conv-1' };
      yield { type: 'error', content: 'La connexion au service d’IA a été interrompue. Réessaie dans un instant.', conversation_id: 'conv-1' };
    });
    try {
      render(<ChatInput />);
      const champ = await screen.findByTestId('chat-message-input');
      fireEvent.change(champ, { target: { value: 'Qui me doit de l’argent ?' } });
      fireEvent.keyDown(champ, { key: 'Enter' });
      await waitFor(() => {
        const bulle = useChatStore.getState().conversations[0]?.messages.find((m) => m.role === 'assistant');
        expect(bulle?.content).toContain('a été interrompue');
        expect(bulle?.content).toContain('Voici tes impayés : Martin, Vidal');
        expect(bulle?.content).toContain('il en manque la fin');
      });
      // La question reste dans le champ, prête à repartir.
      expect(champ).toHaveValue('Qui me doit de l’argent ?');
    } finally {
      accord.mockRestore();
    }
  });

  it('garde le début et le motif de coupure du forfait dans la même bulle', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'chatgpt', model: 'gpt-6-sol', available_models: ['gpt-6-sol'], available: true,
      consent_provider: 'chatgpt-essai', consent_label: 'OpenAI via ton forfait ChatGPT',
    });
    const incomplet = 'La première observation';
    const avis = 'La réponse de ChatGPT a été interrompue. Réessaie si tu le souhaites.';
    apiMocks.streamMessage.mockImplementation(async function* () {
      yield { type: 'text', content: incomplet, conversation_id: 'conv-serveur' };
      yield { type: 'error', content: avis, conversation_id: 'conv-serveur' };
    });
    const accord = vi.spyOn(consentements, 'hasCloudConsent').mockReturnValue(true);
    try {
      render(<ChatInput />);
      await screen.findByText('Gérer mon utilisation');
      const champ = screen.getByTestId('chat-message-input');
      fireEvent.change(champ, { target: { value: 'Que puis-je observer ?' } });
      fireEvent.keyDown(champ, { key: 'Enter' });
      await waitFor(() => {
        const messages = useChatStore.getState().conversations[0]?.messages ?? [];
        const bulle = messages.find((m) => m.role === 'assistant');
        expect(bulle?.content).toContain(avis);
      });
      const messages = useChatStore.getState().conversations[0]?.messages ?? [];
      expect(messages.find((m) => m.role === 'assistant')?.content).toContain(incomplet);
      expect(champ).toHaveValue('Que puis-je observer ?');
      expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1);
      expect(apiMocks.setLLMConfig).not.toHaveBeenCalled();
    } finally {
      accord.mockRestore();
    }
  });

});
