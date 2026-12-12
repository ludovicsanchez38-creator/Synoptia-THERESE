/**
 * THÉRÈSE v2 - Section « Voix locale » (onglet Confidentialité)
 *
 * Activation en un clic de la reconnaissance vocale 100 % locale
 * (faster-whisper + Piper) : les modèles se téléchargent au premier usage,
 * puis plus aucun audio ne quitte la machine.
 */

import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { Mic } from '../../lib/icones';
import { Button } from '../ui/Button';
import {
  getVoiceLocalPreference,
  getVoiceLocalStatus,
  isVoiceLocalPreferred,
  setupVoiceLocal,
  setVoiceLocalPreferred,
  type VoiceLocalStatus,
} from '../../services/api/voice';
import { Spinner } from '../ui/Spinner';
import { VoiceContactNames } from './VoiceContactNames';

const AUTRES_MODELES_WHISPER = new Set(['tiny', 'small']);

export function VoiceLocalSection() {
  const groupeModeles = useId();
  const [status, setStatus] = useState<VoiceLocalStatus | null>(null);
  // B-518 : un statut illisible se dit, au lieu d'un rendu null muet.
  const [loadError, setLoadError] = useState<string | null>(null);
  const [model, setModel] = useState<string | null>(null);
  const [useLocal, setUseLocal] = useState<boolean>(isVoiceLocalPreferred());
  const [error, setError] = useState<string | null>(null);
  const lecture = useRef(0);
  const derniereReponse = useRef(0);

  // BUG-129 : préférence tri-état. Si elle n'a jamais été posée alors que la
  // voix locale est PRÊTE (modèles installés avant l'existence de la
  // préférence, réinstallation, localStorage vidé), on la matérialise à true
  // dès que le statut le montre - même règle que le routage de la dictée.
  const reconcilePreference = useCallback((s: VoiceLocalStatus) => {
    if (s.ready && getVoiceLocalPreference() === null) {
      setVoiceLocalPreferred(true);
      setUseLocal(true);
    }
  }, []);

  const refresh = useCallback(async () => {
    // Une lecture peut durer plus qu’un intervalle. Seule une réponse
    // déjà reçue rend la précédente caduque, pas le départ du sondage.
    const numero = ++lecture.current;
    try {
      const s = await getVoiceLocalStatus();
      if (numero < derniereReponse.current) return;
      derniereReponse.current = numero;
      setStatus(s);
      setLoadError(null);
      reconcilePreference(s);
    } catch (err) {
      if (numero < derniereReponse.current) return;
      derniereReponse.current = numero;
      console.error('Statut voix locale indisponible:', err);
      setLoadError('Statut de la voix locale illisible : le serveur n’a pas répondu.');
    }
  }, [reconcilePreference]);

  useEffect(() => {
    void refresh();
    return () => { derniereReponse.current = ++lecture.current; };
  }, [refresh]);

  useEffect(() => {
    if (status?.setup.state !== 'running') return;
    const suivi = window.setInterval(() => void refresh(), 2000);
    return () => window.clearInterval(suivi);
  }, [status?.setup.state, refresh]);

  async function handleActivate() {
    if (!status) return;
    setError(null);
    try {
      await setupVoiceLocal(model ?? status.default_whisper_model);
      // BUG-129 (revue 10/07) : cliquer « Activer » est un choix EXPLICITE -
      // la préférence passe à true tout de suite, même si une dictée cloud
      // antérieure l'avait auto-persistée à false (sinon le micro restait sur
      // Groq après le téléchargement). Une dictée pendant le téléchargement
      // reçoit un 503 « installation en cours » clair côté backend.
      if (!status.ready) {
        setUseLocal(true);
        setVoiceLocalPreferred(true);
      }
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Activation impossible');
    }
  }

  function handleToggleUseLocal() {
    const next = !useLocal;
    setUseLocal(next);
    setVoiceLocalPreferred(next);
  }

  if (!status || loadError) {
    if (!loadError) return null;
    return (
      <section className="rounded-md border border-border/50 p-4">
        <p role="alert" className="text-sm text-error">{loadError}</p>
        <button type="button" onClick={() => void refresh()} className="mt-2 rounded-md border border-border px-3 py-1.5 text-sm font-semibold text-text">
          Réessayer
        </button>
      </section>
    );
  }

  const selectedModel = model ?? status.default_whisper_model;
  const modelInfo = status.whisper_models[selectedModel];
  const modelDownloaded = status.models_downloaded[selectedModel];
  const noDownload = modelDownloaded && (!status.tts_available || status.tts_voice_downloaded);
  const downloadMb = (modelDownloaded ? 0 : (modelInfo?.size_mb ?? 0))
    + (status.tts_available && !status.tts_voice_downloaded ? 65 : 0);
  const modeles = Object.entries(status.whisper_models);
  const principaux = modeles.filter(([nom]) => !AUTRES_MODELES_WHISPER.has(nom));
  const autres = modeles.filter(([nom]) => AUTRES_MODELES_WHISPER.has(nom));
  const disponibilite = status.models_available;

  function choixModele([nom, info]: (typeof modeles)[number]) {
    const id = `${groupeModeles}-${nom}`;
    const indisponible = disponibilite?.[nom] === false;
    const mesures = [
      info.wer_pct && `${info.wer_pct} % d’erreurs`,
      info.seconds && `${info.seconds} s pour 10 s`,
      `${info.size_mb} Mo`,
    ].filter(Boolean).join(' · ');

    return (
      <label key={nom} className="flex items-start gap-2 rounded-md border border-border p-2 text-sm text-text">
        <input
          type="radio"
          name={groupeModeles}
          value={nom}
          checked={selectedModel === nom}
          disabled={indisponible}
          onChange={() => setModel(nom)}
          aria-labelledby={`${id}-nom`}
          aria-describedby={`${id}-mesures`}
          className="mt-1 h-4 w-4 shrink-0 accent-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        />
        <span>
          <span id={`${id}-nom`}>{info.label}{indisponible ? ' (indisponible)' : ''}</span>
          <span id={`${id}-mesures`} className="block text-xs text-text-muted">{mesures}</span>
        </span>
      </label>
    );
  }

  return (
    <section className="rounded-md border border-border/50 p-4">
      <h4 className="text-sm font-semibold text-text flex items-center gap-2 mb-3">
        <Mic className="w-4 h-4 text-accent-cyan-ink" />
        Voix locale souveraine
      </h4>

      {!status.stt_available ? (
        <p className="text-xs text-text-muted">
          {status.install_hint || 'Voix locale indisponible.'}
        </p>
      ) : status.setup.state === 'running' ? (
        <div className="flex items-center gap-2 text-sm text-text-muted">
          <Spinner taille="bouton" className="text-accent-cyan-ink" />
          {status.setup.step || 'Téléchargement en cours...'}
        </div>
      ) : (
        <>
          {status.ready && (
            <>
              <div className="rounded-md bg-[var(--color-success-tint)] border border-success/40 p-3 mb-4">
                <p className="text-sm text-success">
                  Voix locale prête. Modèle actif : {status.whisper_models[status.active_whisper_model ?? '']?.label ?? status.active_whisper_model}.
                </p>
              </div>
              <div className="flex items-center justify-between">
                <div>
                  <span className="text-sm font-medium text-text">Utiliser pour le micro</span>
                  <span className="block text-xs text-text-muted">
                    {useLocal
                      ? 'Transcription 100 % locale (aucun cloud)'
                      : 'Transcription via Groq (cloud)'}
                  </span>
                </div>
                <button
                  onClick={handleToggleUseLocal}
                  className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${
                    useLocal ? 'bg-accent-cyan' : 'bg-surface-elevated'
                  }`}
                  role="switch"
                  aria-checked={useLocal}
                  aria-label="Utiliser la voix locale pour le micro"
                >
                  <span
                    className={`inline-block h-4 w-4 transform rounded-full bg-ink-on-fill transition-transform ${
                      useLocal ? 'translate-x-6' : 'translate-x-1'
                    }`}
                  />
                </button>
              </div>
            </>
          )}
          <fieldset className="min-w-0 mt-3">
            <legend className="mb-2 text-sm font-medium text-text">Modèle de dictée</legend>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,10rem),1fr))] gap-2">
              {principaux.map(choixModele)}
            </div>
            <p className="mt-2 text-xs text-text-muted">
              Le taux d’erreurs est mesuré sur environ 14 min d’audio. Le délai mesure le calcul
              d’un modèle déjà chargé sous Linux à quatre fils.
            </p>
            {autres.length > 0 && (
              <details className="mt-2" open={AUTRES_MODELES_WHISPER.has(selectedModel)}>
                <summary className="cursor-pointer text-xs text-text-muted">Autres modèles Whisper</summary>
                <div className="mt-2 grid grid-cols-[repeat(auto-fit,minmax(min(100%,10rem),1fr))] gap-2">
                  {autres.map(choixModele)}
                </div>
              </details>
            )}
          </fieldset>
          {modelInfo && (
            <p className="text-xs text-text-muted mt-2">
              {downloadMb > 0 ? `Environ ${downloadMb} Mo à télécharger.` : 'Déjà téléchargé.'}
              {modelInfo.ram_mb && ` Environ ${modelInfo.ram_mb} Mo de mémoire pour le modèle.`}
            </p>
          )}
          {selectedModel === 'parakeet' && (
            <p className="text-xs text-text-muted mt-2">
              Parakeet TDT 0.6B v3 de NVIDIA, converti et quantifié par Ilya Stupakov.
              {' '}<a className="underline" href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">Licence CC BY 4.0</a>.
            </p>
          )}
          {(!status.ready || selectedModel !== status.active_whisper_model) && (
            <Button
              className="mt-3"
              variant="primary"
              size="sm"
              disabled={status.models_available?.[selectedModel] === false}
              onClick={handleActivate}
            >
              {status.ready ? (noDownload ? 'Utiliser ce modèle' : 'Télécharger et utiliser ce modèle') : 'Activer la voix locale'}
            </Button>
          )}
          {status.setup.state === 'error' && (
            <p className="text-xs text-error mt-2">
              Échec du téléchargement : {status.setup.error} - réessaie (la reprise
              continue où ça s'était arrêté).
            </p>
          )}
          {error && <p role="alert" className="text-xs text-error mt-2">{error}</p>}
          {status.active_whisper_model === 'turbo' && <VoiceContactNames />}
        </>
      )}
    </section>
  );
}
