import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { hasCloudConsent, MEMORY_CARDS_CATEGORY } from '../../lib/consent';
import { formatMessageFromResponse } from '../../hooks/useConversationSync';
import { ApiError } from '../../services/api/core';
import { useChatStore } from '../../stores/chatStore';
import { usePanelStore } from '../../stores/panelStore';
import { useStatusStore } from '../../stores/statusStore';
import { installLocalStorageStub } from '../../test/localStorage-stub';
import { ChatInput } from './ChatInput';
import { MessageBubble } from './MessageBubble';

const api = vi.hoisted(() => ({
  etatSync: vi.fn(),
  getLLMConfig: vi.fn(),
  previsualiserDossierProjet: vi.fn(),
  streamMessage: vi.fn(),
}));

vi.mock('../../services/api', async () => ({
  ...api,
  ApiError: (await import('../../services/api/core')).ApiError,
}));
vi.mock('../../hooks/useAutosave', () => ({
  useAutosave: () => ({
    saveDraft: vi.fn(), restoreDraft: vi.fn(() => ''), clearDraft: vi.fn(), lastSavedAt: null,
  }),
}));
vi.mock('../../hooks/useFileDrop', () => ({ useFileDrop: () => ({ isDragging: false }) }));
vi.mock('./SlashCommandsMenu', () => ({
  SlashCommandsMenu: () => null, detectSlashCommand: () => false,
}));
vi.mock('./ActionChips', () => ({ ActionChips: () => null }));
vi.mock('../files/DropZone', () => ({ InlineDropZone: () => null, FileChip: () => null }));
vi.mock('./VoiceDictationButton', () => ({ VoiceDictationButton: () => null }));

async function* reponseFictive() {
  yield { type: 'text', content: 'Voici les mesures relevées.' };
  yield {
    type: 'done', content: '', conversation_id: 'conversation-pompes', message_id: 'bilan',
    references_dossier: ['atelier/mesures.txt'],
  };
}

async function afficherApercu() {
  render(<ChatInput />);
  const champ = screen.getByTestId('chat-message-input');
  fireEvent.change(champ, { target: { value: 'Résume les mesures du dossier.' } });
  fireEvent.click(await screen.findByRole('button', { name: 'Analyser le dossier du projet' }));
  const dialogue = await screen.findByRole('dialog', { name: 'Fichiers du dossier à analyser' });
  return { champ, dialogue };
}

const apercuFictif = {
  id: 'lot-pompes',
  lus: [{ chemin: 'atelier/mesures.txt', format: 'txt', octets: 32 }],
  ignores: [{ chemin: 'export.zzz', format: 'zzz', octets: 16, motif: 'Format non pris en charge' }],
  octets_lus: 32,
  fournisseur: 'ollama',
  modele: 'gemma4-tia:latest',
  adresse: 'http://127.0.0.1:18508',
  destination: null,
  inventaire_partiel: false,
};

describe('Analyse du dossier déjà rattaché à un projet', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.etatSync.mockResolvedValue({
      racine: '/documents-fictifs/projet-pompes', generation: 1, dernier_plan: null, run: null,
    });
    api.getLLMConfig.mockResolvedValue({
      provider: 'ollama', model: 'gemma4-tia:latest', available_models: [], available: true,
    });
    api.previsualiserDossierProjet.mockResolvedValue(apercuFictif);
    api.streamMessage.mockImplementation(reponseFictive);
    useStatusStore.setState({ connectionState: 'connected' });
    usePanelStore.setState({ showSettings: false, requestedSettingsTab: null });
    useChatStore.setState({
      conversations: [{
        id: 'conversation-pompes', title: 'Pompes', projectId: 'projet-pompes',
        memoryScope: 'project', messages: [], synced: true,
        createdAt: new Date(), updatedAt: new Date(),
      }],
      currentConversationId: 'conversation-pompes', isStreaming: false, queuedPrompt: null,
    });
  });

  it('présente le lot et garde le brouillon en cas d’annulation', async () => {
    const { champ, dialogue } = await afficherApercu();

    expect(dialogue).toHaveTextContent('atelier/mesures.txt');
    expect(dialogue).toHaveTextContent('32 octets');
    expect(dialogue).toHaveTextContent('export.zzz');
    expect(dialogue).toHaveTextContent('Format non pris en charge');
    expect(dialogue).toHaveTextContent('gemma4-tia:latest');
    expect(dialogue).toHaveTextContent('http://127.0.0.1:18508');
    expect(api.streamMessage).not.toHaveBeenCalled();

    fireEvent.click(within(dialogue).getByRole('button', { name: 'Annuler' }));
    await waitFor(() => expect(dialogue).not.toBeInTheDocument());
    expect(champ).toHaveValue('Résume les mesures du dossier.');
    expect(api.streamMessage).not.toHaveBeenCalled();
  });

  it('garde la commande au clavier pendant la lecture et lui rend le focus après annulation', async () => {
    let terminerLaLecture = () => {};
    api.previsualiserDossierProjet.mockImplementationOnce(() => new Promise(resolve => {
      terminerLaLecture = () => resolve(apercuFictif);
    }));

    render(<ChatInput />);
    fireEvent.change(screen.getByTestId('chat-message-input'), { target: { value: 'Compare les rapports.' } });
    const commande = await screen.findByRole('button', { name: 'Analyser le dossier du projet' });
    commande.focus();
    fireEvent.click(commande);

    expect(commande).toHaveFocus();
    expect(commande).toBeEnabled();
    expect(commande).toHaveAttribute('aria-disabled', 'true');
    fireEvent.click(commande);
    expect(api.previsualiserDossierProjet).toHaveBeenCalledTimes(1);

    terminerLaLecture();
    const dialogue = await screen.findByRole('dialog', { name: 'Fichiers du dossier à analyser' });
    const annuler = within(dialogue).getByRole('button', { name: 'Annuler' });
    await waitFor(() => expect(annuler).toHaveFocus());
    fireEvent.click(annuler);
    await waitFor(() => expect(commande).toHaveFocus());
  });

  it.each(['Annuler', 'Autoriser et envoyer'])(
    'annonce les documents du dossier, sans accorder les fiches mémoire, puis respecte « %s »',
    async choix => {
      installLocalStorageStub();
      const model = 'hf:Qwen/Qwen3.8-27B';
      api.getLLMConfig.mockResolvedValue({
        provider: 'synthetic', model, available_models: [model], available: true,
        consent_provider: 'synthetic', consent_label: 'Synthetic',
      });
      api.previsualiserDossierProjet.mockResolvedValue({
        ...apercuFictif, fournisseur: 'synthetic', modele: model, adresse: null, destination: 'Synthetic',
      });
      const { champ, dialogue } = await afficherApercu();
      expect(dialogue).toHaveTextContent(/les fiches mémoire restent de côté pour cet envoi/i);
      fireEvent.click(within(dialogue).getByRole('button', { name: 'Confirmer et envoyer' }));

      const accord = await screen.findByRole('alertdialog');
      expect(accord).toHaveAccessibleName('Autoriser le premier envoi de documents à Synthetic ?');
      expect(accord).toHaveTextContent('le texte extrait des fichiers du dossier');
      expect(accord).not.toHaveTextContent(/fiches mémoire/i);
      expect(api.streamMessage).not.toHaveBeenCalled();
      expect(hasCloudConsent('documents', 'synthetic')).toBe(false);
      fireEvent.click(within(accord).getByRole('button', { name: choix }));
      await waitFor(() => expect(accord).not.toBeInTheDocument());
      if (choix === 'Annuler') {
        expect(api.streamMessage).not.toHaveBeenCalled();
        expect(champ).toHaveValue('Résume les mesures du dossier.');
        expect(hasCloudConsent('documents', 'synthetic')).toBe(false);
      } else {
        await waitFor(() => expect(api.streamMessage).toHaveBeenCalledTimes(1));
        expect(api.streamMessage.mock.calls[0][0]).toMatchObject({
          dossier_apercu_id: 'lot-pompes', dossier_confirme: true,
          include_memory: false, memory_card_grants: [], memory_card_purpose: 'documents',
        });
        expect(hasCloudConsent('documents', 'synthetic')).toBe(true);
        expect(hasCloudConsent('documents', 'synthetic', [MEMORY_CARDS_CATEGORY])).toBe(false);
      }
    },
  );

  it('envoie une seule fois après confirmation, même avec un modèle local', async () => {
    const { dialogue } = await afficherApercu();

    expect(within(dialogue).getByText(/les fiches mémoire restent de côté pour cet envoi/i)).toBeVisible();
    expect(api.streamMessage).not.toHaveBeenCalled();
    fireEvent.click(within(dialogue).getByRole('button', { name: 'Confirmer et envoyer' }));

    await waitFor(() => expect(api.streamMessage).toHaveBeenCalledTimes(1));
    expect(api.streamMessage.mock.calls[0][0]).toMatchObject({
      conversation_id: 'conversation-pompes',
      dossier_apercu_id: 'lot-pompes',
      dossier_confirme: true,
      message: 'Résume les mesures du dossier.',
    });
    expect(api.streamMessage.mock.calls[0][0].disable_tools).not.toBe(true);
    await waitFor(() => {
      const reponse = useChatStore.getState().currentConversation()?.messages.at(-1);
      expect(reponse?.referencesDossier).toEqual(['atelier/mesures.txt']);
    });
  });

  it('explique une panne serveur sans afficher sa réponse brute et restitue le brouillon', async () => {
    useStatusStore.setState({ notifications: [] });
    api.streamMessage.mockImplementationOnce(async function* () {
      yield await Promise.reject(new ApiError(502, 'Bad Gateway', 'TRACE-FOURNISSEUR-FICTIF'));
    });
    const { champ, dialogue } = await afficherApercu();
    fireEvent.click(within(dialogue).getByRole('button', { name: 'Confirmer et envoyer' }));

    await waitFor(() => {
      expect(useStatusStore.getState().notifications.at(-1)?.message).toBe(
        'L’analyse du dossier est indisponible. Réessaie dans un instant.',
      );
      expect(champ).toHaveValue('Résume les mesures du dossier.');
    });
    expect(api.streamMessage).toHaveBeenCalledTimes(1);
  });

  it('affiche les chemins relatifs des sources en rouvrant la réponse', () => {
    const message = formatMessageFromResponse({
      id: 'bilan',
      conversation_id: 'conversation-pompes',
      role: 'assistant',
      content: 'Voici les mesures relevées.',
      created_at: '2026-12-01T10:00:00Z',
      model: null,
      tokens_in: null,
      tokens_out: null,
      extra_data: JSON.stringify({
        references_dossier: ['atelier/mesures.txt', 'bureau/mesures.txt'],
        provenance_documents: 'documents',
      }),
    });
    render(<MessageBubble message={message} />);

    expect(screen.getByText('Voici les mesures relevées.')).toBeInTheDocument();
    expect(screen.getByText('atelier/mesures.txt')).toBeInTheDocument();
    expect(screen.getByText('bureau/mesures.txt')).toBeInTheDocument();
  });
});
