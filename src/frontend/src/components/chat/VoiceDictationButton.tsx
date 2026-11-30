import { useCallback, useEffect, useState } from 'react';
import { Mic, MicOff } from 'lucide-react';
import { useVoiceRecorder } from '../../hooks/useVoiceRecorder';
import { needsVoiceCloudConsent, transcribeLocalAudio, VOICE_CLOUD_PROVIDER } from '../../services/api/voice';
import { grantCloudConsent } from '../../lib/consent';
import { cn } from '../../lib/utils';
import { Button } from '../ui/Button';
import { Spinner } from '../ui/Spinner';

interface VoiceDictationButtonProps {
  onTranscript: (text: string) => void;
  onError: (error: string) => void;
  disabled?: boolean;
  className?: string;
  testId?: string;
  localOnly?: boolean;
  transcribe?: (audio: Blob, filename: string, signal?: AbortSignal) => Promise<string>;
  idleLabel?: string;
  onBusyChange?: (busy: boolean) => void;
}

/**
 * Bouton de dictée partagé par le chat classique et la coque 0.40.
 *
 * Le hook existant reste l'unique point d'entrée pour l'enregistrement, les
 * permissions micro et le routage local/cloud tri-état de la transcription.
 *
 * Revue 0.40 : si la dictée partirait vers le cloud sans consentement Groq,
 * l'accord est demandé AU CLIC micro (au lieu d'un 403 après enregistrement,
 * qui renvoyait vers un réglage inexistant - impasse).
 */
export function VoiceDictationButton({
  onTranscript,
  onError,
  disabled = false,
  className,
  testId = 'chat-voice-btn',
  localOnly = false,
  transcribe,
  idleLabel,
  onBusyChange,
}: VoiceDictationButtonProps) {
  const handleError = useCallback((error: string) => {
    console.error('Voice recording error:', error);
    onError(error);
  }, [onError]);

  const {
    isRecording,
    isProcessing,
    pluginReady,
    toggleRecording,
    cancelProcessing,
    elapsedSeconds,
  } = useVoiceRecorder({
    onTranscript,
    onError: handleError,
    transcribe: localOnly ? transcribeLocalAudio : transcribe,
  });

  useEffect(() => {
    onBusyChange?.(isRecording || isProcessing);
  }, [isRecording, isProcessing, onBusyChange]);

  const [consentAsk, setConsentAsk] = useState(false);

  const handleMicClick = useCallback(async () => {
    // L'arrêt d'un enregistrement en cours ne doit jamais être bloqué.
    if (!localOnly && !transcribe && !isRecording && !isProcessing && (await needsVoiceCloudConsent())) {
      setConsentAsk(true);
      return;
    }
    void toggleRecording();
  }, [isRecording, isProcessing, localOnly, transcribe, toggleRecording]);

  const confirmVoiceConsent = useCallback(() => {
    grantCloudConsent('voice', VOICE_CLOUD_PROVIDER, ['audio de la dictée']);
    setConsentAsk(false);
    void toggleRecording();
  }, [toggleRecording]);

  const label = !pluginReady
    ? 'Chargement du micro...'
    : isProcessing
      ? 'Transcription en cours...'
      : isRecording
        ? "Arrêter l'enregistrement"
        : idleLabel ?? (localOnly ? 'Dicter la consigne' : 'Message vocal');

  const elapsedLabel = `${String(Math.floor(elapsedSeconds / 60)).padStart(2, '0')}:${String(elapsedSeconds % 60).padStart(2, '0')}`;

  return (
    <div className="relative flex shrink-0 items-center">
      {consentAsk && (
        <div
          role="dialog"
          aria-label="Consentement dictée cloud"
          className="absolute bottom-full right-0 z-30 mb-2 w-64 rounded-md border border-border bg-surface px-3 py-2 text-xs text-text shadow-lg"
          data-testid={`${testId}-consent`}
        >
          <p className="font-semibold">Autoriser la dictée cloud ?</p>
          <p className="mt-1 text-text-muted">
            La transcription envoie ton audio à {VOICE_CLOUD_PROVIDER}. Tu peux aussi activer la
            voix 100 % locale dans Paramètres &gt; Confidentialité.
          </p>
          <div className="mt-2 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setConsentAsk(false)}
              className="rounded-sm border border-border px-2 py-1 font-semibold text-text-muted"
            >
              Pas maintenant
            </button>
            <button
              type="button"
              onClick={confirmVoiceConsent}
              className="rounded-sm bg-accent-fill px-2 py-1 font-semibold text-accent-ink"
            >
              Autoriser et dicter
            </button>
          </div>
        </div>
      )}
      {(isRecording || isProcessing) && (
        <div
          role="status"
          aria-live="polite"
          className="absolute bottom-full right-0 z-30 mb-2 min-w-52 rounded-md border border-border bg-surface px-3 py-2 text-xs text-text shadow-lg"
          data-testid={`${testId}-status`}
        >
          {isRecording ? (
            <div>
              <div className="flex items-center gap-2 font-semibold text-error">
                <span className="h-2 w-2 animate-pulse rounded-full bg-error" />
                Écoute {elapsedLabel}
              </div>
              {/* D67 : les barres sont une décoration, pas une mesure du micro ;
                  l'écran ne promet plus un « aperçu en direct ». */}
              <div className="mt-1 flex items-end gap-0.5">
                <span aria-hidden="true" data-decoratif className="flex items-end gap-0.5">
                  {[2, 4, 3, 5, 2].map((height, index) => (
                    <span key={`${height}-${index}`} className="w-1 animate-pulse rounded-full bg-accent-cyan" style={{ height: `${height * 2}px` }} />
                  ))}
                </span>
                <span className="ml-1 text-xs text-text-muted">Enregistrement en cours</span>
              </div>
            </div>
          ) : (
            <div className="flex items-center justify-between gap-3">
              <span className="inline-flex items-center gap-2 font-semibold"><Spinner taille="ligne" />Transcription en cours</span>
              <button type="button" onClick={cancelProcessing} className="rounded-sm border border-error px-2 py-1 font-semibold text-error">Annuler</button>
            </div>
          )}
        </div>
      )}
      <Button
      type="button"
      variant={isRecording ? 'primary' : 'ghost'}
      size="icon"
      data-testid={testId}
      className={cn(
        'h-11 w-11 flex-shrink-0 transition-all',
        isRecording && 'bg-error-fill text-error-ink hover:bg-error-fill/90 animate-pulse',
        className,
      )}
      disabled={disabled || isProcessing || !pluginReady}
      onClick={() => void handleMicClick()}
      title={label}
      aria-label={label}
      >
        {isProcessing ? (
          <Spinner taille="zone" />
        ) : isRecording ? (
          <MicOff className="h-5 w-5" />
        ) : (
          <Mic className="h-5 w-5" />
        )}
      </Button>
    </div>
  );
}
