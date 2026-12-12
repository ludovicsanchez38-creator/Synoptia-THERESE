import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useVoiceRecorder, type RecordingState } from '../../hooks/useVoiceRecorder';
import { repondreAuxQuestions } from '../../lib/questionsTherese';
import { useChatStore } from '../../stores/chatStore';
import { useStatusStore } from '../../stores/statusStore';
import { ChatInput } from './ChatInput';

const api = vi.hoisted(() => ({
  getLLMConfig: vi.fn(),
  streamMessage: vi.fn(),
  streamDeepResearch: vi.fn(),
}));
vi.mock('../../services/api', () => ({ ...api, ApiError: class ApiError extends Error {} }));
vi.mock('../../hooks/useFileDrop', () => ({ useFileDrop: () => ({ isDragging: false }) }));
vi.mock('./SlashCommandsMenu', () => ({ SlashCommandsMenu: () => null, detectSlashCommand: () => false }));
vi.mock('./ActionChips', () => ({ ActionChips: () => null }));
vi.mock('../../hooks/useVoiceRecorder', () => ({ useVoiceRecorder: vi.fn() }));
vi.mock('../../services/api/voice', () => ({
  needsVoiceCloudConsent: vi.fn().mockResolvedValue(false),
  VOICE_CLOUD_PROVIDER: 'Groq',
}));

function micro(state: RecordingState) {
  const etat = {
    state, isRecording: state === 'recording', isProcessing: state === 'processing',
    elapsedSeconds: 0, error: null, pluginReady: true,
    startRecording: vi.fn(), stopRecording: vi.fn(), toggleRecording: vi.fn(), cancelProcessing: vi.fn(),
  };
  vi.mocked(useVoiceRecorder).mockReturnValue(etat);
  return etat;
}

const champ = () => screen.getByTestId('chat-message-input');
const envoyer = () => screen.getByTestId('chat-send-btn');
const debut = 'Crée-moi une tâche : rappeler Claire Rossi';
const fin = 'jeudi 10 décembre avant midi pour la visite.';

describe('Dictée dans la saisie de la conversation', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    micro('idle');
    const stockage = new Map<string, string>();
    vi.stubGlobal('localStorage', {
      getItem: (cle: string) => stockage.get(cle) ?? null,
      setItem: (cle: string, texte: string) => stockage.set(cle, texte),
      removeItem: (cle: string) => stockage.delete(cle),
    });
    api.getLLMConfig.mockResolvedValue({ provider: 'ollama', model: 'qwen3:8b', available_models: [], available: true });
    api.streamMessage.mockImplementation(async function* () { yield { type: 'done' }; });
    useStatusStore.setState({ connectionState: 'connected' });
    useChatStore.setState({
      conversations: ['visite', 'mandats'].map((id) => ({
        id, title: id, messages: [], messageCount: 0, createdAt: new Date(), updatedAt: new Date(), synced: true,
      })),
      currentConversationId: 'visite', isStreaming: false, queuedPrompt: null,
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it('attend la fin de la dictée avant d’envoyer la date du rappel avec la demande', async () => {
    const { rerender } = render(<ChatInput />);
    await waitFor(() => expect(champ()).toBeEnabled());
    fireEvent.change(champ(), { target: { value: debut } });
    expect(envoyer()).toBeEnabled();
    for (const etape of ['recording', 'processing'] as const) {
      micro(etape);
      rerender(<ChatInput />);
      expect(envoyer()).toBeDisabled();
      expect(screen.getByRole('button', { name: 'Lancer une recherche approfondie' })).toBeDisabled();
      fireEvent.keyDown(champ(), { key: 'Enter' });
      fireEvent.click(envoyer());
      expect(api.streamMessage).not.toHaveBeenCalled();
      expect(champ()).toHaveValue(debut);
    }
    act(() => vi.mocked(useVoiceRecorder).mock.lastCall?.[0]?.onTranscript?.(fin));
    micro('idle');
    rerender(<ChatInput />);
    expect(champ()).toHaveValue(debut + ' ' + fin);
    expect(api.streamMessage).not.toHaveBeenCalled();
    expect(envoyer()).toBeEnabled();
    fireEvent.keyDown(champ(), { key: 'Enter' });
    await waitFor(() => expect(api.streamMessage).toHaveBeenCalledTimes(1));
    expect(api.streamMessage.mock.calls[0][0].message).toBe(debut + ' ' + fin);
  });

  it('réserve la saisie dès l’ouverture du micro, sans figer la carte de questions', async () => {
    let terminer!: () => void;
    const ouverture = new Promise<void>((resolve) => { terminer = resolve; });
    const etat = micro('idle');
    etat.toggleRecording.mockReturnValue(ouverture);
    render(<ChatInput />);
    const bouton = screen.getByTestId('chat-voice-btn');
    await waitFor(() => expect(bouton).toBeEnabled());
    fireEvent.click(bouton);
    await waitFor(() => expect(etat.toggleRecording).toHaveBeenCalledTimes(1));
    act(() => { expect(repondreAuxQuestions('Jeudi 17 décembre')).toBe(false); });
    expect(champ()).toHaveValue('');
    expect(api.streamMessage).not.toHaveBeenCalled();
    await act(async () => terminer());
    act(() => { expect(repondreAuxQuestions('Jeudi 17 décembre')).toBe(true); });
    await waitFor(() => expect(api.streamMessage).toHaveBeenCalledTimes(1));
  });

  it.each(['', debut])('retrouve tout le brouillon dicté en revenant dans le fil, début saisi « %s »', async (saisi) => {
    render(<ChatInput />);
    await waitFor(() => expect(champ()).toBeEnabled());
    if (saisi) fireEvent.change(champ(), { target: { value: saisi } });
    act(() => vi.mocked(useVoiceRecorder).mock.lastCall?.[0]?.onTranscript?.(fin));
    const complet = [saisi, fin].filter(Boolean).join(' ');
    expect(champ()).toHaveValue(complet);
    act(() => useChatStore.setState({ currentConversationId: 'mandats' }));
    expect(champ()).toHaveValue('');
    fireEvent.change(champ(), { target: { value: 'Autre mandat' } });
    act(() => useChatStore.setState({ currentConversationId: 'visite' }));
    expect(champ()).toHaveValue(complet);
    expect(api.streamMessage).not.toHaveBeenCalled();
  });

  it('ne conserve pas la dictée d’une conversation éphémère', async () => {
    const id = useChatStore.getState().createConversation(true);
    const { unmount } = render(<ChatInput />);
    await waitFor(() => expect(champ()).toBeEnabled());
    act(() => vi.mocked(useVoiceRecorder).mock.lastCall?.[0]?.onTranscript?.(fin));
    expect(champ()).toHaveValue(fin);
    unmount();
    expect(localStorage.getItem('therese-draft-' + id)).toBeNull();
  });
});
