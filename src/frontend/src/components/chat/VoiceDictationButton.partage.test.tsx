import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { VoiceDictationButton } from './VoiceDictationButton';

vi.mock('../../services/api/voice', () => ({
  needsVoiceCloudConsent: vi.fn().mockResolvedValue(false),
  getVoiceLocalStatus: vi.fn().mockResolvedValue({ ready: true }),
  transcribeLocalAudio: vi.fn(),
  VOICE_CLOUD_PROVIDER: 'Groq',
}));

class Enregistreur {
  static isTypeSupported() { return true; }
  ondataavailable?: (event: { data: Blob }) => void;
  onstop?: () => void;
  start() {}
  stop() {
    this.ondataavailable?.({ data: new Blob(['dictée simulée']) });
    this.onstop?.();
  }
}

const ouvrir = vi.fn();
const prise = () => ({ getTracks: () => [{ stop: vi.fn() }] });
const raccourci = () => fireEvent.keyDown(window, { key: 'F8', ctrlKey: true, shiftKey: true });

describe('Micro de la carte et du message', () => {
  beforeEach(() => {
    ouvrir.mockReset().mockResolvedValue(prise());
    vi.stubGlobal('MediaRecorder', Enregistreur);
    vi.stubGlobal('navigator', Object.create(navigator, {
      mediaDevices: { value: { getUserMedia: ouvrir } },
    }));
  });
  afterEach(() => vi.unstubAllGlobals());

  it('réserve la prise au titre, y compris face au raccourci, et libère le micro pendant la transcription', async () => {
    let autoriser!: () => void;
    ouvrir.mockImplementationOnce(() => new Promise((resolve) => { autoriser = () => resolve(prise()); }));
    let terminer!: () => void;
    const transcrire = vi.fn(() => new Promise<string>((resolve) => { terminer = () => resolve('Budget'); }));
    const titre = vi.fn();
    const message = vi.fn();
    render(<>
      <VoiceDictationButton testId="titre" onTranscript={titre} onError={vi.fn()} transcribe={transcrire} />
      <VoiceDictationButton raccourciLocal onTranscript={message} onError={vi.fn()} />
    </>);
    const carte = screen.getByTestId('titre');
    const saisie = screen.getByTestId('chat-voice-btn');
    fireEvent.click(carte);
    await waitFor(() => expect(ouvrir).toHaveBeenCalledTimes(1));
    expect(saisie).toBeDisabled();
    await act(async () => { raccourci(); autoriser(); });
    expect(carte).toHaveAccessibleName("Arrêter l'enregistrement");
    expect(carte).toBeEnabled();
    expect(saisie).toBeDisabled();
    await act(async () => { raccourci(); });
    expect(ouvrir).toHaveBeenCalledTimes(1);
    fireEvent.click(carte);
    await waitFor(() => expect(transcrire).toHaveBeenCalledTimes(1));
    expect(saisie).toBeEnabled();
    await act(async () => { raccourci(); });
    expect(saisie).toHaveAccessibleName("Arrêter l'enregistrement");
    await act(async () => terminer());
    expect(titre).toHaveBeenCalledExactlyOnceWith('Budget');
    expect(message).not.toHaveBeenCalled();
    expect(carte).toBeDisabled();
  });

  it('libère la prise après un refus du système et à la fermeture de la carte', async () => {
    ouvrir.mockRejectedValueOnce(new DOMException('Refus', 'NotAllowedError'));
    const erreur = vi.fn();
    const carte = <VoiceDictationButton testId="titre" onTranscript={vi.fn()} onError={erreur} localOnly />;
    const saisie = <VoiceDictationButton onTranscript={vi.fn()} onError={vi.fn()} raccourciLocal />;
    const { rerender } = render(<>{carte}{saisie}</>);
    fireEvent.click(screen.getByTestId('titre'));
    await waitFor(() => expect(erreur).toHaveBeenCalledTimes(1));
    expect(screen.getByTestId('chat-voice-btn')).toBeEnabled();
    fireEvent.click(screen.getByTestId('titre'));
    await screen.findByRole('button', { name: "Arrêter l'enregistrement" });
    expect(screen.getByTestId('chat-voice-btn')).toBeDisabled();
    rerender(<>{null}{saisie}</>);
    expect(screen.getByTestId('chat-voice-btn')).toBeEnabled();
  });
});
