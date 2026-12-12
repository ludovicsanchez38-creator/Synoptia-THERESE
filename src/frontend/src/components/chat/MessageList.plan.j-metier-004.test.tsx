import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { useImperativeHandle } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { getConversationMessages } from '../../services/api';
import { createDocument } from '../../services/api/documents';
import { EVENEMENT_OUVRIR_TRAVAIL } from '../../lib/destinationDuTravail';
import { useChatStore, type Conversation, type Message } from '../../stores/chatStore';
import { useDemoStore } from '../../stores/demoStore';
import { MessageList } from './MessageList';

vi.mock('../../services/api', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../services/api')>(),
  getConversationMessages: vi.fn(),
}));

vi.mock('../../services/api/documents', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../services/api/documents')>(),
  createDocument: vi.fn(),
}));

const scrollToIndex = vi.hoisted(() => vi.fn());
const positionInitiale = vi.hoisted(() => vi.fn());
const mesure = vi.hoisted(() => ({ enCours: false }));

vi.mock('react-virtuoso', () => ({
  Virtuoso: ({ data, ref, initialTopMostItemIndex }: {
    initialTopMostItemIndex?: unknown;
    data: Message[];
    ref: React.Ref<{ scrollToIndex: typeof scrollToIndex }>;
  }) => {
    positionInitiale(initialTopMostItemIndex);
    useImperativeHandle(ref, () => ({ scrollToIndex }));
    if (!mesure.enCours) return <div>{data.at(-1)?.content}</div>;
    return (
      <div data-virtuoso-scroller="true">
        <div data-testid="virtuoso-item-list" style={{ visibility: 'hidden' }}>{data.at(-1)?.content}</div>
      </div>
    );
  },
}));

const date = new Date('2026-11-30T12:00:00Z');
const doc = {
  id: 'plan-exporté', title: 'Plan · atelier', brief: '', status: 'en_cours' as const,
  project_id: null, contact_id: null, sections_total: 6, sections_validees: 0,
  created_at: date.toISOString(), updated_at: date.toISOString(),
};

function fil(id: string, nombre: number): Conversation {
  return {
    id,
    title: id,
    createdAt: date,
    updatedAt: date,
    synced: true,
    messages: Array.from({ length: nombre }, (_, index) => ({
      id: `${id}-${index + 1}`,
      role: index % 2 === 0 ? 'user' : 'assistant',
      content: index % 2 === 0 ? `Bilan ${id} ${index + 1}` : `Réponse ${index + 1}`,
      timestamp: date,
    })),
  };
}

function ouvrirPlan() {
  const bouton = screen.getByRole('button', { name: 'Plan de la conversation' });
  fireEvent.click(bouton);
  return { bouton, plan: within(screen.getByRole('navigation', { name: 'Plan de la conversation' })) };
}

describe('Plan des longues conversations', () => {
  beforeEach(() => {
    scrollToIndex.mockClear();
    mesure.enCours = false;
    vi.mocked(getConversationMessages).mockReset();
    vi.mocked(createDocument).mockReset();
    useDemoStore.setState({ enabled: false, replacementMap: new Map() });
    useChatStore.setState({ conversations: [fil('atelier', 12)], currentConversationId: 'atelier', isStreaming: false });
  });

  it('ouvre le fil sur la fin du dernier message, même après un changement de conversation', () => {
    render(<MessageList />);
    expect(positionInitiale).toHaveBeenLastCalledWith(expect.objectContaining({ index: 'LAST', align: 'end' }));
    act(() => useChatStore.setState({ conversations: [fil('visites', 24)], currentConversationId: 'visites' }));
    expect(positionInitiale).toHaveBeenLastCalledWith(expect.objectContaining({ index: 'LAST', align: 'end' }));
    expect(scrollToIndex).not.toHaveBeenCalled();
  });

  it('corrige une estimation trop courte à la révélation du fil, puis laisse remonter la lecture', async () => {
    mesure.enCours = true;
    render(<MessageList />);
    async function reveler() {
      const liste = screen.getByTestId('virtuoso-item-list');
      const defil = liste.parentElement!;
      Object.defineProperty(liste, 'offsetHeight', { value: 2718 });
      Object.defineProperties(defil, {
        scrollHeight: { value: 2750 },
        clientHeight: { value: 501 },
      });
      defil.scrollTop = 1115;
      await act(async () => { liste.style.visibility = ''; });
      expect(defil.scrollTop).toBe(2249);
      expect(liste.style.minHeight).toBe('2718px');
      defil.scrollTop = 900;
      await act(async () => { liste.style.paddingTop = '400px'; });
      await waitFor(() => expect(liste.style.minHeight).toBe(''));
      expect(defil.scrollTop).toBe(900);
    }
    await reveler();
    act(() => useChatStore.setState({ conversations: [fil('visites', 24)], currentConversationId: 'visites' }));
    await reveler();
    expect(scrollToIndex).not.toHaveBeenCalled();
  });

  it('déplie les demandes dans l’ordre et atteint une demande virtualisée', () => {
    render(<MessageList />);
    expect(screen.queryByText('Bilan atelier 1')).not.toBeInTheDocument();

    const { bouton, plan } = ouvrirPlan();
    expect(bouton).toHaveAttribute('aria-expanded', 'true');
    expect(plan.getAllByRole('button').map((entree) => entree.textContent)).toEqual([
      'Bilan atelier 1', 'Bilan atelier 3', 'Bilan atelier 5',
      'Bilan atelier 7', 'Bilan atelier 9', 'Bilan atelier 11',
    ]);
    fireEvent.click(plan.getByRole('button', { name: /Bilan atelier 3/ }));
    expect(scrollToIndex).toHaveBeenCalledWith({ index: 2, align: 'center', behavior: 'auto' });

    fireEvent.click(bouton);
    expect(bouton).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('navigation', { name: 'Plan de la conversation' })).not.toBeInTheDocument();
  });

  it.each([
    { nom: 'garde la demande choisie quand on replie le plan', haut: 120, rappels: 1 },
    { nom: 'respecte la lecture reprise ailleurs avant de replier le plan', haut: -240, rappels: 0 },
  ])('$nom', async ({ haut, rappels }) => {
    render(<MessageList />);
    const { bouton, plan } = ouvrirPlan();
    fireEvent.click(plan.getByRole('button', { name: /Bilan atelier 3/ }));

    // La liste virtuelle vient de monter la demande après le saut.
    const zone = screen.getByText('Réponse 12').parentElement!;
    const bulle = document.createElement('div');
    bulle.dataset.messageId = 'atelier-3';
    zone.append(bulle);
    zone.getBoundingClientRect = () => new DOMRect(0, 100, 400, 60);
    bulle.getBoundingClientRect = () => new DOMRect(0, haut, 200, 30);

    fireEvent.click(bouton);
    await act(async () => {
      await new Promise<void>((fin) => requestAnimationFrame(() => requestAnimationFrame(() => fin())));
    });
    expect(scrollToIndex).toHaveBeenCalledTimes(1 + rappels);
    expect(scrollToIndex).toHaveBeenLastCalledWith({ index: 2, align: 'center', behavior: 'auto' });
  });

  it('recalcule le saut après le chargement d’une page antérieure', async () => {
    useChatStore.setState({ conversations: [{ ...fil('atelier', 12), messageCount: 14 }] });
    const ancien = {
      conversation_id: 'atelier', created_at: date.toISOString(),
      tokens_in: null, tokens_out: null, model: null,
    };
    vi.mocked(getConversationMessages).mockResolvedValueOnce([
      { ...ancien, id: 'ancien-1', role: 'user', content: 'Préparer les mesures' },
      { ...ancien, id: 'ancien-2', role: 'assistant', content: 'Voici la liste.' },
      { ...ancien, id: 'atelier-1', role: 'user', content: 'Bilan atelier 1' },
    ]);
    render(<MessageList />);
    const { plan } = ouvrirPlan();
    const bilan = plan.getByRole('button', { name: /Bilan atelier 1$/ });
    fireEvent.click(screen.getByRole('button', { name: 'Charger les messages plus anciens' }));
    const premiereDemande = await plan.findByRole('button', { name: /Préparer les mesures/ });
    fireEvent.click(premiereDemande);
    fireEvent.click(bilan);
    expect(scrollToIndex).toHaveBeenNthCalledWith(1, { index: 0, align: 'center', behavior: 'auto' });
    expect(scrollToIndex).toHaveBeenNthCalledWith(2, { index: 2, align: 'center', behavior: 'auto' });
  });

  it('affiche les repères du fil sélectionné et garde le fil court sans plan', () => {
    useChatStore.setState({ conversations: [fil('atelier', 12), fil('relevé', 12), fil('court', 2)] });
    render(<MessageList />);
    ouvrirPlan();
    act(() => useChatStore.getState().loadConversation('relevé'));
    const plan = within(screen.getByRole('navigation', { name: 'Plan de la conversation' }));
    expect(plan.queryByText(/atelier/)).not.toBeInTheDocument();
    fireEvent.click(plan.getByRole('button', { name: /Bilan relevé 7/ }));
    expect(scrollToIndex).toHaveBeenLastCalledWith({ index: 6, align: 'center', behavior: 'auto' });

    act(() => useChatStore.getState().loadConversation('court'));
    expect(screen.queryByRole('button', { name: 'Plan de la conversation' })).not.toBeInTheDocument();
    expect(screen.getByText('Réponse 2')).toBeVisible();
  });

  it('masque aussi les repères accessibles en démonstration et nomme l’envoi sans texte', () => {
    const conversation = fil('atelier', 12);
    conversation.messages[0].content = 'Visite de Brasserie Véritable\n\nà 10 h';
    conversation.messages[2] = { ...conversation.messages[2], content: '', hasAttachments: true };
    useChatStore.setState({ conversations: [conversation] });
    useDemoStore.setState({ enabled: true, replacementMap: new Map([['Brasserie Véritable', 'Client Exemple']]) });
    render(<MessageList />);

    const { plan } = ouvrirPlan();
    expect(plan.getByRole('button', { name: /Visite de Client Exemple à 10 h/ })).toBeVisible();
    expect(plan.queryByRole('button', { name: /Brasserie Véritable/ })).not.toBeInTheDocument();
    expect(plan.getByRole('button', { name: /Fichier joint/ })).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Exporter dans Documents' })).not.toBeInTheDocument();
  });

  it('crée un document à partir des repères et laisse choisir quand l’ouvrir', async () => {
    const conversation = { ...fil('atelier', 12), projectId: 'projet-pompes' };
    conversation.messages[0].content = 'Bilan de pression\n   au démarrage';
    conversation.messages[2] = { ...conversation.messages[2], content: '', hasAttachments: true };
    useChatStore.setState({ conversations: [conversation] });
    vi.mocked(createDocument).mockResolvedValueOnce(doc);
    const ouvrir = vi.fn();
    window.addEventListener(EVENEMENT_OUVRIR_TRAVAIL, ouvrir, { once: true });
    render(<MessageList />);

    ouvrirPlan();
    const bouton = screen.getByRole('button', { name: 'Exporter dans Documents' });
    const annonce = bouton.parentElement?.querySelector('[aria-live="polite"]');
    expect(annonce).toHaveAttribute('aria-atomic', 'true');
    expect(annonce).toBeEmptyDOMElement();
    fireEvent.click(bouton);
    fireEvent.click(bouton);
    const ouverture = await screen.findByRole('button', { name: 'Ouvrir dans Documents' });
    expect(annonce).toHaveTextContent('Plan enregistré dans Documents.');
    expect(createDocument).toHaveBeenCalledTimes(1);
    expect(createDocument).toHaveBeenCalledWith(expect.objectContaining({
      title: 'Plan · atelier',
      project_id: 'projet-pompes',
      plan_initial: {
        conversation_id: conversation.id,
        titres: [
          'Bilan de pression au démarrage', 'Fichier joint', 'Bilan atelier 5',
          'Bilan atelier 7', 'Bilan atelier 9', 'Bilan atelier 11',
        ],
      },
    }));
    expect(getConversationMessages).not.toHaveBeenCalled();
    expect(useChatStore.getState().currentConversation()).toBe(conversation);
    expect(ouvrir).not.toHaveBeenCalled();
    fireEvent.click(ouverture);
    expect(ouvrir.mock.calls[0][0].detail).toEqual({ kind: 'document', id: doc.id });
  });

  it('reconstruit le fil entier autour d’un ancien message sans changer la fenêtre du chat', async () => {
    const historique = fil('atelier', 120);
    const conversation = { ...historique, messageCount: 120, anciensNonCharges: 0, messages: historique.messages.slice(0, 12) };
    useChatStore.setState({ conversations: [conversation] });
    const messages = historique.messages.map((message) => ({
      id: message.id, role: message.role, content: message.content, conversation_id: 'atelier',
      created_at: date.toISOString(), tokens_in: null, tokens_out: null, model: null,
    }));
    vi.mocked(getConversationMessages).mockResolvedValueOnce(messages.slice(-100)).mockResolvedValueOnce(messages.slice(0, 21));
    vi.mocked(createDocument).mockResolvedValueOnce(doc);
    render(<MessageList />);

    ouvrirPlan();
    fireEvent.click(screen.getByRole('button', { name: 'Exporter dans Documents' }));
    await screen.findByRole('button', { name: 'Ouvrir dans Documents' });
    expect(getConversationMessages).toHaveBeenNthCalledWith(1, 'atelier', 100);
    expect(getConversationMessages).toHaveBeenNthCalledWith(2, 'atelier', 101, 'atelier-21');
    expect(vi.mocked(createDocument).mock.calls[0][0]).toMatchObject({
      plan_initial: { titres: historique.messages.filter((m) => m.role === 'user').map((m) => m.content) },
    });
    expect(useChatStore.getState().currentConversation()).toBe(conversation);
  });

  it('signale un historique inaccessible sans enregistrer un plan partiel', async () => {
    useChatStore.setState({ conversations: [{ ...fil('atelier', 12), messageCount: 120 }] });
    vi.mocked(getConversationMessages).mockRejectedValueOnce(new Error('NetworkError'));
    render(<MessageList />);

    ouvrirPlan();
    fireEvent.click(screen.getByRole('button', { name: 'Exporter dans Documents' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Impossible de lire tout le fil');
    expect(createDocument).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Exporter dans Documents' })).toBeEnabled();
  });

  it('garde le dernier tour affiché une seule fois après la lecture des messages anciens', async () => {
    const historique = fil('atelier', 14);
    const affiches = historique.messages.slice(2);
    affiches[10] = { ...affiches[10], id: 'demande-locale' };
    useChatStore.setState({ conversations: [{ ...historique, messageCount: 14, messages: affiches }] });
    vi.mocked(getConversationMessages).mockResolvedValueOnce(historique.messages.slice(0, 3).map((message) => ({
      id: message.id, role: message.role, content: message.content, conversation_id: 'atelier',
      created_at: date.toISOString(), tokens_in: null, tokens_out: null, model: null,
    })));
    vi.mocked(createDocument).mockResolvedValueOnce(doc);
    render(<MessageList />);

    ouvrirPlan();
    fireEvent.click(screen.getByRole('button', { name: 'Exporter dans Documents' }));
    await screen.findByRole('button', { name: 'Ouvrir dans Documents' });
    expect(getConversationMessages).toHaveBeenCalledExactlyOnceWith('atelier', 101, 'atelier-3');
    expect(vi.mocked(createDocument).mock.calls[0][0]).toMatchObject({
      plan_initial: { titres: historique.messages.filter((m) => m.role === 'user').map((m) => m.content) },
    });
  });

  it('réutilise la même demande après un échec d’enregistrement', async () => {
    vi.mocked(createDocument).mockRejectedValueOnce(new Error('NetworkError')).mockResolvedValueOnce(doc);
    render(<MessageList />);

    ouvrirPlan();
    fireEvent.click(screen.getByRole('button', { name: 'Exporter dans Documents' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Impossible d’enregistrer le plan');
    fireEvent.click(screen.getByRole('button', { name: 'Exporter dans Documents' }));
    await waitFor(() => expect(createDocument).toHaveBeenCalledTimes(2));
    expect(vi.mocked(createDocument).mock.calls[1][0]).toEqual(vi.mocked(createDocument).mock.calls[0][0]);
    expect(await screen.findByRole('button', { name: 'Ouvrir dans Documents' })).toBeEnabled();
  });
});
