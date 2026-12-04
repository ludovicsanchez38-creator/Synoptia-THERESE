import { PAGE_TELECHARGEMENT } from '../../lib/phaseApplication';
import { useAutomaticUpdateChecks } from '../../lib/updatePreference';
import { useEffect, useState } from 'react';
import { CheckCircle, Download, RefreshCw, X } from 'lucide-react';
import { useMiseAJourNative, type ControleMiseAJourNative } from '../../hooks/useMiseAJourNative';
import { sanitizeErrorMessage } from '../../lib/sanitizeError';

/** Intervalle entre les vérifications automatiques (6 heures). */
const CHECK_INTERVAL_MS = 6 * 60 * 60 * 1000;
const STARTUP_DELAY_MS = 5_000;

/** Bandeau discret qui vérifie les mises à jour en arrière-plan. */
export function UpdateBanner() {
  const controle = useMiseAJourNative();
  const { verifier } = controle;
  const [dismissed, setDismissed] = useState(false);
  const automatic = useAutomaticUpdateChecks();

  useEffect(() => {
    if (!automatic) return;
    async function verifierAutomatiquement() {
      try {
        if (await verifier(true)) setDismissed(false);
      } catch (err) {
        console.warn('[UpdateBanner] Vérification échouée :', err);
      }
    }
    const startupTimer = setTimeout(verifierAutomatiquement, STARTUP_DELAY_MS);
    const intervalId = setInterval(verifierAutomatiquement, CHECK_INTERVAL_MS);
    return () => {
      clearTimeout(startupTimer);
      clearInterval(intervalId);
    };
  }, [verifier, automatic]);

  if (dismissed) return null;
  return <EtatMiseAJourNative controle={controle} onFermer={() => setDismissed(true)} />;
}

interface EtatMiseAJourNativeProps {
  controle: ControleMiseAJourNative;
  dansParametres?: boolean;
  onFermer?: () => void;
}

export function EtatMiseAJourNative({ controle, dansParametres = false, onFermer }: EtatMiseAJourNativeProps) {
  const { state, installer, redemarrer } = controle;
  if (state.phase === 'idle') return null;
  if (state.phase === 'up-to-date') {
    return dansParametres ? (
      <div role="status" className="flex items-center gap-2 text-sm text-success bg-[var(--color-success-tint)] rounded-md px-3 py-2">
        <CheckCircle className="w-4 h-4" />
        THÉRÈSE est à jour
      </div>
    ) : null;
  }

  return (
    <div
      role="status"
      aria-live="polite"
      data-testid={dansParametres ? undefined : 'update-banner'}
      className={`relative flex items-center justify-center gap-3 px-4 py-2 text-sm${dansParametres ? ' flex-wrap rounded-md' : ''}`}
      style={{
        background: state.phase === 'error'
          ? 'rgba(225, 29, 141, 0.15)'
          : 'rgba(34, 211, 238, 0.1)',
        borderBottom: '1px solid',
        borderColor: state.phase === 'error'
          ? 'rgba(225, 29, 141, 0.3)'
          : 'rgba(34, 211, 238, 0.2)',
      }}
    >
      {/* Contenu selon la phase */}
      {state.phase === 'manual' && (
        <>
          <span className="text-text">
            Impossible de vérifier automatiquement les mises à jour pour cette installation. Tu peux télécharger THÉRÈSE et l’installer manuellement.
          </span>
          <a
            href={PAGE_TELECHARGEMENT}
            target="_blank"
            rel="noopener noreferrer"
            className="text-accent-cyan-ink underline"
            onClick={(event) => {
              event.preventDefault();
              import('@tauri-apps/plugin-shell').then(({ open }) => open(PAGE_TELECHARGEMENT)).catch(() => {
                window.open(PAGE_TELECHARGEMENT, '_blank', 'noopener,noreferrer');
              });
            }}
          >
            Télécharger THÉRÈSE
          </a>
        </>
      )}
      {state.phase === 'available' && (
        <>
          <Download size={16} className="text-accent-cyan-ink shrink-0" />
          <span className="text-text">
            {dansParametres
              ? <>Nouvelle version disponible : <strong className="text-accent-cyan-ink">{state.version}</strong></>
              : <>Nouvelle version <strong className="text-accent-cyan-ink">{state.version}</strong> disponible</>}
          </span>
          <button
            onClick={() => installer(state.version)}
            data-testid={dansParametres ? undefined : 'update-install-btn'}
            className="ml-2 px-3 py-1 rounded-md text-sm font-medium transition-colors"
            style={{
              background: 'rgba(34, 211, 238, 0.2)',
              color: 'var(--color-accent)',
              border: '1px solid rgba(34, 211, 238, 0.3)',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = 'rgba(34, 211, 238, 0.3)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'rgba(34, 211, 238, 0.2)';
            }}
          >
            Installer maintenant
          </button>
        </>
      )}

      {state.phase === 'preparing' && (
        <span className="text-text">Préparation de la mise à jour…</span>
      )}

      {state.phase === 'downloading' && (
        <>
          <RefreshCw size={16} className="text-accent-cyan-ink shrink-0 animate-spin" />
          <span className="text-text">
            Téléchargement de la v{state.version}...
            {state.progress > 0 && (
              <span className="text-text-muted ml-1">({state.progress}%)</span>
            )}
          </span>
        </>
      )}

      {state.phase === 'installing' && (
        <>
          <RefreshCw size={16} className="text-accent-cyan-ink shrink-0 animate-spin" />
          <span className="text-text">Installation de la v{state.version}…</span>
        </>
      )}

      {state.phase === 'recovering' && (
        <span className="text-text">Mise à jour interrompue. Relance du moteur de THÉRÈSE…</span>
      )}

      {state.phase === 'ready' && (
        <>
          <RefreshCw size={16} className="text-accent-cyan-ink shrink-0" />
          <span className="text-text">
            Mise à jour <strong className="text-accent-cyan-ink">v{state.version}</strong> prête
          </span>
          <button
            onClick={() => redemarrer(state.version)}
            data-testid={dansParametres ? undefined : 'update-restart-btn'}
            className="ml-2 px-3 py-1 rounded-md text-sm font-medium transition-colors"
            style={{
              background: 'rgba(34, 211, 238, 0.2)',
              color: 'var(--color-accent)',
              border: '1px solid rgba(34, 211, 238, 0.3)',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = 'rgba(34, 211, 238, 0.3)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'rgba(34, 211, 238, 0.2)';
            }}
          >
            Redémarrer THÉRÈSE
          </button>
        </>
      )}

      {state.phase === 'restart-required' && (
        <>
          <RefreshCw size={16} className="text-accent-cyan-ink shrink-0" />
          <span className="text-text">
            Mise à jour <strong className="text-accent-cyan-ink">v{state.version}</strong> installée.
            {' '}Ferme et rouvre THÉRÈSE pour l'appliquer.
          </span>
          <button
            onClick={() => redemarrer(state.version)}
            data-testid={dansParametres ? undefined : 'update-restart-retry-btn'}
            className="ml-2 px-3 py-1 rounded-md text-sm font-medium transition-colors"
            style={{
              background: 'rgba(34, 211, 238, 0.2)',
              color: 'var(--color-accent)',
              border: '1px solid rgba(34, 211, 238, 0.3)',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = 'rgba(34, 211, 238, 0.3)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'rgba(34, 211, 238, 0.2)';
            }}
          >
            Réessayer
          </button>
        </>
      )}

      {state.phase === 'error' && (
        <>
          <span className="text-accent-magenta-ink">{sanitizeErrorMessage(state.message)}</span>
        </>
      )}

      {/* Bouton fermer (sauf pendant le telechargement) */}
      {onFermer && state.phase !== 'preparing' && state.phase !== 'downloading' && (
        <button
          onClick={onFermer}
          className="absolute right-2 top-1/2 -translate-y-1/2 p-1 rounded-sm text-text-muted hover:text-text transition-colors"
          aria-label="Fermer le bandeau de mise à jour"
        >
          <X size={14} />
        </button>
      )}
    </div>
  );
}
