import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { PLACEHOLDER_COMPOSEUR } from '../../lib/etabli';
import { beforeEach, describe, expect, it, vi } from 'vitest';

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
import { installLocalStorageStub } from '../../test/localStorage-stub';

const FLASH = 'mistral-5-0-flash';
const LARGE = 'mistral-large-4-0';
const DEMANDE = 'Prépare le compte rendu de la visite de Chantelle.';
const TEXTE = "Mistral 5 Flash est une préversion. Mistral peut se servir de ce que tu lui envoies pour entraîner ses modèles, même si tu as refusé l'entraînement dans ton compte. Pour les dossiers de tes clients, prends plutôt Mistral Large 4.0 : environ deux centimes la demande, au lieu d'un demi-centime.";
const profil = (model: string, choix = false) => ({
  provider: 'mistral', model, available_models: [FLASH, LARGE, model], available: true, choix_mistral_fait: choix,
});

beforeEach(() => {
  vi.clearAllMocks();
  installLocalStorageStub();
  useStatusStore.setState({ connectionState: 'connected' });
  useChatStore.setState({ conversations: [
    { id: 'conv-serveur', title: 'Nouvelle conversation', messages: [],
      createdAt: new Date(), updatedAt: new Date(), synced: true },
  ], currentConversationId: 'conv-serveur', isStreaming: false, queuedPrompt: null });
  usePanelStore.setState({ showSettings: false });
  apiMocks.getLLMConfig.mockResolvedValue(profil(FLASH));
  apiMocks.setLLMConfig.mockImplementation(async (_f, cible) => {
    const resultat = profil(cible, true);
    apiMocks.getLLMConfig.mockResolvedValue(resultat);
    return resultat;
  });
  const reponse = async function* () { yield { type: 'text', content: 'Réponse de test.' }; };
  apiMocks.streamMessage.mockImplementation(reponse);
  apiMocks.streamDeepResearch.mockImplementation(reponse);
});

async function saisir(recherche = false, accord = true) {
  if (accord) grantCloudConsent('llm', 'mistral', ['message saisi']);
  render(<ChatInput />);
  const champ = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
  await screen.findByRole('button', { name: 'Modèle de conversation' });
  fireEvent.change(champ, { target: { value: DEMANDE } });
  fireEvent.click(recherche ? screen.getByLabelText('Lancer une recherche approfondie') : screen.getByTestId('chat-send-btn'));
  return champ;
}

describe('Préversion de Mistral avant la première demande', () => {
  it.each(['Continuer avec 5 Flash', 'Passer à Mistral Large 4.0'])('attend %s puis envoie exactement une fois le texte initial', async libelle => {
    const champ = await saisir();
    const boite = await screen.findByRole('dialog');
    expect(boite).toHaveAccessibleDescription(TEXTE);
    expect(champ).toHaveValue(DEMANDE);
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    expect(apiMocks.setLLMConfig).not.toHaveBeenCalled();
    const bouton = screen.getByText(libelle);
    fireEvent.click(bouton);
    fireEvent.click(bouton);
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
    expect(apiMocks.streamMessage.mock.calls[0][0].message).toBe(DEMANDE);
    expect(apiMocks.setLLMConfig).toHaveBeenCalledTimes(1);
    expect(apiMocks.setLLMConfig).toHaveBeenCalledWith('mistral', libelle.startsWith('Continuer') ? FLASH : LARGE,
      undefined, undefined, undefined, FLASH);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('fermer ne perd ni le texte ni la question, même si le service est déjà autorisé', async () => {
    const champ = await saisir();
    fireEvent.click(await screen.findByLabelText('Fermer sans choisir'));
    expect(apiMocks.setLLMConfig).not.toHaveBeenCalled();
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    expect(champ).toHaveValue(DEMANDE);
    fireEvent.keyDown(champ, { key: 'Enter' });
    expect(await screen.findByRole('dialog')).toHaveAccessibleDescription(TEXTE);
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
  });

  it('le choix ne donne pas l’accord de transfert', async () => {
    const champ = await saisir(false, false);
    fireEvent.click(await screen.findByText('Continuer avec 5 Flash'));
    await screen.findByTestId('chat-cloud-consent');
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    expect(champ).toHaveValue(DEMANDE);
    fireEvent.click(screen.getByText('Autoriser et envoyer'));
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
  });

  it('après un refus d’écriture, le texte attend une décision enregistrée', async () => {
    apiMocks.setLLMConfig.mockRejectedValueOnce(new Error('Échec simulé'));
    const champ = await saisir();
    fireEvent.click(await screen.findByText('Passer à Mistral Large 4.0'));
    expect(await screen.findByRole('alert')).toHaveTextContent(/enregistrer/);
    expect(champ).toHaveValue(DEMANDE);
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText('Passer à Mistral Large 4.0'));
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
  });

  it('une recherche approfondie attend aussi le choix, puis reprend la même recherche', async () => {
    await saisir(true);
    expect(apiMocks.streamDeepResearch).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByText('Passer à Mistral Large 4.0'));
    await waitFor(() => expect(apiMocks.streamDeepResearch).toHaveBeenCalledTimes(1));
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
  });

  it('la file de l’accueil conserve la demande et le nom de Nano', async () => {
    grantCloudConsent('llm', 'mistral', ['message saisi']);
    apiMocks.getLLMConfig.mockResolvedValue(profil('mistral-5-nano'));
    useChatStore.setState({ queuedPrompt: DEMANDE });
    render(<ChatInput />);
    const boite = await screen.findByRole('dialog');
    expect(boite).toHaveAccessibleDescription(/Mistral 5 Nano est une préversion/);
    expect(boite).not.toHaveTextContent('demi-centime');
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText('Continuer avec 5 Nano'));
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
    expect(apiMocks.streamMessage.mock.calls[0][0].message).toBe(DEMANDE);
  });

  it.each([profil(LARGE), profil('mistral-large-4'), profil(FLASH, true), { ...profil(FLASH), provider: 'ollama' }])(
    'aucune nouvelle question pour %j', async config => {
      apiMocks.getLLMConfig.mockResolvedValue(config);
      await saisir();
      await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
      expect(apiMocks.setLLMConfig).not.toHaveBeenCalled();
      expect(screen.queryByRole('dialog')).toBeNull();
    });
});

it('un changement de service en cours de lecture ne laisse pas partir la demande sous l’ancien nom', async () => {
  grantCloudConsent('llm', 'mistral', ['message saisi']);
  apiMocks.getLLMConfig.mockResolvedValueOnce(profil(LARGE));
  render(<ChatInput />);
  const champ = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
  await screen.findByRole('button', { name: 'Modèle de conversation' });
  fireEvent.change(champ, { target: { value: DEMANDE } });
  let rendre!: () => void;
  apiMocks.getLLMConfig.mockImplementationOnce(() => new Promise(resolve => {
    rendre = () => resolve(profil(FLASH));
  }));
  fireEvent(window, new Event('therese:llm-config-changed'));
  fireEvent.keyDown(champ, { key: 'Enter' });
  rendre();
  await screen.findByText('Préversion');
  expect(apiMocks.streamMessage).not.toHaveBeenCalled();
  expect(champ).toHaveValue(DEMANDE);
  fireEvent.keyDown(champ, { key: 'Enter' });
  expect(await screen.findByRole('dialog')).toHaveAccessibleDescription(TEXTE);
});
