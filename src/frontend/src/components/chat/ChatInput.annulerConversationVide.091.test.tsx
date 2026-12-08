/**
 * 0.91 lot écran5 (Nadia, Karim, vague 5) : après « Annuler » sur la carte
 * d'accord des fiches, une conversation née de cette seule demande restait
 * vide dans « Récents », titrée par la demande, et y revenait au rechargement.
 * Vidée, elle disparaît de la liste ; le moteur la retire s'il n'y trouve plus
 * aucun message ; la saisie garde le texte. Une conversation qui garde des
 * messages ne bouge pas.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { PLACEHOLDER_COMPOSEUR } from '../../lib/etabli';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { trierLesFils } from '../../lib/filsDeLaBarre';
import { useChatStore } from '../../stores/chatStore';
import { usePanelStore } from '../../stores/panelStore';
import { useStatusStore } from '../../stores/statusStore';
import { ChatInput } from './ChatInput';

const apiMocks = vi.hoisted(() => ({
  getLLMConfig: vi.fn(),
  setLLMConfig: vi.fn(),
  streamMessage: vi.fn(),
  streamDeepResearch: vi.fn(),
  indexFile: vi.fn(),
  createConversation: vi.fn().mockResolvedValue({ id: 'conv-serveur', title: 'Nouvelle conversation' }),
  retirerMessageSansReponse: vi.fn().mockResolvedValue(undefined),
}));

vi.mock('../../services/api', () => ({
  ...apiMocks,
  ApiError: class ApiError extends Error {
    status = 500;
  },
}));
vi.mock('../../hooks/useAutosave', () => ({
  useAutosave: () => ({ saveDraft: vi.fn(), restoreDraft: vi.fn(() => ''), clearDraft: vi.fn(), lastSavedAt: null }),
}));
vi.mock('../../hooks/useFileDrop', () => ({ useFileDrop: () => ({ isDragging: false }) }));
vi.mock('./SlashCommandsMenu', () => ({ SlashCommandsMenu: () => null, detectSlashCommand: () => false }));
vi.mock('./ActionChips', () => ({ ActionChips: () => null }));
vi.mock('../files/DropZone', () => ({ InlineDropZone: () => null, FileChip: () => null }));
vi.mock('./VoiceDictationButton', () => ({ VoiceDictationButton: () => null }));

import { grantCloudConsent } from '../../lib/consent';

const DEMANDE = 'Souviens-toi que l’agence ferme le samedi après-midi.';

describe('0.91 lot écran5 : « Annuler » ne laisse pas de conversation vide dans « Récents »', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const stockage = new Map<string, string>();
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => stockage.get(k) ?? null,
      setItem: (k: string, v: string) => stockage.set(k, v),
      removeItem: (k: string) => stockage.delete(k),
    });
    useStatusStore.setState({ connectionState: 'connected' });
    useChatStore.setState({ conversations: [
      { id: 'ancienne', title: 'Devis Martin', messages: [{ id: 'm0', role: 'user', content: 'Devis ?', timestamp: new Date() }],
        createdAt: new Date(), updatedAt: new Date(), synced: true },
      { id: 'conv-serveur', title: 'Nouvelle conversation', messages: [],
        createdAt: new Date(), updatedAt: new Date(), synced: true },
    ], currentConversationId: 'conv-serveur', isStreaming: false, queuedPrompt: null });
    usePanelStore.setState({ showSettings: false });
    apiMocks.getLLMConfig.mockResolvedValue({ provider: 'openai', model: 'factice', available_models: ['factice'], available: true });
    grantCloudConsent('llm', 'openai', ['message saisi']);
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      yield { type: 'memory_consent_required', conversation_id: 'conv-serveur', message_id: 'source-serveur',
        demande_envoyee: true, provider: 'openai', purpose: 'llm', content: 'Accord requis.' };
    })());
  });

  async function demanderPuisAnnuler() {
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: DEMANDE } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    await screen.findByTestId('chat-cloud-consent');
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    await waitFor(() => expect(screen.queryByTestId('chat-cloud-consent')).toBeNull());
    return input;
  }

  it('la conversation vidée quitte la liste, le moteur est prié de la retirer, la saisie garde la demande', async () => {
    const input = await demanderPuisAnnuler();
    const etat = useChatStore.getState();
    expect(trierLesFils(etat.conversations).map((c) => c.id)).toEqual(['ancienne']);
    expect(etat.currentConversationId).toBeNull();
    expect(apiMocks.retirerMessageSansReponse).toHaveBeenCalledWith('conv-serveur', 'source-serveur', true);
    expect(input).toHaveValue(DEMANDE);
    // L'autre conversation n'a pas bougé.
    expect(etat.conversations[0].messages.map((m) => m.content)).toEqual(['Devis ?']);
  });

  it('une conversation qui garde des messages reste dans la liste, et le moteur la garde', async () => {
    useChatStore.getState().addMessage({ role: 'user', content: 'Bonjour.' }, 'conv-serveur');
    useChatStore.getState().addMessage({ role: 'assistant', content: 'Bonjour Nadia.' }, 'conv-serveur');
    await demanderPuisAnnuler();
    const etat = useChatStore.getState();
    expect(etat.currentConversationId).toBe('conv-serveur');
    expect(trierLesFils(etat.conversations).map((c) => c.id).sort()).toEqual(['ancienne', 'conv-serveur']);
    expect(apiMocks.retirerMessageSansReponse).toHaveBeenCalledWith('conv-serveur', 'source-serveur', false);
  });
});
