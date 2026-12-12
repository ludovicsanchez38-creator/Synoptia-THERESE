import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { create } from 'zustand';
import { createPortal } from 'react-dom';
import { Mic, MicOff } from '../../lib/icones';
import { useVoiceRecorder } from '../../hooks/useVoiceRecorder';
import {
  getVoiceLocalStatus, needsVoiceCloudConsent, transcribeAudio, transcribeLocalAudio, VOICE_CLOUD_PROVIDER,
} from '../../services/api/voice';
import { grantCloudConsent } from '../../lib/consent';
import { TOUCHES_DICTEE_CHAT, TOUCHES_DICTEE_CHAT_ARIA } from '../../lib/raccourcisAnnonces';
import { cn } from '../../lib/utils';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';
import { Spinner } from '../ui/Spinner';

// Les boutons d’une même fenêtre partagent le micro, y compris au clavier.
// Seule la prise le réserve. Les transcriptions peuvent se chevaucher.
const useMicro = create<{ titulaire: symbol | null }>(() => ({ titulaire: null }));

interface VoiceDictationButtonProps {
  onTranscript: (text: string) => void;
  onError: (error: string) => void;
  disabled?: boolean;
  className?: string;
  testId?: string;
  localOnly?: boolean;
  raccourciLocal?: boolean;
  transcribe?: (audio: Blob, filename: string, signal?: AbortSignal) => Promise<string>;
  idleLabel?: string;
  onBusyChange?: (busy: boolean) => void;
  /** De la demande d’ouverture du micro à l’arrêt de la prise, hors transcription. */
  onCaptureChange?: (active: boolean) => void;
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
  disabled: indisponible = false,
  className,
  testId = 'chat-voice-btn',
  localOnly = false,
  raccourciLocal = false,
  transcribe,
  idleLabel,
  onBusyChange,
  onCaptureChange,
}: VoiceDictationButtonProps) {
  const transcriptionLocaleAuClavier = useRef(false);
  const commandeEnCours = useRef<AbortController | null>(null);
  const handleError = useCallback((error: string) => {
    console.error('Voice recording error:', error);
    onError(error);
  }, [onError]);

  const transcrireDansLeChat = useCallback((audio: Blob, nom: string, signal: AbortSignal) => {
    const moteur = transcriptionLocaleAuClavier.current ? transcribeLocalAudio : transcribe ?? transcribeAudio;
    return moteur(audio, nom, signal);
  }, [transcribe]);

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
    transcribe: localOnly ? transcribeLocalAudio : raccourciLocal ? transcrireDansLeChat : transcribe,
  });

  useEffect(() => {
    onBusyChange?.(isRecording || isProcessing);
  }, [isRecording, isProcessing, onBusyChange]);

  const [identifiant] = useState(() => Symbol());
  const titulaire = useMicro((etat) => etat.titulaire);
  const disabled = indisponible || (titulaire !== null && titulaire !== identifiant);
  const [ouverture, setOuverture] = useState(false);
  const enPrise = ouverture || isRecording;
  useLayoutEffect(() => {
    if (!enPrise) return;
    useMicro.setState({ titulaire: identifiant });
    return () => {
      if (useMicro.getState().titulaire === identifiant) useMicro.setState({ titulaire: null });
    };
  }, [enPrise, identifiant]);
  useEffect(() => {
    onCaptureChange?.(enPrise);
  }, [enPrise, onCaptureChange]);

  const [consentAsk, setConsentAsk] = useState(false);

  useEffect(() => () => commandeEnCours.current?.abort(), []);

  const basculerLaDictee = useCallback(async (commandePar: 'bouton' | 'clavier' | 'accord' = 'bouton') => {
    if (commandeEnCours.current || isProcessing || !pluginReady || (disabled && !isRecording)) return;
    const commande = new AbortController();
    commandeEnCours.current = commande;
    try {
      if (!isRecording) {
        setOuverture(true);
        if (commandePar === 'clavier') {
          setConsentAsk(false);
          const statut = await getVoiceLocalStatus(commande.signal);
          if (commande.signal.aborted) return;
          if (statut.setup?.state === 'running') {
            onError('Installation de la voix locale en cours. Réessaie quand elle sera prête.');
            return;
          }
          if (!statut.ready) {
            onError('Pour dicter, active la Voix locale dans Paramètres > Confidentialité.');
            return;
          }
        } else if (commandePar === 'bouton' && !localOnly && !transcribe && await needsVoiceCloudConsent()) {
          if (!commande.signal.aborted) setConsentAsk(true);
          return;
        }
        transcriptionLocaleAuClavier.current = commandePar === 'clavier';
      } else if (commandePar === 'clavier') {
        // Même si la prise a commencé au bouton, le raccourci indique
        // explicitement une transcription locale.
        transcriptionLocaleAuClavier.current = true;
      }
      if (!commande.signal.aborted) await toggleRecording();
    } catch {
      if (!commande.signal.aborted) onError('La dictée est indisponible. Réessaie dans un instant.');
    } finally {
      if (!isRecording) setOuverture(false);
      if (commandeEnCours.current === commande) commandeEnCours.current = null;
    }
  }, [disabled, isRecording, isProcessing, localOnly, onError, pluginReady, transcribe, toggleRecording]);

  useEffect(() => {
    if (!raccourciLocal) return;
    function auClavier(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || event.key !== 'F8'
        || !event.ctrlKey || !event.shiftKey || event.altKey || event.metaKey
        || document.querySelector('[role="dialog"][aria-modal="true"]')) return;
      event.preventDefault();
      if (!event.repeat) void basculerLaDictee('clavier');
    }
    window.addEventListener('keydown', auClavier);
    return () => window.removeEventListener('keydown', auClavier);
  }, [basculerLaDictee, raccourciLocal]);

  const confirmVoiceConsent = useCallback(() => {
    grantCloudConsent('voice', VOICE_CLOUD_PROVIDER, ['audio de la dictée']);
    setConsentAsk(false);
    void basculerLaDictee('accord');
  }, [basculerLaDictee]);
  const closeVoiceConsent = useCallback(() => setConsentAsk(false), []);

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
      {consentAsk && createPortal(
        <DialogShell
          open={consentAsk}
          onClose={closeVoiceConsent}
          ariaLabel="Consentement dictée cloud"
          className="mx-4 w-full max-w-sm rounded-md border border-border bg-surface p-4 text-sm text-text shadow-lg"
        >
          <div data-testid={`${testId}-consent`}>
            <p className="font-semibold">Autoriser la dictée cloud ?</p>
            <p className="mt-1 text-text-muted">
              La transcription envoie ton audio à {VOICE_CLOUD_PROVIDER}. Tu peux aussi activer la
              voix 100 % locale dans Paramètres &gt; Confidentialité.
            </p>
            <div className="mt-3 flex flex-wrap justify-end gap-2">
              <Button type="button" variant="secondary" onClick={closeVoiceConsent}>Pas maintenant</Button>
              <Button type="button" variant="primary" onClick={confirmVoiceConsent}>Autoriser et dicter</Button>
            </div>
          </div>
        </DialogShell>,
        document.body,
      )}
      <div
        role="status"
        aria-live="polite"
        aria-atomic="true"
        data-testid={`${testId}-status`}
        className={isRecording || isProcessing
          ? 'absolute bottom-full right-0 z-30 mb-2 min-w-52 rounded-md border border-border bg-surface px-3 py-2 text-xs text-text shadow-lg'
          : 'sr-only'}
      >
        {isRecording && (
          <div>
            <div aria-hidden="true" className="flex items-center gap-2 font-semibold text-error">
              <span className="h-2 w-2 animate-pulse rounded-full bg-error" />
              Écoute {elapsedLabel}
            </div>
            {/* D67 : les barres sont une décoration, pas une mesure du micro. */}
            <div className="mt-1 flex items-end gap-0.5">
              <span aria-hidden="true" data-decoratif className="flex items-end gap-0.5">
                {[2, 4, 3, 5, 2].map((height, index) => (
                  <span key={`${height}-${index}`} className="w-1 animate-pulse rounded-full bg-accent-cyan" style={{ height: `${height * 2}px` }} />
                ))}
              </span>
              <span className="ml-1 text-xs text-text-muted">Enregistrement en cours</span>
            </div>
          </div>
        )}
        {isProcessing && (
          <div className="flex items-center justify-between gap-3">
            <span className="inline-flex items-center gap-2 font-semibold"><Spinner taille="ligne" />Transcription en cours</span>
            <button type="button" onClick={cancelProcessing} className="rounded-sm border border-error px-2 py-1 font-semibold text-error">Annuler</button>
          </div>
        )}
      </div>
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
        disabled={(disabled && !isRecording) || isProcessing || !pluginReady}
        onClick={() => void basculerLaDictee()}
        title={raccourciLocal ? `${label} · Dictée locale au clavier (${TOUCHES_DICTEE_CHAT})` : label}
        aria-label={label}
        aria-keyshortcuts={raccourciLocal ? TOUCHES_DICTEE_CHAT_ARIA : undefined}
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
