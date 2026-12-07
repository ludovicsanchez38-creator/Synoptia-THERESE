/**
 * 0.91 (Nadia, lot écran3) : le titre du fil, un h2, prenait la police des
 * titres de globals.css (Plus Jakarta Sans, -0,01 em). À cette taille, les
 * mots se collaient à l'écran : « Prépare-moiun compte rendude visite enWord ».
 * Le texte en base était juste (la barre latérale, en Inter, le montrait bien).
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { PrototypeChatSurface } from './PrototypeChatSurface';

vi.mock('../chat/MessageList', () => ({ MessageList: () => null }));
vi.mock('../chat/LectureDesReponses', () => ({ LectureDesReponses: () => null }));
vi.mock('../chat/ConversationProjectPicker', () => ({ ConversationProjectPicker: () => null }));
vi.mock('../chat/ChatInput', () => ({ ChatInput: () => null }));
vi.mock('../chat/ConversationMemoryChip', () => ({ ConversationMemoryChip: () => null }));

describe('titre du fil dans l’en-tête', () => {
  it('garde la police et l’interlettrage du texte, comme la carte de dossier (j89-opus-001)', () => {
    useChatStore.setState({
      conversations: [{ id: 'fil', title: 'Prépare-moi un compte rendu de visite en Word', messages: [],
        createdAt: new Date(), updatedAt: new Date(), synced: true }],
      currentConversationId: 'fil',
    });
    render(<PrototypeChatSurface initialPrompt={null} userCommands={[]} onInitialPromptConsumed={() => {}}
      onOpenCommandPalette={() => {}} onClose={() => {}} />);
    const titre = screen.getByRole('heading', { level: 2, name: 'Prépare-moi un compte rendu de visite en Word' });
    expect(titre).toHaveClass('[font-family:var(--font-family-sans)]', 'tracking-normal');
  });
});
