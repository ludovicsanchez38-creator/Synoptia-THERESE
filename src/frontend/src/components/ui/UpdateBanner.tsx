import { PAGE_TELECHARGEMENT } from '../../lib/phaseApplication';
import { useAutomaticUpdateChecks } from '../../lib/updatePreference';
import { useEffect, useLayoutEffect, useRef, useState, type MouseEventHandler } from 'react';
import { CheckCircle, Download, RefreshCw, X } from '../../lib/icones';
import { useMiseAJourNative, type ControleMiseAJourNative } from '../../hooks/useMiseAJourNative';
import { sanitizeErrorMessage } from '../../lib/sanitizeError';

/** Intervalle entre les vérifications automatiques (6 heures). */
const CHECK_INTERVAL_MS = 6 * 60 * 60 * 1000;
const STARTUP_DELAY_MS = 5_000;

/** Bandeau discret qui vérifie les mises à jour en arrière-plan. */
export function UpdateBanner({ surFermetureAuClavier }: { surFermetureAuClavier?: () => void }) {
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

  return (
    // La région existe avant le résultat du contrôle et entre deux offres.
    <div role="status" aria-live="polite">
      {!dismissed && (
        <EtatMiseAJourNative
          controle={controle}
          onFermer={(event) => {
            setDismissed(true);
            // Une activation au clavier déclenche un clic sans compteur de clics.
            if (event.detail === 0) surFermetureAuClavier?.();
          }}
        />
      )}
    </div>
  );
}

interface EtatMiseAJourNativeProps {
  controle: ControleMiseAJourNative;
  dansParametres?: boolean;
  onFermer?: MouseEventHandler<HTMLButtonElement>;
}

export function EtatMiseAJourNative({ controle, dansParametres = false, onFermer }: EtatMiseAJourNativeProps) {
  const { state, installer, redemarrer } = controle;
  const { phase } = state;
  const statut = useRef<HTMLDivElement>(null);
  const phasePrecedente = useRef(phase);
  const [garderResultatAuClavier, setGarderResultatAuClavier] = useState(false);
  const estAJour = phase === 'up-to-date';
  const redemarrageEnCours = state.phase === 'restarting';
  const redemarrageRefuse = state.phase === 'restart-required';
  const afficherFermeture = Boolean(onFermer) && !estAJour && state.phase !== 'preparing' && state.phase !== 'downloading';

  useLayoutEffect(() => {
    const changementDeMode = (phasePrecedente.current === 'available' && phase === 'manual')
      || (phasePrecedente.current === 'manual' && phase === 'available');
    phasePrecedente.current = phase;
    // Le contrôle peut retirer l’action ou la remplacer par un lien.
    if ((estAJour || changementDeMode) && garderResultatAuClavier && document.activeElement === document.body) {
      statut.current?.focus({ preventScroll: true });
    }
  }, [phase, estAJour, garderResultatAuClavier]);

  if (state.phase === 'idle' || (estAJour && !dansParametres && !garderResultatAuClavier)) return null;

  return (
    <div
      ref={statut}
      tabIndex={-1}
      onFocus={() => setGarderResultatAuClavier(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setGarderResultatAuClavier(false);
      }}
      data-testid={dansParametres ? undefined : 'update-banner'}
      className={estAJour
        ? 'flex items-center gap-2 text-sm text-success bg-[var(--color-success-tint)] rounded-md px-3 py-2 focus-visible:-outline-offset-2'
        : `relative flex items-center justify-center gap-3 py-2 text-sm focus-visible:-outline-offset-2 ${
          afficherFermeture ? 'pl-4 pr-12' : 'px-4'
        }${afficherFermeture || dansParametres ? ' flex-wrap' : ''}${dansParametres ? ' rounded-md' : ''}`}
      style={estAJour ? undefined : {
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
      {estAJour && (
        <>
          <CheckCircle className="w-4 h-4" />
          THÉRÈSE est à jour
        </>
      )}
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
            onClick={(event) => {
              if (event.detail === 0) {
                // Le bouton disparaît dès la préparation. Le statut reste en place.
                statut.current?.focus({ preventScroll: true });
                setGarderResultatAuClavier(true);
              }
              void installer(state.version);
            }}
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

      {(state.phase === 'ready' || redemarrageEnCours || redemarrageRefuse) && (
        <>
          <RefreshCw size={16} className={`text-accent-cyan-ink shrink-0${redemarrageEnCours ? ' animate-spin' : ''}`} />
          <span className="text-text">
            {redemarrageEnCours ? 'Redémarrage de THÉRÈSE…' : (
              <>
                Mise à jour <strong className="text-accent-cyan-ink">v{state.version}</strong>
                {redemarrageRefuse ? ' installée. Ferme et rouvre THÉRÈSE pour l’appliquer.' : ' prête'}
              </>
            )}
          </span>
          <button
            onClick={() => redemarrer(state.version)}
            aria-disabled={redemarrageEnCours || undefined}
            data-testid={dansParametres ? undefined : redemarrageRefuse ? 'update-restart-retry-btn' : 'update-restart-btn'}
            className="ml-2 px-3 py-1 rounded-md text-sm font-medium transition-colors aria-disabled:cursor-default aria-disabled:opacity-50"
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
            {redemarrageRefuse ? 'Réessayer' : 'Redémarrer THÉRÈSE'}
          </button>
        </>
      )}

      {state.phase === 'error' && (
        <>
          <span className="text-accent-magenta-ink">{sanitizeErrorMessage(state.message)}</span>
        </>
      )}

      {afficherFermeture && (
        <button
          type="button"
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
