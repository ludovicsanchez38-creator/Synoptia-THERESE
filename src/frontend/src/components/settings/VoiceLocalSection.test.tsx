/**
 * BUG-129 (revue Codex 10/07) - l'INTENTION d'activation doit être mémorisée.
 *
 * Trou de séquence relevé en revue : première dictée sans voix locale ->
 * préférence auto-persistée à 'false' ; l'utilisateur clique ensuite
 * « Activer la voix locale » ; la réconciliation ne rebasculait que si la
 * préférence était null -> le micro restait routé vers Groq après le
 * téléchargement. Le clic « Activer » est un choix EXPLICITE : il doit poser
 * la préférence à true immédiatement.
 */

import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { VoiceLocalSection } from './VoiceLocalSection';
import {
  getVoiceLocalPreference,
  getVoiceLocalStatus,
  setVoiceLocalPreferred,
  setupVoiceLocal,
  type VoiceLocalStatus,
} from '../../services/api/voice';
import { installLocalStorageStub } from '../../test/localStorage-stub';

vi.mock('../../services/api/voice', async () => {
  const actual = await vi.importActual<typeof import('../../services/api/voice')>(
    '../../services/api/voice'
  );
  return { ...actual, getVoiceLocalStatus: vi.fn(), setupVoiceLocal: vi.fn() };
});

const mockedStatus = vi.mocked(getVoiceLocalStatus);
const mockedSetup = vi.mocked(setupVoiceLocal);

function notReadyStatus(): VoiceLocalStatus {
  return {
    stt_available: true,
    tts_available: true,
    ready: false,
    whisper_models: { base: { size_mb: 145, ram_mb: 500, label: 'Base' } },
    default_whisper_model: 'base',
    active_whisper_model: null,
    models_downloaded: {},
    tts_voice: 'fr',
    tts_voice_downloaded: false,
    setup: { state: 'idle', step: '', error: '' },
  };
}

describe('BUG-129 - activation = intention explicite', () => {
  beforeEach(() => {
    installLocalStorageStub();
    mockedStatus.mockReset();
    mockedSetup.mockReset();
  });

  it("cliquer « Activer » pose la préférence locale à true, même si une dictée cloud l'avait posée à false", async () => {
    // Séquence du testeur : une dictée sans voix locale a persisté 'false'.
    setVoiceLocalPreferred(false);
    mockedStatus.mockResolvedValue(notReadyStatus());
    mockedSetup.mockResolvedValue(undefined);

    render(<VoiceLocalSection />);
    const button = await screen.findByRole('button', { name: /activer la voix locale/i });
    fireEvent.click(button);

    await waitFor(() => expect(mockedSetup).toHaveBeenCalled());
    expect(getVoiceLocalPreference()).toBe(true);
  });

  it("si l'activation échoue, la préférence n'est pas posée", async () => {
    mockedStatus.mockResolvedValue(notReadyStatus());
    mockedSetup.mockRejectedValue(new Error('réseau'));

    render(<VoiceLocalSection />);
    const button = await screen.findByRole('button', { name: /activer la voix locale/i });
    fireEvent.click(button);

    await waitFor(() => expect(mockedSetup).toHaveBeenCalled());
    expect(getVoiceLocalPreference()).toBeNull();
  });

  it('propose Turbo à la première activation, selon le choix du moteur', async () => {
    mockedStatus.mockResolvedValue({
      ...notReadyStatus(), default_whisper_model: 'turbo',
      whisper_models: { turbo: { size_mb: 1600, ram_mb: 1700, label: 'Turbo', seconds: '6' } },
    });
    mockedSetup.mockResolvedValue(undefined);

    render(<VoiceLocalSection />);

    expect(await screen.findByRole('radio', { name: 'Turbo' })).toBeChecked();
    expect(screen.getByText(/1700 Mo de mémoire/)).toBeInTheDocument();
    expect(screen.getByText('6 s pour 10 s · 1600 Mo')).toBeVisible();
    expect(screen.getByText(/modèle déjà chargé/)).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Activer la voix locale' }));
    await waitFor(() => expect(mockedSetup).toHaveBeenCalledWith('turbo'));
  });

  it('montre ensemble Turbo, Parakeet et Whisper avec leurs repères mesurés', async () => {
    mockedStatus.mockResolvedValue({
      ...notReadyStatus(), default_whisper_model: 'turbo',
      whisper_models: {
        turbo: { size_mb: 1600, label: 'Turbo', seconds: '6', wer_pct: '6,5' },
        parakeet: { size_mb: 642, label: 'Parakeet', seconds: '0,4', wer_pct: '8,0' },
        base: { size_mb: 142, label: 'Whisper Base', seconds: '0,7', wer_pct: '27,8' },
        tiny: { size_mb: 75, label: 'Whisper Tiny' },
        small: { size_mb: 464, label: 'Whisper Small' },
      },
    });

    render(<VoiceLocalSection />);

    expect(await screen.findByRole('radio', { name: 'Turbo' })).toBeChecked();
    expect(screen.getByRole('radio', { name: 'Parakeet' })).toBeVisible();
    expect(screen.getByRole('radio', { name: 'Whisper Base' })).toBeVisible();
    expect(screen.getByText('6,5 % d’erreurs · 6 s pour 10 s · 1600 Mo')).toBeVisible();
    expect(screen.getByText('8,0 % d’erreurs · 0,4 s pour 10 s · 642 Mo')).toBeVisible();
    expect(screen.getByText('27,8 % d’erreurs · 0,7 s pour 10 s · 142 Mo')).toBeVisible();

    const autres = screen.getByText('Autres modèles Whisper');
    autres.closest('details')!.open = true;
    expect(screen.getByRole('radio', { name: 'Whisper Tiny' })).toBeVisible();
    expect(screen.getByRole('radio', { name: 'Whisper Small' })).toBeVisible();
  });

  it('laisse choisir Parakeet après installation, en gardant la préférence micro', async () => {
    setVoiceLocalPreferred(false);
    mockedStatus.mockResolvedValue({
      ...notReadyStatus(), ready: true, active_whisper_model: 'base',
      whisper_models: { ...notReadyStatus().whisper_models, parakeet: { size_mb: 642, label: 'Parakeet' } },
      models_downloaded: { base: true, parakeet: true },
      tts_voice_downloaded: true,
    });
    mockedSetup.mockResolvedValue(undefined);

    render(<VoiceLocalSection />);

    expect(await screen.findByRole('radio', { name: 'Base' })).toBeChecked();
    fireEvent.click(screen.getByRole('radio', { name: 'Parakeet' }));
    fireEvent.click(screen.getByRole('button', { name: 'Utiliser ce modèle' }));
    await waitFor(() => expect(mockedSetup).toHaveBeenCalledWith('parakeet'));
    expect(getVoiceLocalPreference()).toBe(false);
  });

  it.each([
    'Voix locale non installée. Application installée : vérifie la version de THÉRÈSE.',
    "Voix locale non installée. Depuis les sources : pip install 'therese-backend[voice-local]'.",
  ])('affiche le conseil du moteur quand la voix manque : %s', async (message) => {
    mockedStatus.mockResolvedValue({ ...notReadyStatus(), stt_available: false, install_hint: message });

    render(<VoiceLocalSection />);

    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(mockedSetup).not.toHaveBeenCalled();
  });
});

it('garde le micro prêt si une ancienne lecture du téléchargement arrive après la fin', async () => {
  installLocalStorageStub();
  vi.useFakeTimers();
  try {
    const enCours: VoiceLocalStatus = {
      ...notReadyStatus(), setup: { state: 'running', step: 'Installation en cours', error: '' },
    };
    let terminer!: (valeur: VoiceLocalStatus) => void;
    const lente = new Promise<VoiceLocalStatus>((resolve) => { terminer = resolve; });
    mockedStatus.mockReset().mockResolvedValueOnce(enCours).mockReturnValueOnce(lente).mockResolvedValue({
      ...notReadyStatus(), ready: true, active_whisper_model: 'base',
      setup: { state: 'done', step: '', error: '' },
    });
    await act(async () => { render(<VoiceLocalSection />); });
    expect(screen.getByText('Installation en cours')).toBeVisible();
    await act(async () => { await vi.advanceTimersByTimeAsync(4000); });
    expect(screen.getByRole('switch')).toBeVisible();
    await act(async () => terminer(enCours));
    await act(async () => { await vi.advanceTimersByTimeAsync(10000); });
    expect(screen.getByRole('switch')).toBeVisible();
    expect(mockedStatus).toHaveBeenCalledTimes(3);
  } finally {
    vi.useRealTimers();
  }
});

it('permet de relire le statut sans réactiver la voix si la première relecture échoue', async () => {
  installLocalStorageStub();
  const journal = vi.spyOn(console, 'error').mockImplementation(() => {});
  try {
    mockedSetup.mockReset().mockResolvedValue(undefined);
    mockedStatus.mockReset().mockResolvedValueOnce(notReadyStatus())
      .mockRejectedValueOnce(new Error('Lecture indisponible'))
      .mockResolvedValue({
        ...notReadyStatus(), ready: true, active_whisper_model: 'base',
        setup: { state: 'done', step: '', error: '' },
      });
    render(<VoiceLocalSection />);
    fireEvent.click(await screen.findByRole('button', { name: 'Activer la voix locale' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/Statut de la voix locale/);
    expect(screen.queryByRole('button', { name: 'Activer la voix locale' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Réessayer' }));
    expect(await screen.findByRole('switch')).toBeVisible();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(mockedSetup).toHaveBeenCalledTimes(1);
    expect(mockedStatus).toHaveBeenCalledTimes(3);
  } finally {
    journal.mockRestore();
  }
});
