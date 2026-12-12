/**
 * B-812 (cycle 9) : pendant l'attente d'une réponse, deux emplacements
 * s'affichaient : la bulle d'assistant vide (curseur clignotant) ET l'indicateur
 * « Réflexion... » du pied de liste. Un seul emplacement suffit.
 */
import { act, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useChatStore, type Message } from '../../stores/chatStore';
import { useAccessibilityStore } from '../../stores/accessibilityStore';
import { announceToScreenReader } from '../../lib/accessibility';
import { MessageList } from './MessageList';

vi.mock('../../lib/accessibility', async (original) => ({
  ...await original<typeof import('../../lib/accessibility')>(),
  announceToScreenReader: vi.fn(),
}));

vi.mock('react-virtuoso', () => ({
  Virtuoso: ({ components, data, itemContent }: { components?: { Header?: React.ComponentType; Footer?: React.ComponentType }; data?: unknown[]; itemContent?: (i: number, d: unknown) => React.ReactNode }) => {
    const Header = components?.Header; const Footer = components?.Footer;
    return <div>{Header ? <Header /> : null}{(data ?? []).map((d, i) => <div key={i}>{itemContent?.(i, d)}</div>)}{Footer ? <Footer /> : null}</div>;
  },
}));

const conversation = (messages: Message[]) => ({ id: 'c1', title: 'Fil', messages, createdAt: new Date(), updatedAt: new Date(), messageCount: messages.length, synced: true });

describe('MessageList - B-812, un seul emplacement de réponse pendant l’attente', () => {
  beforeEach(() => useChatStore.setState({ currentConversationId: 'c1', isStreaming: true } as never));

  it('quand la bulle d’assistant en flux existe déjà, pas d’indicateur « Réflexion » en plus', () => {
    useChatStore.setState({ conversations: [conversation([
      { id: 'm1', role: 'user', content: 'Que peux-tu faire ?', timestamp: new Date() },
      { id: 'm2', role: 'assistant', content: '', timestamp: new Date(), isStreaming: true },
    ])] } as never);
    render(<MessageList />);
    expect(screen.queryByText(/Réflexion/)).toBeNull();
  });

  it('avant la première bulle d’assistant, l’indicateur reste', () => {
    useChatStore.setState({ conversations: [conversation([
      { id: 'm1', role: 'user', content: 'Que peux-tu faire ?', timestamp: new Date() },
    ])] } as never);
    render(<MessageList />);
    expect(screen.getByText(/Réflexion/)).toBeInTheDocument();
  });
});

describe('P-094 : un modèle local prévient que l’attente peut être longue', () => {
  it('avec Ollama comme fournisseur courant, l’indicateur ajoute le repère de durée', () => {
    useChatStore.setState({ conversations: [conversation([
      { id: 'm1', role: 'user', content: 'Que peux-tu faire ?', timestamp: new Date() },
    ])], fournisseurCourant: 'ollama' } as never);
    render(<MessageList />);
    expect(screen.getByText(/Avec un modèle local, cela peut prendre plusieurs minutes/)).toBeInTheDocument();
  });

  it('avec un fournisseur cloud, pas de repère de durée', () => {
    useChatStore.setState({ conversations: [conversation([
      { id: 'm1', role: 'user', content: 'Que peux-tu faire ?', timestamp: new Date() },
    ])], fournisseurCourant: 'anthropic' } as never);
    render(<MessageList />);
    expect(screen.queryByText(/plusieurs minutes/)).toBeNull();
  });
});

describe('Annonce des réponses à la lecture du fil', () => {
  const annonce = vi.mocked(announceToScreenReader);
  const premier = { id: 'm1', role: 'user', content: 'Où en est la commande 1 ?', timestamp: new Date() } as const;
  const reponse = { id: 'm2', role: 'assistant', content: 'Commande prête.', timestamp: new Date() } as const;

  beforeEach(() => {
    annonce.mockClear();
    useAccessibilityStore.setState({ announceMessages: true });
    useChatStore.setState({
      currentConversationId: 'c1', isStreaming: false,
      conversations: [conversation([premier])],
    });
  });

  it('annonce une seule fois la réponse une fois complète, même après plusieurs fragments', () => {
    render(<MessageList />);
    const { addMessage, updateMessage } = useChatStore.getState();
    act(() => { addMessage({ ...reponse, content: '', isStreaming: true }); });
    act(() => updateMessage('m2', 'Commande', { isStreaming: true }));
    expect(annonce).not.toHaveBeenCalled();
    act(() => updateMessage('m2', reponse.content));
    expect(annonce).toHaveBeenCalledWith('Nouveau message de Thérèse');
    act(() => updateMessage('m2', reponse.content));
    expect(annonce).toHaveBeenCalledTimes(1);
  });

  it('ne présente pas un ancien échange comme nouveau en revenant dans le fil', () => {
    useChatStore.setState({ conversations: [conversation([premier, reponse])] });
    render(<MessageList />);
    act(() => useChatStore.setState({ currentConversationId: null }));
    act(() => useChatStore.setState({ currentConversationId: 'c1' }));
    expect(annonce).not.toHaveBeenCalled();
  });

  it('distingue la lecture de l’historique d’une nouvelle réponse reçue en un seul bloc', () => {
    useChatStore.setState({ conversations: [{ ...conversation([]), messageCount: 2 }] });
    render(<MessageList />);
    act(() => useChatStore.getState().setConversationMessages('c1', [premier, reponse]));
    expect(annonce).not.toHaveBeenCalled();
    act(() => { useChatStore.getState().addMessage({ role: 'assistant', content: 'Dossier créé.' }); });
    expect(annonce).toHaveBeenCalledTimes(1);
  });

  it('ne rejoue pas la réponse reçue pendant la désactivation des annonces', () => {
    render(<MessageList />);
    act(() => useAccessibilityStore.getState().setAnnounceMessages(false));
    act(() => { useChatStore.getState().addMessage(reponse); });
    act(() => useAccessibilityStore.getState().setAnnounceMessages(true));
    expect(annonce).not.toHaveBeenCalled();
  });
});
