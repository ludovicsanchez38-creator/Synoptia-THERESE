import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useVoiceRecorder } from '../../hooks/useVoiceRecorder';
import type { QuestionTherese } from '../../lib/questionsTherese';
import { CarteQuestions } from './CarteQuestions';

vi.mock('../../hooks/useVoiceRecorder', () => ({ useVoiceRecorder: vi.fn() }));

vi.mock('../../services/api/voice', () => ({
  needsVoiceCloudConsent: vi.fn().mockResolvedValue(false),
  VOICE_CLOUD_PROVIDER: 'Groq',
}));

const format: QuestionTherese = { intitule: 'Quel format ?', choix: ['Word', 'Excel'], multiple: false, libre: true };
const titre: QuestionTherese = { intitule: 'Quel titre ?', choix: [], multiple: false, libre: true };

function etatMicro(etat: 'idle' | 'recording' | 'processing'): ReturnType<typeof useVoiceRecorder> {
  return {
    state: etat,
    isRecording: etat === 'recording',
    isProcessing: etat === 'processing',
    pluginReady: true,
    startRecording: vi.fn(),
    stopRecording: vi.fn(),
    toggleRecording: vi.fn(),
    cancelProcessing: vi.fn(),
    elapsedSeconds: 0,
    error: null,
  };
}

function micro(etat: 'idle' | 'recording' | 'processing') {
  vi.mocked(useVoiceRecorder).mockReturnValue(etatMicro(etat));
}

describe('Dictée dans les questions de THÉRÈSE', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    micro('idle');
  });

  it('respecte le choix fait pendant la transcription et accepte la dictée suivante', () => {
    const repondre = vi.fn();
    const carte = () => <CarteQuestions questions={[format, { ...titre, libre: false, choix: ['Bilan'] }]} onRepondre={repondre} />;
    micro('processing');
    const { rerender } = render(carte());
    const premiere = vi.mocked(useVoiceRecorder).mock.calls.at(-1)?.[0];
    const excel = screen.getByRole('button', { name: 'Excel' });
    fireEvent.click(excel);
    expect(excel).toHaveAttribute('aria-pressed', 'true');
    act(() => premiere?.onTranscript?.('Word'));
    micro('idle');
    rerender(carte());
    expect(excel).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Bilan' }));
    micro('recording');
    rerender(carte());
    const suivante = vi.mocked(useVoiceRecorder).mock.calls.at(-1)?.[0];
    act(() => suivante?.onTranscript?.('PDF'));
    micro('idle');
    rerender(carte());
    expect(excel).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer les réponses' }));
    expect(repondre).toHaveBeenCalledExactlyOnceWith('Quel format ? PDF\nQuel titre ? Bilan');
  });

  it('attend la fin de la dictée du titre avant de laisser partir le format et le titre', () => {
    const repondre = vi.fn();
    const carte = () => <CarteQuestions questions={[{ ...format, libre: false }, titre]} onRepondre={repondre} />;
    const { rerender } = render(carte());
    fireEvent.click(screen.getByRole('button', { name: 'Word' }));
    const envoyer = screen.getByRole('button', { name: 'Envoyer les réponses' });
    const champ = screen.getByRole('textbox', { name: 'Quel titre ?' });
    expect(envoyer).toBeEnabled();

    micro('recording');
    rerender(carte());
    expect(screen.getByRole('button', { name: "Arrêter l'enregistrement" })).toBeEnabled();
    expect(envoyer).toBeDisabled();
    micro('processing');
    rerender(carte());
    expect(screen.getByRole('button', { name: 'Annuler' })).toBeEnabled();
    expect(envoyer).toBeDisabled();
    fireEvent.keyDown(champ, { key: 'Enter' });
    fireEvent.click(envoyer);
    expect(repondre).not.toHaveBeenCalled();

    const dictee = vi.mocked(useVoiceRecorder).mock.calls.at(-1)?.[0];
    act(() => dictee?.onTranscript?.('Budget de fin d’année'));
    micro('idle');
    rerender(carte());
    expect(champ).toHaveValue('Budget de fin d’année');
    expect(repondre).not.toHaveBeenCalled();
    fireEvent.click(envoyer);
    expect(repondre).toHaveBeenCalledExactlyOnceWith('Quel format ? Word\nQuel titre ? Budget de fin d’année');
  });

  it('bloque aussi le choix qui enverrait immédiatement et le rétablit après annulation', () => {
    const repondre = vi.fn();
    const carte = () => <CarteQuestions questions={[format]} onRepondre={repondre} />;
    micro('processing');
    const { rerender } = render(carte());
    const excel = screen.getByRole('button', { name: 'Excel' });
    expect(excel).toBeDisabled();
    fireEvent.click(excel);
    expect(repondre).not.toHaveBeenCalled();
    micro('idle');
    rerender(carte());
    fireEvent.click(excel);
    expect(repondre).toHaveBeenCalledExactlyOnceWith('Excel');
  });

  it('identifie le champ correspondant à chaque micro dans la liste des boutons', () => {
    render(<CarteQuestions questions={[format, titre]} onRepondre={vi.fn()} />);
    const nomFormat = 'Dicter la réponse à « Quel format ? »';
    const nomTitre = 'Dicter la réponse à « Quel titre ? »';
    expect(screen.getByTestId('question-0-dictee')).toHaveAccessibleName(nomFormat);
    expect(screen.getByTestId('question-1-dictee')).toHaveAccessibleName(nomTitre);
    expect(screen.getByRole('button', { name: nomTitre })).toHaveAttribute('title', nomTitre);
  });

  it('réserve le micro au titre dès la demande et le libère pendant la transcription', async () => {
    let ouvrir!: () => void;
    const ouverture = new Promise<void>((resolve) => { ouvrir = resolve; });
    const demarrer = vi.fn(() => ouverture);
    vi.mocked(useVoiceRecorder).mockImplementation(function useMicroSimule() {
      const [etat, changer] = useState<'idle' | 'recording' | 'processing'>('idle');
      return {
        ...etatMicro(etat),
        toggleRecording: async () => {
          if (etat === 'recording') changer('processing');
          else {
            await demarrer();
            changer('recording');
          }
        },
        cancelProcessing: () => changer('idle'),
      };
    });
    const repondre = vi.fn();
    render(<CarteQuestions questions={[format, titre]} onRepondre={repondre} />);
    const premier = screen.getByTestId('question-1-dictee');
    const suivant = screen.getByTestId('question-0-dictee');
    const envoyer = screen.getByRole('button', { name: 'Envoyer les réponses' });
    fireEvent.click(screen.getByRole('button', { name: 'Word' }));
    fireEvent.click(premier);
    await waitFor(() => expect(demarrer).toHaveBeenCalledTimes(1));
    expect(suivant).toBeDisabled();
    expect(envoyer).toBeDisabled();
    fireEvent.click(suivant);
    await act(async () => ouvrir());
    expect(demarrer).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: "Arrêter l'enregistrement" })).toBe(premier);
    expect(premier).toBeEnabled();
    expect(suivant).toBeDisabled();
    fireEvent.click(premier);
    expect(suivant).toBeEnabled();
    expect(envoyer).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    expect(envoyer).toBeEnabled();
    expect(repondre).not.toHaveBeenCalled();
  });
});
