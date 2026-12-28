import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useRef } from 'react';
import { PLACEHOLDER_COMPOSEUR } from '../../lib/etabli';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { usePanelStore } from '../../stores/panelStore';
import { useStatusStore } from '../../stores/statusStore';
import { useAccessibilityStore } from '../../stores/accessibilityStore';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { ChatInput } from './ChatInput';

const apiMocks = vi.hoisted(() => ({
  getLLMConfig: vi.fn(),
  getWorkingDirectory: vi.fn(),
  getEmailAuthStatus: vi.fn(),
  setLLMConfig: vi.fn(),
  streamMessage: vi.fn(),
  streamDeepResearch: vi.fn(),
  indexFile: vi.fn(),
  createConversation: vi.fn().mockResolvedValue({ id: 'conv-serveur', title: 'Nouvelle conversation' }),
}));
const ouvrirLeSelecteur = vi.hoisted(() => vi.fn());
const navigateur = vi.hoisted(() => ({ bureau: false }));

vi.mock('@tauri-apps/plugin-dialog', () => ({ open: ouvrirLeSelecteur }));
vi.mock('../../lib/utils', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../lib/utils')>(),
  isTauri: () => navigateur.bureau,
}));
vi.mock('../../services/api/config', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../services/api/config')>(),
  getWorkingDirectory: apiMocks.getWorkingDirectory,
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
vi.mock('./VoiceDictationButton', () => ({
  VoiceDictationButton: ({ onError }: { onError: (message: string) => void }) => (
    <button type="button" onClick={() => onError('Micro indisponible')}>Simuler erreur dictée</button>
  ),
}));

describe('ChatInput sans modèle', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    ouvrirLeSelecteur.mockReset();
    apiMocks.getWorkingDirectory.mockReset().mockResolvedValue(null);
    apiMocks.streamMessage.mockReset();
    navigateur.bureau = false;
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'ollama',
      model: 'gemma4-tia:latest',
      available_models: ['gemma4-tia:latest'],
      available: false,
    });
    useStatusStore.setState({ connectionState: 'connected' });
    useChatStore.setState({
      conversations: [],
      currentConversationId: null,
      isStreaming: false,
      queuedPrompt: null,
    });
    usePanelStore.setState({ showSettings: false, requestedSettingsTab: null });
    useAccessibilityStore.setState({ showKeyboardHints: true });
  });

  describe('Suivi de la réponse à un mail', () => {
    const message = "Préviens-moi si Bérengère ne m'a pas répondu mardi";
    const modele = { provider: 'mistral', model: 'factice', available_models: ['factice'], available: true };

    beforeEach(() => {
      apiMocks.getEmailAuthStatus.mockReset().mockResolvedValue({ connected: true });
      apiMocks.streamMessage.mockImplementation(async function* () { yield { type: 'done' }; });
    });

    it('demande l’accord avant de rechercher le mail avec le modèle choisi', async () => {
      apiMocks.getLLMConfig.mockResolvedValue(modele);
      render(<ChatInput />);
      const saisie = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
      fireEvent.change(saisie, { target: { value: message } });
      fireEvent.click(screen.getByTestId('chat-send-btn'));
      expect(await screen.findByTestId('chat-cloud-consent')).toHaveTextContent('Mistral');
      expect(apiMocks.streamMessage).not.toHaveBeenCalled();
      fireEvent.click(screen.getByRole('button', { name: 'Autoriser et envoyer' }));
      await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
      expect(apiMocks.streamMessage.mock.calls[0][0].message).toBe(message);
      expect(apiMocks.streamMessage.mock.calls[0][0].locale_seulement).toBeUndefined();
    });

    it.each(['sans boîte', 'sans modèle', 'état inconnu'])('garde le choix local du mail, %s', async (cas) => {
      if (cas !== 'sans modèle') apiMocks.getLLMConfig.mockResolvedValue(modele);
      if (cas === 'sans boîte') apiMocks.getEmailAuthStatus.mockResolvedValue({ connected: false });
      if (cas === 'état inconnu') apiMocks.getEmailAuthStatus.mockRejectedValue(new Error('Indisponible'));
      render(<ChatInput />);
      if (cas === 'sans modèle') await screen.findByTestId('chat-model-unavailable');
      else await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
      fireEvent.change(screen.getByTestId('chat-message-input'), { target: { value: message } });
      fireEvent.click(screen.getByTestId('chat-send-btn'));
      await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledWith(
        expect.objectContaining({ message, locale_seulement: true }), expect.any(AbortSignal),
      ));
      expect(screen.queryByTestId('chat-cloud-consent')).toBeNull();
      if (cas === 'sans modèle') expect(apiMocks.getEmailAuthStatus).not.toHaveBeenCalled();
    });
  });

  it('explique l’absence de modèle, bloque l’envoi au modèle et ouvre les réglages IA', async () => {
    render(<ChatInput />);

    expect(await screen.findByTestId('chat-model-unavailable')).toHaveTextContent('Choisis d’abord un modèle');
    const saisie = screen.getByTestId('chat-message-input');
    fireEvent.change(saisie, { target: { value: 'Rédige un texte.' } });
    expect(screen.getByTestId('chat-send-btn')).toBeDisabled();
    fireEvent.keyDown(saisie, { key: 'Enter' });

    fireEvent.click(screen.getByRole('button', { name: 'Ouvrir les réglages IA' }));
    expect(usePanelStore.getState().showSettings).toBe(true);
    expect(usePanelStore.getState().requestedSettingsTab).toBe('ai');
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
  });

  it.each([
    'Comment je fais une sauvegarde ?',
    'Comment révoquer mon consentement à Mistral ?',
    'Qu’as-tu fait cette semaine ?',
  ])('transmet au poste même sans modèle disponible la question « %s »', async message => {
    apiMocks.streamMessage.mockImplementationOnce(async function* () {
      yield { type: 'text', content: 'Voici où le vérifier.' };
      yield { type: 'done' };
    });
    render(<ChatInput />);
    await screen.findByTestId('chat-model-unavailable');
    const saisie = screen.getByTestId('chat-message-input');
    fireEvent.change(saisie, { target: { value: message } });
    expect(screen.getByTestId('chat-send-btn')).toBeEnabled();
    fireEvent.keyDown(saisie, { key: 'Enter' });
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledWith(
      expect.objectContaining({ message, locale_seulement: true }), expect.any(AbortSignal),
    ));
    await waitFor(() => expect(useChatStore.getState().currentConversation()?.messages.at(-1)?.content)
      .toBe('Voici où le vérifier.'));
  });

  it('adresse la demande de rappel au moteur local quand le modèle est indisponible', async () => {
    apiMocks.streamMessage.mockImplementationOnce(async function* () {
      yield { type: 'text', content: 'Je ne sais pas encore sonner à l’heure dite.' };
      yield { type: 'done' };
    });
    render(<ChatInput />);
    await screen.findByTestId('chat-model-unavailable');
    const saisie = screen.getByTestId('chat-message-input');
    fireEvent.change(saisie, { target: { value: 'Rappelle-moi à 10 h' } });
    const envoi = screen.getByTestId('chat-send-btn');
    expect(envoi).toBeEnabled();
    fireEvent.click(envoi);
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledWith(
      expect.objectContaining({ message: 'Rappelle-moi à 10 h', locale_seulement: true }),
      expect.any(AbortSignal),
    ));
    await waitFor(() => expect(useChatStore.getState().currentConversation()?.messages.at(-1)?.content)
      .toBe('Je ne sais pas encore sonner à l’heure dite.'));
    expect(screen.queryByTestId('chat-model-unavailable')).toBeNull();
    fireEvent.change(saisie, { target: { value: 'Rédige un texte.' } });
    expect(screen.getByTestId('chat-model-unavailable')).toBeVisible();
    expect(envoi).toBeDisabled();
  });

  it('ne propose pas d’ouvrir les réglages IA quand ils sont déjà ouverts (B-202)', async () => {
    usePanelStore.setState({ showSettings: true, requestedSettingsTab: 'ai' });
    render(<ChatInput />);

    const bandeau = await screen.findByTestId('chat-model-unavailable');
    expect(bandeau).toHaveTextContent('Choisis d’abord un modèle');
    expect(screen.queryByRole('button', { name: 'Ouvrir les réglages IA' })).not.toBeInTheDocument();
    expect(bandeau).toHaveTextContent('Les réglages sont ouverts');
  });

  it('B-1712 : rend le focus au bouton après fermeture des réglages IA par Échap', async () => {
    function FenetreDeReglages() {
      const ouverte = usePanelStore((state) => state.showSettings);
      const fermer = usePanelStore((state) => state.closeSettings);
      const dialogueRef = useRef<HTMLDivElement>(null);
      useDialogFocusTrap(dialogueRef, { active: ouverte, onEscape: fermer, isolateBackground: true });
      return (
        <>
          <ChatInput />
          {ouverte && (
            <div ref={dialogueRef} role="dialog" aria-modal="true" aria-label="Réglages IA">
              <button type="button" onClick={fermer}>Fermer les réglages</button>
            </div>
          )}
        </>
      );
    }

    render(<FenetreDeReglages />);
    await screen.findByTestId('chat-model-unavailable');
    const declencheur = screen.getByRole('button', { name: 'Ouvrir les réglages IA' });
    declencheur.focus();
    fireEvent.click(declencheur);
    expect(screen.getByRole('dialog', { name: 'Réglages IA' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ouvrir les réglages IA' })).not.toBeInTheDocument();

    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(document.activeElement).toBe(declencheur);
  });

  it('bloque aussi l’envoi pendant la vérification initiale du modèle', () => {
    apiMocks.getLLMConfig.mockReturnValue(new Promise(() => {}));

    render(<ChatInput />);

    expect(screen.getByTestId('chat-message-input')).toBeDisabled();
    expect(screen.getByPlaceholderText('Vérification du modèle disponible...')).toBeInTheDocument();
    expect(screen.getByTestId('chat-send-btn')).toBeDisabled();
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
  });

  it('conserve une erreur de dictée jusqu’à sa fermeture explicite', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'ollama', model: 'gemma4-tia:latest',
      available_models: ['gemma4-tia:latest'], available: true,
    });
    render(<ChatInput />);
    await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);

    fireEvent.click(screen.getByRole('button', { name: 'Simuler erreur dictée' }));

    expect(screen.getByRole('alert')).toHaveTextContent('Micro indisponible');
    fireEvent.click(screen.getByRole('button', { name: 'Fermer l’erreur de dictée' }));
    expect(screen.queryByText('Micro indisponible')).not.toBeInTheDocument();
  });

  it('explique où déposer un fichier quand le chat est ouvert dans un navigateur', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'ollama', model: 'gemma4-tia:latest',
      available_models: ['gemma4-tia:latest'], available: true,
    });
    const { container } = render(<ChatInput />);
    const message = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    fireEvent.change(message, { target: { value: 'Voici mon message' } });

    fireEvent.click(screen.getByRole('button', { name: 'Joindre un fichier' }));

    expect(screen.getByText(/application de bureau THÉRÈSE/)).toHaveTextContent(/ajouter un fichier à un projet/i);
    expect(ouvrirLeSelecteur).not.toHaveBeenCalled();
    expect(container.querySelector('input[type="file"]')).toBeNull();
    expect(apiMocks.indexFile).not.toHaveBeenCalled();
    expect(screen.getByTestId('chat-send-btn')).toBeEnabled();
    fireEvent.click(screen.getByRole('button', { name: 'Fermer l’information sur les pièces jointes' }));
    expect(screen.queryByText(/application de bureau THÉRÈSE/)).not.toBeInTheDocument();
  });

  it('explique une erreur du sélecteur de bureau et permet de le rouvrir', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'ollama', model: 'gemma4-tia:latest',
      available_models: ['gemma4-tia:latest'], available: true,
    });
    navigateur.bureau = true;
    ouvrirLeSelecteur.mockRejectedValueOnce(new Error('Sélecteur indisponible')).mockResolvedValueOnce(null);
    render(<ChatInput />);
    await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    const joindre = screen.getByRole('button', { name: 'Joindre un fichier' });

    fireEvent.click(joindre);
    expect(await screen.findByText(/Impossible d’ouvrir le sélecteur de fichiers/)).toBeInTheDocument();
    expect(apiMocks.indexFile).not.toHaveBeenCalled();

    fireEvent.click(joindre);
    await waitFor(() => expect(ouvrirLeSelecteur).toHaveBeenCalledTimes(2));
    expect(screen.queryByText(/Impossible d’ouvrir le sélecteur de fichiers/)).not.toBeInTheDocument();
    expect(apiMocks.indexFile).not.toHaveBeenCalled();
  });

  it.each([
    ['Linux x86_64', { ctrlKey: true }],
    ['MacIntel', { metaKey: true }],
  ])('ouvre le sélecteur depuis le brouillon sur %s et le conserve après annulation', async (plateforme, modificateur) => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'ollama', model: 'gemma4-tia:latest',
      available_models: ['gemma4-tia:latest'], available: true,
    });
    navigateur.bureau = true;
    ouvrirLeSelecteur.mockResolvedValue(null);
    const simulation = vi.spyOn(navigator, 'platform', 'get').mockReturnValue(plateforme);
    try {
      render(<ChatInput />);
      const saisie = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
      saisie.focus();
      fireEvent.change(saisie, { target: { value: 'Voici mon brouillon.' } });

      fireEvent.keyDown(saisie, { key: 'o', ...modificateur });
      fireEvent.keyDown(saisie, { key: 'o', repeat: true, ...modificateur });

      await waitFor(() => expect(ouvrirLeSelecteur).toHaveBeenCalledTimes(1));
      expect(ouvrirLeSelecteur).toHaveBeenCalledWith(expect.objectContaining({ title: 'Joindre un fichier' }));
      expect(saisie).toHaveValue('Voici mon brouillon.');
      expect(apiMocks.indexFile).not.toHaveBeenCalled();
      expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    } finally {
      simulation.mockRestore();
    }
  });

  it('masque immédiatement les indications de raccourcis selon le réglage d’accessibilité', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'ollama', model: 'gemma4-tia:latest',
      available_models: ['gemma4-tia:latest'], available: true,
    });
    render(<ChatInput />);
    await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    expect(screen.getByText(/nouvelle ligne/)).toBeInTheDocument();
    // B-1375 : ⌘K s'annonce « rechercher », comme le bouton de l'en-tête.
    expect(screen.getByText(/\brechercher\b/)).toBeInTheDocument();

    act(() => useAccessibilityStore.setState({ showKeyboardHints: false }));
    expect(screen.queryByText(/nouvelle ligne/)).not.toBeInTheDocument();
    expect(screen.queryByText(/\brechercher\b/)).not.toBeInTheDocument();
  });

  describe('Écriture hors du dossier de travail', () => {
    const message = 'Écris le mot test dans le fichier /tmp/essai.txt.';
    const modele = {
      provider: 'anthropic', model: 'modele-test', available_models: ['modele-test'], available: true,
    };

    it.each([true, false])('obtient le refus sans accord préalable, modèle disponible = %s', async (disponible) => {
      if (disponible) apiMocks.getLLMConfig.mockResolvedValue(modele);
      apiMocks.getWorkingDirectory.mockResolvedValue({ path: '/tmp/mon-agent', exists: true });
      apiMocks.streamMessage.mockImplementationOnce(async function* () {
        yield { type: 'text', content: 'Aucun fichier créé ni modifié.' };
        yield { type: 'done' };
      });
      render(<ChatInput />);
      if (disponible) await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
      else await screen.findByTestId('chat-model-unavailable');
      const saisie = screen.getByTestId('chat-message-input');
      fireEvent.change(saisie, { target: { value: message } });
      expect(screen.getByTestId('chat-send-btn')).toBeEnabled();
      expect(screen.queryByTestId('chat-model-unavailable')).toBeNull();
      fireEvent.keyDown(saisie, { key: 'Enter' });
      await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledWith(
        expect.objectContaining({ message, locale_seulement: true }), expect.any(AbortSignal),
      ));
      expect(apiMocks.streamMessage.mock.calls[0][0].disable_tools).not.toBe(true);
      await waitFor(() => expect(useChatStore.getState().currentConversation()?.messages.at(-1)?.content)
        .toBe('Aucun fichier créé ni modifié.'));
      expect(screen.queryByTestId('chat-cloud-consent')).toBeNull();
      expect(screen.queryByTestId('chat-model-unavailable')).toBeNull();
      fireEvent.change(saisie, { target: { value: 'Rédige un texte.' } });
      fireEvent.keyDown(saisie, { key: 'Enter' });
      if (disponible) expect(await screen.findByTestId('chat-cloud-consent')).toHaveTextContent('Anthropic');
      else expect(screen.getByTestId('chat-send-btn')).toBeDisabled();
      expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1);
    });

    it.each([
      ['/tmp', '/tmp/essai.txt'],
      ['/tmp', 'essai.txt'],
      [null, '/tmp/essai.txt'],
      ['/autre', '/tmp/essai.txt. Puis résume ce texte'],
      ['/tmp/mon-agent', '/tmp/mon-agent/./devis.txt'],
      ['/tmp/mon-agent', '/tmp/mon-agent//devis.txt'],
      ['C:/Dossier', 'c:/dossier/devis.txt'],
    ])('garde le premier accord avec le dossier %s et la cible %s', async (path, cible) => {
      apiMocks.getLLMConfig.mockResolvedValue(modele);
      apiMocks.getWorkingDirectory.mockResolvedValue({ path, exists: Boolean(path) });
      render(<ChatInput />);
      const saisie = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
      fireEvent.change(saisie, { target: { value: 'Écris le mot test dans le fichier ' + cible + '.' } });
      fireEvent.keyDown(saisie, { key: 'Enter' });
      expect(await screen.findByTestId('chat-cloud-consent')).toHaveTextContent('Anthropic');
      expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    });

    it('rend le réglage du modèle accessible si la cible est intérieure et le modèle absent', async () => {
      apiMocks.getWorkingDirectory.mockResolvedValue({ path: '/tmp', exists: true });
      render(<ChatInput />);
      await screen.findByTestId('chat-model-unavailable');
      const saisie = screen.getByTestId('chat-message-input');
      fireEvent.change(saisie, { target: { value: message } });
      fireEvent.keyDown(saisie, { key: 'Enter' });
      expect(await screen.findByTestId('chat-model-unavailable')).toBeVisible();
      expect(saisie).toHaveValue(message);
      expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    });

    it.each([
      ['/tmp/mon-agent', '/tmp/mon-agent-bis/essai.txt'],
      ['/tmp/mon-agent', '« /tmp/Mes devis/essai.txt »'],
      ['C:/Dossier', 'D:/Dossier/essai.txt'],
    ])('refuse la cible extérieure au dossier %s, chemin %s', async (path, cible) => {
      apiMocks.getLLMConfig.mockResolvedValue(modele);
      apiMocks.getWorkingDirectory.mockResolvedValue({ path, exists: true });
      apiMocks.streamMessage.mockImplementationOnce(async function* () {
        yield { type: 'text', content: 'Aucun fichier créé ni modifié.' };
        yield { type: 'done' };
      });
      render(<ChatInput />);
      const saisie = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
      fireEvent.change(saisie, { target: { value: 'Enregistre dans le fichier ' + cible + '.' } });
      fireEvent.keyDown(saisie, { key: 'Enter' });
      await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledWith(
        expect.objectContaining({ locale_seulement: true }), expect.any(AbortSignal),
      ));
      expect(screen.queryByTestId('chat-cloud-consent')).toBeNull();
    });

    it('ne vide pas une saisie remplacée pendant la vérification du dossier', async () => {
      apiMocks.getLLMConfig.mockResolvedValue(modele);
      let repondre!: () => void;
      apiMocks.getWorkingDirectory.mockReturnValueOnce(new Promise((resolve) => {
        repondre = () => resolve({ path: '/tmp/mon-agent', exists: true });
      }));
      render(<ChatInput />);
      const saisie = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
      fireEvent.change(saisie, { target: { value: message } });
      fireEvent.keyDown(saisie, { key: 'Enter' });
      fireEvent.change(saisie, { target: { value: 'Autre demande' } });
      await act(async () => repondre());
      expect(saisie).toHaveValue('Autre demande');
      expect(apiMocks.streamMessage).not.toHaveBeenCalled();
      expect(screen.queryByTestId('chat-cloud-consent')).toBeNull();
    });
  });

  it('répond localement au briefing récurrent puis demande l’accord pour le premier envoi réel', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'anthropic', model: 'modele-test', available_models: ['modele-test'], available: true,
    });
    apiMocks.streamMessage.mockImplementationOnce(async function* () {
      yield { type: 'text', content: 'Je ne peux pas générer ce briefing automatiquement.' };
      yield { type: 'done' };
    });
    render(<ChatInput />);
    const saisie = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    const message = 'Programme ce briefing tous les matins à 8 heures.';
    fireEvent.change(saisie, { target: { value: message } });
    fireEvent.keyDown(saisie, { key: 'Enter' });
    expect(screen.queryByTestId('chat-cloud-consent')).not.toBeInTheDocument();
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledWith(
      expect.objectContaining({ message, locale_seulement: true }), expect.any(AbortSignal),
    ));
    await waitFor(() => expect(useChatStore.getState().currentConversation()?.messages.at(-1)?.content)
      .toBe('Je ne peux pas générer ce briefing automatiquement.'));
    fireEvent.change(saisie, { target: { value: 'Rédige ce briefing pour demain matin.' } });
    fireEvent.keyDown(saisie, { key: 'Enter' });
    expect(await screen.findByTestId('chat-cloud-consent')).toHaveTextContent('Anthropic');
    expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1);
  });

  it('garde la demande et permet de confirmer à nouveau si l’accord ne peut pas être enregistré', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'gemini', model: 'factice', available_models: ['factice'], available: true,
    });
    apiMocks.streamMessage.mockImplementation(async function* () { yield { type: 'done' }; });
    render(<ChatInput />);
    const saisie = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    fireEvent.change(saisie, { target: { value: 'Test technique : réponds juste OK.' } });
    fireEvent.click(screen.getByTestId('chat-send-btn'));
    const confirmer = await screen.findByRole('button', { name: 'Autoriser et envoyer' });
    vi.mocked(localStorage.setItem).withImplementation(
      () => { throw new DOMException('Stockage plein', 'QuotaExceededError'); },
      () => { fireEvent.click(confirmer); },
    );
    expect(screen.getByRole('alert')).toHaveTextContent('Impossible d’enregistrer ton accord');
    expect(saisie).toHaveValue('Test technique : réponds juste OK.');
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();
    fireEvent.click(confirmer);
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('chat-cloud-consent')).toBeNull();
  });

  it('demande le consentement au premier envoi cloud en nommant le fournisseur et les données', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'openai', model: 'gpt-test', available_models: ['gpt-test'], available: true,
    });
    apiMocks.streamMessage.mockReturnValue((async function* () {
      yield { type: 'done' };
    })());
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    fireEvent.change(input, { target: { value: 'Résume ce dossier' } });

    fireEvent.click(screen.getByTestId('chat-send-btn'));
    expect(screen.getByTestId('chat-cloud-consent')).toHaveTextContent('OpenAI');
    expect(screen.getByTestId('chat-cloud-consent')).toHaveTextContent('message saisi, contexte de conversation, mémoire locale utile');
    // B-1515 : le profil et les consignes partent aussi, dans le prompt système.
    expect(screen.getByTestId('chat-cloud-consent')).toHaveTextContent('ton profil et tes consignes personnelles, s’ils sont renseignés');
    expect(apiMocks.streamMessage).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    expect(screen.queryByTestId('chat-cloud-consent')).not.toBeInTheDocument();
    expect(input).toHaveValue('Résume ce dossier');
    // B-1595 : l'envoi précédent se referme dans une microtâche, comme entre
    // deux gestes réels (le navigateur la vide entre deux clics).
    await act(async () => { await Promise.resolve(); });

    fireEvent.click(screen.getByTestId('chat-send-btn'));
    fireEvent.click(screen.getByRole('button', { name: 'Autoriser et envoyer' }));
    // Consentement v2 (revue 0.40) : finalité llm + ID du fournisseur en clé.
    expect(localStorage.setItem).toHaveBeenCalledWith(
      'therese-cloud-consent', expect.stringContaining('"llm:openai"'),
    );
    await waitFor(() => expect(apiMocks.streamMessage).toHaveBeenCalledTimes(1));
  });

  it('marque une pièce jointe en échec, bloque l’envoi et permet de relancer l’indexation', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'ollama', model: 'gemma4-tia:latest',
      available_models: ['gemma4-tia:latest'], available: true,
    });
    apiMocks.indexFile.mockRejectedValueOnce(new Error('Index corrompu'));
    navigateur.bureau = true;
    ouvrirLeSelecteur.mockResolvedValue('/travail/audit.pdf');
    render(<ChatInput />);
    const messageInput = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    fireEvent.click(screen.getByRole('button', { name: 'Joindre un fichier' }));

    expect(await screen.findByText('Échec')).toBeInTheDocument();
    expect(apiMocks.indexFile).toHaveBeenCalledWith('/travail/audit.pdf', expect.any(AbortSignal), undefined, true);
    expect(screen.getByRole('alert')).toHaveTextContent('Échec');
    fireEvent.change(messageInput, { target: { value: 'Analyse ce document' } });
    expect(screen.getByTestId('chat-send-btn')).toBeDisabled();

    apiMocks.indexFile.mockResolvedValueOnce(undefined);
    fireEvent.click(screen.getByRole('button', { name: 'Réessayer l’indexation de audit.pdf' }));
    expect(await screen.findByText('Prêt')).toBeInTheDocument();
    expect(screen.getByTestId('chat-send-btn')).toBeEnabled();
  });

  it('explique un changement de modèle refusé et permet de le réessayer', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'ollama', model: 'modèle-a', available_models: ['modèle-a', 'modèle-b'], available: true,
    });
    apiMocks.setLLMConfig.mockRejectedValueOnce(new Error('Backend indisponible'));
    render(<ChatInput />);

    const boutonModele = await screen.findByRole('button', { name: 'Modèle de conversation' });
    fireEvent.click(boutonModele);
    const selector = screen.getByRole('listbox', { name: 'Choisir le modèle' });
    fireEvent.change(selector, { target: { value: 'modèle-b' } });
    expect(await screen.findByRole('alert')).toHaveTextContent('Changement de modèle non enregistré');
    expect(boutonModele).toHaveTextContent('modèle-a');

    apiMocks.setLLMConfig.mockResolvedValueOnce({ provider: 'ollama', model: 'modèle-b', available_models: ['modèle-a', 'modèle-b'], available: true });
    apiMocks.getLLMConfig.mockResolvedValueOnce({ provider: 'ollama', model: 'modèle-b', available_models: ['modèle-a', 'modèle-b'], available: true });
    fireEvent.click(screen.getByRole('button', { name: 'Réessayer' }));
    await waitFor(() => expect(apiMocks.setLLMConfig).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(boutonModele).toHaveTextContent('modèle-b'));
    expect(screen.queryByText(/Changement de modèle non enregistré/)).not.toBeInTheDocument();
  });

  it('restaure la saisie et les pièces jointes quand l’envoi échoue', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({
      provider: 'ollama', model: 'gemma4-tia:latest',
      available_models: ['gemma4-tia:latest'], available: true,
    });
    apiMocks.indexFile.mockResolvedValue(undefined);
    apiMocks.streamMessage.mockReturnValue((async function* () {
      yield { type: 'status', content: 'Connexion…' };
      throw new Error('Réseau interrompu');
    })());

    navigateur.bureau = true;
    ouvrirLeSelecteur.mockResolvedValue('/travail/preuve.pdf');
    render(<ChatInput />);
    const input = await screen.findByPlaceholderText(PLACEHOLDER_COMPOSEUR);
    fireEvent.click(screen.getByRole('button', { name: 'Joindre un fichier' }));
    expect(await screen.findByText('Prêt')).toBeInTheDocument();
    fireEvent.change(input, { target: { value: 'Analyse cette preuve' } });

    fireEvent.click(screen.getByTestId('chat-send-btn'));

    await waitFor(() => expect(input).toHaveValue('Analyse cette preuve'));
    expect(screen.getByLabelText('Pièces jointes')).toHaveTextContent('Prêt');
  });
  it('R1-12 : ouvre une liste de modèles défilante et rend le focus à Échap', async () => {
    apiMocks.getLLMConfig.mockResolvedValue({ provider: 'ollama', model: 'local-0', available_models: Array.from({ length: 20 }, (_, i) => `local-${i}`), available: true });
    render(<ChatInput />);
    const bouton = await screen.findByRole('button', { name: 'Modèle de conversation' });
    fireEvent.click(bouton);
    const liste = await screen.findByRole('listbox', { name: 'Choisir le modèle' });
    expect(liste.querySelectorAll('option')).toHaveLength(20);
    expect(liste).toHaveAttribute('size', '8');
    fireEvent.keyDown(liste, { key: 'Escape' });
    await waitFor(() => expect(bouton).toHaveFocus());
    expect(screen.queryByRole('listbox')).toBeNull();
  });

});
