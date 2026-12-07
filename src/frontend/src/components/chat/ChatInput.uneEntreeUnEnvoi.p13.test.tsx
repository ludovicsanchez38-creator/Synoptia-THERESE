/**
 * Plan 0.91, point 13 : une seule Entrée dans la saisie de l'accueil envoyait
 * parfois deux fois la demande, donc deux appels à l'IA (deux fois sur quatre
 * le 06/12 ; Camille : même message enregistré à 19:26:11 et 19:26:38 ;
 * Julien : un double clic sur Envoyer, deux réponses, deux factures).
 *
 * Cause : entre « réponse en cours » et le premier octet du flux, le texte
 * envoyé reste dans le champ. Un second appel à l'envoi pendant cette fenêtre
 * (seconde Entrée, double clic, ou l'auto-envoi de la file joué deux fois par
 * le double montage de React en développement) voyait une réponse en cours
 * et remettait CE MÊME texte en file : il repartait à la fin de la première
 * réponse, vingt-sept secondes plus tard.
 *
 * Contrat : une Entrée = un envoi, y compris en appuyant vite et pendant un
 * envoi en cours ; un AUTRE texte tapé pendant la réponse reste mis en file.
 */
import { StrictMode } from 'react';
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

describe('Point 13 : une Entrée = un envoi', () => {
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
    apiMocks.streamMessage.mockImplementation(fluxLent(150));
    useStatusStore.setState({ connectionState: 'connected' });
    usePanelStore.setState({ showSettings: false, requestedSettingsTab: null });
    useAccessibilityStore.setState({ showKeyboardHints: true });
    useChatStore.setState({
      conversations: [conversation('orion', 'Orion')],
      currentConversationId: 'orion', isStreaming: false, queuedPrompt: null,
    } as never);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('la demande posée par l’accueil part une seule fois, même montée deux fois par React', async () => {
    // L'accueil dépose le texte dans la file puis ouvre la conversation :
    // le composeur se monte AVEC la file pleine (B-626).
    useChatStore.setState({ queuedPrompt: 'Écris un mail à M. Giraud' } as never);
    render(<StrictMode><ChatInput /></StrictMode>);
    await screen.findByTestId('chat-message-input');

    // Premier flux, puis la fenêtre où l'auto-envoi de la file reprendrait.
    await attendre(700);

    expect(textesEnvoyes()).toEqual(['Écris un mail à M. Giraud']);
    expect(useChatStore.getState().queuedPrompt).toBeNull();
  });

  it('deux Entrée rapprochées avant le premier octet n’envoient qu’une fois', async () => {
    render(<ChatInput />);
    await screen.findByTestId('chat-message-input');
    await attendre(0);
    fireEvent.change(champ(), { target: { value: 'Quel est le planning de la semaine ?' } });

    await act(async () => { fireEvent.keyDown(champ(), { key: 'Enter' }); });
    // Le texte est encore dans le champ : la réponse n'a pas commencé.
    await act(async () => { fireEvent.keyDown(champ(), { key: 'Enter' }); });
    await act(async () => { fireEvent.keyDown(champ(), { key: 'Enter' }); });

    await attendre(700);

    expect(textesEnvoyes()).toEqual(['Quel est le planning de la semaine ?']);
    expect(useChatStore.getState().queuedPrompt).toBeNull();
  });

  it('un double clic sur Envoyer pendant l’envoi en cours n’envoie qu’une fois', async () => {
    render(<ChatInput />);
    await screen.findByTestId('chat-message-input');
    await attendre(0);
    fireEvent.change(champ(), { target: { value: 'Combien de devis en attente ?' } });

    await act(async () => { fireEvent.click(screen.getByTestId('chat-send-btn')); });
    await attendre(30);
    await act(async () => { fireEvent.click(screen.getByTestId('chat-send-btn')); });

    await attendre(700);

    expect(textesEnvoyes()).toEqual(['Combien de devis en attente ?']);
  });

  it('un autre texte tapé pendant la réponse reste mis en file, puis part une fois', async () => {
    apiMocks.streamMessage.mockImplementation(fluxLent(200));
    render(<ChatInput />);
    await screen.findByTestId('chat-message-input');
    await attendre(0);
    fireEvent.change(champ(), { target: { value: 'Premier message' } });
    await act(async () => { fireEvent.keyDown(champ(), { key: 'Enter' }); });
    await attendre(20);

    fireEvent.change(champ(), { target: { value: 'Second message' } });
    await act(async () => { fireEvent.keyDown(champ(), { key: 'Enter' }); });
    expect(useChatStore.getState().queuedPrompt).toBe('Second message');

    await attendre(900);

    expect(textesEnvoyes()).toEqual(['Premier message', 'Second message']);
  });

  it('une Entrée maintenue (répétition du clavier) n’envoie qu’une fois', async () => {
    render(<ChatInput />);
    await screen.findByTestId('chat-message-input');
    await attendre(0);
    fireEvent.change(champ(), { target: { value: 'Prépare le devis Giraud' } });

    await act(async () => { fireEvent.keyDown(champ(), { key: 'Enter' }); });
    for (let i = 0; i < 5; i += 1) {
      await act(async () => { fireEvent.keyDown(champ(), { key: 'Enter', repeat: true }); });
    }
    await attendre(700);

    expect(textesEnvoyes()).toEqual(['Prépare le devis Giraud']);
  });

  it('l’Entrée qui valide une composition (méthode de saisie) n’envoie rien', async () => {
    render(<ChatInput />);
    await screen.findByTestId('chat-message-input');
    await attendre(0);
    fireEvent.change(champ(), { target: { value: 'にほんご' } });

    await act(async () => { fireEvent.keyDown(champ(), { key: 'Enter', isComposing: true }); });
    await act(async () => { fireEvent.keyDown(champ(), { key: 'Enter', keyCode: 229 }); });
    await attendre(300);
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();

    // La composition terminée, l'Entrée suivante envoie, une fois.
    await act(async () => { fireEvent.keyDown(champ(), { key: 'Enter' }); });
    await attendre(500);
    expect(textesEnvoyes()).toEqual(['にほんご']);
  });
});
