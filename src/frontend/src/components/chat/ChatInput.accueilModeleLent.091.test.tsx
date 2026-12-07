/**
 * 0.91, Nadia (campagne de personas du 07/12) : une demande tapée à l'accueil
 * ne partait plus. L'accueil dépose le texte dans la file puis ouvre la
 * conversation ; le composeur se monte avec la file pleine AVANT que
 * getLLMConfig ait répondu. L'effet de file la consommait tout de suite et
 * lançait l'envoi 50 ms plus tard ; le modèle encore inconnu, l'envoi rendait
 * la main sans rien dire : texte recopié dans le champ, aucun appel au moteur.
 * Course perdue d'office en développement, gagnée de 3 ms dans l'application
 * construite (perdue dès 150 ms de latence, preuve dans
 * /data/boucle-091-20261207/lot-accueil/RENDU.md).
 *
 * Contrat : la demande posée par l'accueil part une fois, une seule, quelle
 * que soit la latence de la vérification du modèle, mode strict compris.
 */
import { StrictMode } from 'react';
import { act, render, screen } from '@testing-library/react';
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
  annulerTraitement: vi.fn(),
  createConversation: vi.fn().mockResolvedValue({ id: 'conv-serveur', title: 'Nouvelle conversation' }),
}));
vi.mock('../../services/api', () => ({ ...apiMocks, ApiError: class ApiError extends Error { status = 500; } }));
vi.mock('../../hooks/useFileDrop', () => ({ useFileDrop: () => ({ isDragging: false }) }));
vi.mock('./SlashCommandsMenu', () => ({ SlashCommandsMenu: () => null, detectSlashCommand: () => false }));
vi.mock('./ActionChips', () => ({ ActionChips: () => null }));
vi.mock('../files/DropZone', () => ({ InlineDropZone: () => null, FileChip: () => null }));
vi.mock('./VoiceDictationButton', () => ({ VoiceDictationButton: () => null }));

import { ChatInput } from './ChatInput';

const conversation = (id: string, title: string) => ({
  id, title, messages: [], messageCount: 2, createdAt: new Date(), updatedAt: new Date(), synced: true,
});

function champ() {
  return screen.getByTestId('chat-message-input') as HTMLTextAreaElement;
}

const attendre = (ms: number) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });

/** Un fournisseur lent : rien pendant `avantPremierOctet` ms, puis une réponse courte. */
function fluxLent(avantPremierOctet: number) {
  return () => (async function* () {
    await new Promise((r) => setTimeout(r, avantPremierOctet));
    yield { type: 'text', content: 'Réponse.' };
    yield { type: 'done', content: '' };
  })();
}

/** Les textes réellement partis au moteur, dans l'ordre. */
function textesEnvoyes(): string[] {
  return apiMocks.streamMessage.mock.calls.map(([requete]) => (requete as { message: string }).message);
}

describe('0.91 : la demande de l’accueil part même quand le modèle répond lentement', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const stockage: Record<string, string> = {};
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => stockage[k] ?? null,
      setItem: (k: string, v: string) => { stockage[k] = v; },
      removeItem: (k: string) => { delete stockage[k]; },
      clear: () => { for (const k of Object.keys(stockage)) delete stockage[k]; },
    });
    // La vérification du modèle répond en 200 ms : bien après les 50 ms de
    // l'auto-envoi de la file.
    apiMocks.getLLMConfig.mockImplementation(() => new Promise((resoudre) => {
      setTimeout(() => resoudre({ provider: 'ollama', model: 'qwen3:8b', available_models: [], available: true }), 200);
    }));
    apiMocks.streamMessage.mockImplementation(fluxLent(100));
    useStatusStore.setState({ connectionState: 'connected' });
    usePanelStore.setState({ showSettings: false, requestedSettingsTab: null });
    useAccessibilityStore.setState({ showKeyboardHints: true });
    useChatStore.setState({
      conversations: [conversation('neuve', 'Nouvelle conversation')],
      currentConversationId: 'neuve', isStreaming: false,
      queuedPrompt: 'Quels documents demander au vendeur pour un compromis ?',
    } as never);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('part une fois quand le composeur se monte avant la réponse du modèle', async () => {
    render(<ChatInput />);
    await screen.findByTestId('chat-message-input');
    await attendre(900);

    expect(textesEnvoyes()).toEqual(['Quels documents demander au vendeur pour un compromis ?']);
    expect(useChatStore.getState().queuedPrompt).toBeNull();
    expect(champ().value).toBe('');
  });

  it('part une fois aussi monté deux fois par React (mode strict)', async () => {
    render(<StrictMode><ChatInput /></StrictMode>);
    await screen.findByTestId('chat-message-input');
    await attendre(900);

    expect(textesEnvoyes()).toEqual(['Quels documents demander au vendeur pour un compromis ?']);
    expect(useChatStore.getState().queuedPrompt).toBeNull();
  });
});
