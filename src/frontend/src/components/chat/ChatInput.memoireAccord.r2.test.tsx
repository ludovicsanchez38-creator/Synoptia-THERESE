/**
 * B-1158 (cycle 13) : aucun accord n'était demandé pour un modèle Ollama
 * Cloud, dont les requêtes partent chez ollama.com : le composeur testait le
 * fournisseur (« ollama » = local), pas le modèle. L'accord porte désormais
 * sur la destination réelle, sous la clé « ollama-cloud ».
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { PLACEHOLDER_COMPOSEUR } from '../../lib/etabli';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useEmailStore } from '../../stores/emailStore';
import { PiecesRecues } from '../email/PiecesRecues';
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

vi.mock('../../services/api/email', () => ({
  listerPiecesRecues: async () => [{ id: '2', filename: 'Bon.txt', content_type: 'text/plain', size: 37 }],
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
vi.mock('./SlashCommandsMenu', () => ({
  SlashCommandsMenu: () => null,
  detectSlashCommand: () => false,
}));
vi.mock('./ActionChips', () => ({ ActionChips: () => null }));
vi.mock('../files/DropZone', () => ({ InlineDropZone: () => null, FileChip: () => null }));
vi.mock('./VoiceDictationButton', () => ({ VoiceDictationButton: () => null }));


import { grantCloudConsent, hasCloudConsent, MEMORY_CARDS_CATEGORY } from '../../lib/consent';

describe('R2 : accord mémoire sur le payload effectif', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const stockage = new Map<string, string>();
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => stockage.get(k) ?? null,
      setItem: (k: string, v: string) => stockage.set(k, v),
      removeItem: (k: string) => stockage.delete(k),
    });
    useStatusStore.setState({ connectionState: 'connected' });
    useChatStore.setState({ conversations: [{ id: 'conv-serveur', title: 'Conversation', messages: [],
      createdAt: new Date(), updatedAt: new Date(), synced: true }],
      currentConversationId: 'conv-serveur', isStreaming: false, queuedPrompt: null });
    usePanelStore.setState({ showSettings: false });
    apiMocks.getLLMConfig.mockResolvedValue({ provider: 'openai', model: 'factice', available_models: ['factice'], available: true });
    grantCloudConsent('llm', 'openai', ['message saisi']);
  });


  it('retrouve l’accord et la demande de la fleuriste uniquement dans son fil', async () => {
    const texte = 'Que la liste tienne sur une page et que je n’oublie aucune commande.';
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      if (apiMocks.streamMessage.mock.calls.length === 1) {
        yield { type: 'memory_consent_required', conversation_id: 'conv-serveur', message_id: 'source-serveur',
          demande_envoyee: true, provider: 'openai', purpose: 'llm', content: 'Accord requis.' };
      } else {
        yield { type: 'text', conversation_id: 'conv-serveur', content: 'Voici la liste.' };
        yield { type: 'done', conversation_id: 'conv-serveur' };
      }
    })());
    const autre = useChatStore.getState().createConversation(false, { naviguer: false });
    useChatStore.getState().loadConversation('conv-serveur');
    const vue = render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: texte } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    await screen.findByTestId('chat-cloud-consent');
    await act(async () => useChatStore.getState().loadConversation(autre));
    expect(screen.queryByTestId('chat-cloud-consent')).toBeNull();
    expect(input).toHaveValue('');
    fireEvent.change(input, { target: { value: 'Le devis du plombier' } });
    vue.unmount();
    useChatStore.getState().loadConversation('conv-serveur');
    render(<ChatInput />);
    const accord = await screen.findByTestId('chat-cloud-consent');
    expect(accord).toHaveTextContent('déjà partie une fois');
    expect(screen.getByPlaceholderText(PLACEHOLDER_COMPOSEUR)).toHaveValue(texte);
    expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Autoriser et envoyer' }));
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(2));
    expect(apiMocks.streamMessage.mock.calls[1][0]).toMatchObject({
      message: texte, conversation_id: 'conv-serveur', resume_message_id: 'source-serveur',
    });
    await waitFor(() => expect(useChatStore.getState().currentConversation()?.messages.map(m => m.content))
      .toEqual([texte, 'Voici la liste.']));
  });


  it.each([
    [true, 'Retiens le format des commandes.'],
    [false, 'Et pour les livraisons du matin ?'],
    [false, 'Redonne-moi mes préférences pour la carte de juin.'],
    [true, 'Refais-moi le bon en suivant mes habitudes.'],
  ] as const)('un accord arrivé en retard conserve le brouillon et le fil en cours (%s, %s)', async (debut, demande) => {
    let transmettre!: () => void;
    const attente = new Promise<void>((resolve) => { transmettre = resolve; });
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      if (debut) yield { type: 'generation', conversation_id: 'conv-serveur', generation_id: 'exemple' };
      await attente;
      yield { type: 'memory_consent_required', conversation_id: 'conv-serveur', message_id: 'source-serveur',
        demande_envoyee: true, provider: 'openai', purpose: 'llm', content: 'Accord requis.' };
    })());
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: demande } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
    if (debut) await waitFor(() => expect(input).toHaveValue(''));
    await act(async () => { useChatStore.getState().createConversation(); });
    fireEvent.change(input, { target: { value: 'Une autre demande.' } });
    await act(async () => transmettre());
    await waitFor(() => expect(useChatStore.getState().isStreaming).toBe(false));
    expect(screen.queryByTestId('chat-cloud-consent')).toBeNull();
    expect(input).toHaveValue('Une autre demande.');
    expect(useChatStore.getState().currentConversation()?.messages).toEqual([]);
    await act(async () => useChatStore.getState().loadConversation('conv-serveur'));
    await screen.findByTestId('chat-cloud-consent');
    expect(input).toHaveValue(demande);
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('chat-cloud-consent')).toBeNull();
    expect(hasCloudConsent('llm', 'openai', [MEMORY_CARDS_CATEGORY])).toBe(false);
  });

  it('demande l’accord sur le texte de la pièce reçue puis reprend le message ouvert', async () => {
    useEmailStore.setState({ currentAccountId: 'atelier', currentMessageId: '42', isComposing: false });
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      if (apiMocks.streamMessage.mock.calls.length === 1) {
        yield { type: 'memory_consent_required', conversation_id: 'conv-serveur', message_id: 'source',
          demande_envoyee: true, piece_recue: true, provider: 'openai', purpose: 'documents' };
      } else {
        yield { type: 'text', conversation_id: 'conv-serveur', content: 'Livraison samedi.' };
        yield { type: 'done', conversation_id: 'conv-serveur' };
      }
    })());
    render(<><PiecesRecues accountId="atelier" messageId="42" /><ChatInput /></>);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: 'Qu’y a-t-il dans la pièce jointe ?' } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    const accord = await screen.findByTestId('chat-cloud-consent');
    expect(apiMocks.streamMessage.mock.calls[0][0]).toMatchObject({ email_account_id: 'atelier', email_message_id: '42' });
    expect(accord).toHaveTextContent('pièce jointe');
    expect(accord).toHaveTextContent('OpenAI');
    expect(accord).not.toHaveTextContent('garder une fiche');
    expect(accord).not.toHaveTextContent('Autoriser l’envoi de tes fiches');
    expect(hasCloudConsent('documents', 'openai')).toBe(false);
    useEmailStore.setState({ currentAccountId: 'autre', currentMessageId: '77' });
    fireEvent.click(screen.getByRole('button', { name: 'Autoriser et envoyer' }));
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(2));
    expect(hasCloudConsent('documents', 'openai')).toBe(true);
    expect(hasCloudConsent('documents', 'openai', [MEMORY_CARDS_CATEGORY])).toBe(false);
    expect(apiMocks.streamMessage.mock.calls[1][0]).toMatchObject({
      resume_message_id: 'source', email_account_id: 'atelier', email_message_id: '42',
    });
    await waitFor(() => expect(input).toHaveValue(''));
  });

  it('annuler ne donne aucun accord et laisse la demande dans la saisie', async () => {
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      yield { type: 'memory_consent_required', conversation_id: 'conv-serveur', message_id: 'source',
        demande_envoyee: true, piece_recue: true, provider: 'openai', purpose: 'documents' };
    })());
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: 'Lis la pièce du mail de la mairie.' } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    await screen.findByTestId('chat-cloud-consent');
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    await waitFor(() => expect(screen.queryByTestId('chat-cloud-consent')).toBeNull());
    expect(hasCloudConsent('documents', 'openai')).toBe(false);
    expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1);
    expect(input).toHaveValue('Lis la pièce du mail de la mairie.');
  });

  it.each(['fermé', 'autre compte', 'autre message', 'rédaction'])('ne reprend pas le mail si %s', async (cas) => {
    useEmailStore.setState({ currentAccountId: 'atelier', currentMessageId: '42', isComposing: cas === 'rédaction' });
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      yield { type: 'done', conversation_id: 'conv-serveur' };
    })());
    const pieces = render(<PiecesRecues accountId={cas === 'autre compte' ? 'autre' : 'atelier'}
      messageId={cas === 'autre message' ? '43' : '42'} />);
    if (cas === 'fermé') pieces.unmount();
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: 'Qu’y a-t-il dans la pièce jointe ?' } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
    expect(apiMocks.streamMessage.mock.calls[0][0]).not.toHaveProperty('email_message_id');
  });

  it('un ancien accord ne provoque aucune nouvelle question quand aucune fiche ne part', async () => {
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      yield { type: 'text', conversation_id: 'conv-serveur', content: 'Réponse factice.' };
      yield { type: 'done', conversation_id: 'conv-serveur' };
    })());
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: 'Bonjour' } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('chat-cloud-consent')).toBeNull();
  });

  it('le signal serveur demande l’accord puis reprend la même source sans doublon utilisateur', async () => {
    let appels = 0;
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      appels++;
      if (appels === 1) yield { type: 'memory_consent_required', conversation_id: 'conv-serveur', message_id: 'source-serveur',
        provider: 'openai', purpose: 'llm', content: 'Accord requis.' };
      else { yield { type: 'text', conversation_id: 'conv-serveur', content: 'Réponse factice.' };
        yield { type: 'done', conversation_id: 'conv-serveur' }; }
    })());
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: 'Aide-moi à rédiger.' } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    const accord = await screen.findByTestId('chat-cloud-consent');
    expect(accord).toHaveTextContent('tes fiches mémoire');
    expect(accord).not.toHaveTextContent(MEMORY_CARDS_CATEGORY);
    // 0.91 (Bruno) : la demande dit que le message attend et ce que font les boutons.
    expect(accord).toHaveTextContent('Ta demande n’est pas encore partie et rien n’est enregistré dans ta mémoire');
    expect(input).toHaveValue('Aide-moi à rédiger.');
    expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Autoriser et envoyer' }));
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(2));
    expect(apiMocks.streamMessage.mock.calls[1][0]).toMatchObject({ resume_message_id: 'source-serveur', memory_card_grants: ['llm:openai'] });
    expect(hasCloudConsent('llm', 'openai', [MEMORY_CARDS_CATEGORY])).toBe(true);
    expect(useChatStore.getState().currentConversation()?.messages.filter(m => m.role === 'user')).toHaveLength(1);
    await waitFor(() => expect(input).toHaveValue(''));
    await waitFor(() => expect(useChatStore.getState().currentConversation()?.messages.filter(m => m.role === 'assistant').map(m => m.content)).toEqual(['Réponse factice.']));
  });

  it('0.91 (Nadia) : demande partie avec sa carte, seule la fiche attend, rien n’est renvoyé', async () => {
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      yield { type: 'memory_consent_required', conversation_id: 'conv-serveur', message_id: null, demande_partie: true,
        provider: 'openai', purpose: 'llm', content: 'Accord requis.' };
      yield { type: 'text', conversation_id: 'conv-serveur', content: 'Confirme la carte pour créer le contact.' };
      yield { type: 'done', conversation_id: 'conv-serveur' };
    })());
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: 'Ajoute un contact : Claire Rossi.' } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    const accord = await screen.findByTestId('chat-cloud-consent');
    expect(accord).not.toHaveTextContent('pas encore partie');
    expect(accord).toHaveTextContent('Ta demande est bien partie');
    await waitFor(() => expect(useChatStore.getState().currentConversation()?.messages
      .filter(m => m.role === 'assistant').map(m => m.content)).toEqual(['Confirme la carte pour créer le contact.']));
    expect(input).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: 'Autoriser' }));
    await waitFor(() => expect(screen.queryByTestId('chat-cloud-consent')).toBeNull());
    expect(hasCloudConsent('llm', 'openai', [MEMORY_CARDS_CATEGORY])).toBe(true);
    await new Promise(r => setTimeout(r, 20));
    expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1);
    expect(input).toHaveValue('');
  });

  it('0.91 (Bruno, vague 4) : la demande déjà partie au service ne se dit plus « pas encore partie »', async () => {
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      yield { type: 'memory_consent_required', conversation_id: 'conv-serveur', message_id: 'source-serveur',
        demande_envoyee: true, provider: 'openai', purpose: 'llm', content: 'Accord requis.' };
    })());
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: 'Souviens-toi que notre Odoo est en version 18.' } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    const accord = await screen.findByTestId('chat-cloud-consent');
    expect(accord).not.toHaveTextContent('pas encore partie');
    expect(accord).toHaveTextContent('Ta demande est déjà partie une fois chez OpenAI');
    expect(accord).toHaveTextContent('Rien n’y est enregistré');
    expect(accord).toHaveTextContent('la renvoie une seconde fois');
    expect(input).toHaveValue('Souviens-toi que notre Odoo est en version 18.');
  });

  it('0.91 (Karim, vague 4) : « Annuler » retire le message sans réponse, le renvoi n’en fait pas un doublon', async () => {
    let appels = 0;
    apiMocks.streamMessage.mockImplementation(() => (async function* () {
      appels++;
      if (appels === 1) yield { type: 'memory_consent_required', conversation_id: 'conv-serveur', message_id: 'source-serveur',
        demande_envoyee: false, provider: 'openai', purpose: 'llm', content: 'Accord requis.' };
      else { yield { type: 'text', conversation_id: 'conv-serveur', content: 'C’est noté.' };
        yield { type: 'done', conversation_id: 'conv-serveur' }; }
    })());
    // 0.91 (lot écran5) : un échange précédent garde la conversation ; vidée
    // par « Annuler », elle serait retirée (ChatInput.annulerConversationVide.091).
    useChatStore.getState().addMessage({ role: 'user', content: 'Bonjour.' }, 'conv-serveur');
    useChatStore.getState().addMessage({ role: 'assistant', content: 'Bonjour Karim.' }, 'conv-serveur');
    const messagesDe = (role: string) => useChatStore.getState().currentConversation()?.messages
      .filter(m => m.role === role).map(m => m.content).slice(1);
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: 'Souviens-toi que mon TJM est de 650 €.' } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    await screen.findByTestId('chat-cloud-consent');
    expect(messagesDe('user')).toEqual(['Souviens-toi que mon TJM est de 650 €.']);
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    await waitFor(() => expect(screen.queryByTestId('chat-cloud-consent')).toBeNull());
    // Le fil ne garde pas le message resté sans réponse ; la saisie le garde.
    expect(messagesDe('user')).toEqual([]);
    expect(apiMocks.retirerMessageSansReponse).toHaveBeenCalledWith('conv-serveur', 'source-serveur', false);
    expect(input).toHaveValue('Souviens-toi que mon TJM est de 650 €.');
    // Renvoi (accord donné entre-temps) : un seul message, une demande neuve.
    grantCloudConsent('llm', 'openai', [MEMORY_CARDS_CATEGORY]);
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(2));
    expect(apiMocks.streamMessage.mock.calls[1][0].resume_message_id).toBeUndefined();
    await waitFor(() => expect(messagesDe('assistant')).toEqual(['C’est noté.']));
    expect(messagesDe('user')).toEqual(['Souviens-toi que mon TJM est de 650 €.']);
  });
});

it('R2 : permet de choisir explicitement un échange sans fiches', async () => {
  vi.clearAllMocks();
  useStatusStore.setState({ connectionState: 'connected' });
  useChatStore.setState({ conversations: [{ id: 'conv-serveur', title: 'Conversation', messages: [], createdAt: new Date(), updatedAt: new Date(), synced: true }], currentConversationId: 'conv-serveur', isStreaming: false, queuedPrompt: null });
  apiMocks.getLLMConfig.mockResolvedValue({ provider: 'ollama', model: 'factice', available_models: ['factice'], available: true });
  apiMocks.streamMessage.mockImplementation(() => (async function* () {
    yield { type: 'done', conversation_id: 'conv-serveur' };
  })());
  render(<ChatInput />);
  const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
  await waitFor(() => expect(apiMocks.getLLMConfig).toHaveBeenCalled());
  const option = screen.getByRole('checkbox', { name: 'Utiliser les fiches mémoire' });
  expect(option).toBeChecked();
  fireEvent.click(option);
  fireEvent.change(input, { target: { value: 'Sans mes fiches cette fois.' } });
  fireEvent.click(screen.getByTestId('chat-send-btn'));
  await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
  expect(apiMocks.streamMessage.mock.calls[0][0]).toMatchObject({ include_memory: false });
});
