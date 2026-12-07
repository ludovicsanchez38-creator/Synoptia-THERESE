/**
 * 0.91, Nadia (campagne de personas du 07/12) : une demande tapée à l'accueil,
 * puis Entrée ou « Poursuivre dans le chat », ouvrait la DERNIÈRE conversation
 * (celle qu'on venait de quitter) et y déposait le texte. Constaté aussi dans
 * l'application construite (/data/boucle-091-20261207/lot-accueil/RENDU.md).
 *
 * Contrat : la demande de l'accueil ouvre une conversation neuve ; la
 * conversation précédente ne reçoit rien. Une conversation locale encore
 * vierge (« Nouvelle conversation » à peine créée) sert telle quelle.
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { _viderSaisiesEnCours } from '../../lib/saisieEnCours';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

const DEMANDE = 'Quel est le délai de rétractation après un compromis ?';

const orion = {
  id: 'orion', title: 'Orion', synced: true, createdAt: new Date(), updatedAt: new Date(),
  messages: [{ id: 'm1', role: 'user' as const, content: 'Relance Mme Rossi', timestamp: new Date() }],
};

async function taperEtValider(texte: string) {
  const champ = screen.getByLabelText('Message à Thérèse') as HTMLTextAreaElement;
  fireEvent.change(champ, { target: { value: texte } });
  await act(async () => { fireEvent.keyDown(champ, { key: 'Enter' }); });
}

beforeEach(() => {
  vi.clearAllMocks();
  _clearEscapeHandlers();
  _viderSaisiesEnCours();
  sessionStorage.clear();
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  useNavigationStore.setState(useNavigationStore.getInitialState());
});

describe('0.91 : la demande de l’accueil ouvre une conversation neuve', () => {
  it('ne part pas dans la dernière conversation ouverte', async () => {
    useChatStore.setState({ conversations: [orion], currentConversationId: 'orion', isStreaming: false, queuedPrompt: null } as never);
    render(<ConversationCanvasPrototype />);
    await act(async () => { await Promise.resolve(); });

    await taperEtValider(DEMANDE);

    const etat = useChatStore.getState();
    expect(etat.currentConversationId).not.toBe('orion');
    const neuve = etat.conversations.find((c) => c.id === etat.currentConversationId);
    expect(neuve).toBeDefined();
    expect(neuve?.messages).toHaveLength(0);
    // La conversation quittée n'a rien reçu.
    expect(etat.conversations.find((c) => c.id === 'orion')?.messages).toHaveLength(1);
    expect(useNavigationStore.getState().activeView).toBe('chat');
  });

  it('réutilise une conversation locale encore vierge au lieu d’en empiler une seconde', async () => {
    useChatStore.setState({ conversations: [orion], currentConversationId: 'orion', isStreaming: false, queuedPrompt: null } as never);
    const vierge = useChatStore.getState().createConversation(false, { naviguer: false });
    render(<ConversationCanvasPrototype />);
    await act(async () => { await Promise.resolve(); });
    const avant = useChatStore.getState().conversations.length;

    await taperEtValider(DEMANDE);

    expect(useChatStore.getState().currentConversationId).toBe(vierge);
    expect(useChatStore.getState().conversations).toHaveLength(avant);
  });
});
