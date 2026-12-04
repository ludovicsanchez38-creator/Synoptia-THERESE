import { createContext, useCallback, useContext, useRef, useState } from 'react';
import { automaticUpdateChecks, checkNativeUpdate } from '../lib/updatePreference';
import { isTauri } from '../lib/utils';
import { API_BASE } from '../services/api/core';

type UpdateState =
  | { phase: 'idle' }
  | { phase: 'up-to-date' }
  | { phase: 'manual' }
  | { phase: 'available'; version: string }
  | { phase: 'preparing' }
  | { phase: 'downloading'; version: string; progress: number }
  | { phase: 'installing'; version: string }
  | { phase: 'recovering' }
  | { phase: 'ready'; version: string }
  | { phase: 'restarting'; version: string }
  | { phase: 'restart-required'; version: string }
  | { phase: 'error'; message: string };

type SystemeMiseAJour = 'linux' | 'macos' | 'windows';

async function systemeInstallationAutomatique(): Promise<SystemeMiseAJour | null> {
  try {
    // B-1111 : même type d'installation que celui utilisé par le plugin Rust.
    // Un .deb extrait à la main ne doit pas tomber dans install_appimage.
    const { getBundleType } = await import('@tauri-apps/api/app');
    const type = await getBundleType();
    if (!['deb', 'app', 'nsis', 'msi'].includes(type)) return null;
    // Le système natif fait foi, même si la webview masque sa plateforme.
    const { invoke } = await import('@tauri-apps/api/core');
    const systeme = await invoke<{ os?: string; linux_debian?: boolean }>('get_system_info');
    switch (systeme?.os) {
      case 'linux': return type === 'deb' && systeme.linux_debian === true ? 'linux' : null;
      case 'macos': return type === 'app' ? 'macos' : null;
      case 'windows': return type === 'nsis' || type === 'msi' ? 'windows' : null;
      default: return null;
    }
  } catch {
    // Type inconnu ou API indisponible : proposer l'installation manuelle.
    return null;
  }
}

export function useControleMiseAJourNative() {
  const [state, setState] = useState<UpdateState>({ phase: 'idle' });
  const installationVerrouillee = useRef(false);
  const redemarrageEnCours = useRef(false);
  const verificationNative = useRef<ReturnType<typeof checkNativeUpdate> | null>(null);

  const verifier = useCallback(async (automatique: boolean) => {
    if (!isTauri() || (automatique && !automaticUpdateChecks())) return false;
    if (installationVerrouillee.current) return true;
    if (!(await systemeInstallationAutomatique())) {
      if (automatique && !installationVerrouillee.current) setState({ phase: 'manual' });
      return false;
    }

    // Le clic et le contrôle périodique peuvent arriver ensemble.
    if (!verificationNative.current) {
      verificationNative.current = checkNativeUpdate(automatique).finally(() => {
        verificationNative.current = null;
      });
    }
    let update = await verificationNative.current;
    // Un clic manuel aboutit même si la vérification automatique a été annulée.
    if (update === undefined && !automatique) update = await checkNativeUpdate(false);
    if (update === undefined) return false;
    if (!installationVerrouillee.current) {
      setState(update?.available ? { phase: 'available', version: update.version } : { phase: 'up-to-date' });
    }
    return true;
  }, []);

  const installer = useCallback(async (versionConfirmee: string) => {
    if (!isTauri() || installationVerrouillee.current) return;
    installationVerrouillee.current = true;
    setState({ phase: 'preparing' });

    let installationLancee = false;
    let arretDemande = false;
    let telechargementTermine = false;
    try {
      // Revérifier au clic avant tout téléchargement ou arrêt du moteur.
      const systeme = await systemeInstallationAutomatique();
      if (!systeme) {
        setState({ phase: 'manual' });
        return;
      }
      const update = await checkNativeUpdate(false);

      if (!update?.available) {
        setState({ phase: 'up-to-date' });
        return;
      }

      const version = update.version;
      if (version !== versionConfirmee) {
        setState({ phase: 'available', version });
        return;
      }
      setState({ phase: 'downloading', version, progress: 0 });

      arretDemande = true;
      // BUG-099 : Arrêter le backend sidecar AVANT l'installation
      // pour éviter le verrou backend.exe sur Windows
      try {
        // Revue 0.40.1 (F8) : marquer l'arrêt comme volontaire côté Rust,
        // sinon le watcher relance le backend pendant l'installation.
        try {
          const { invoke } = await import('@tauri-apps/api/core');
          await invoke('prepare_backend_shutdown');
        } catch {
          // Hors Tauri (dev navigateur) : rien à préparer.
        }
        await fetch(`${API_BASE}/api/shutdown`, { method: 'POST' });
        // Health check poll : attendre que le backend soit vraiment mort
        const MAX_WAIT = 10_000;
        const POLL_INTERVAL = 500;
        let waited = 0;
        while (waited < MAX_WAIT) {
          try {
            await fetch(`${API_BASE}/health`);
            // Backend répond encore, on attend
            await new Promise(r => setTimeout(r, POLL_INTERVAL));
            waited += POLL_INTERVAL;
          } catch {
            // Connexion refusée = backend mort, on peut continuer
            break;
          }
        }
      } catch {
        // Backend peut déjà être arrêté ou indisponible - on continue
      }

      let contentLength = 0;
      let downloaded = 0;

      await update.downloadAndInstall((event) => {
        if (event.event === 'Started' && event.data.contentLength) {
          contentLength = event.data.contentLength;
        } else if (event.event === 'Progress') {
          downloaded += event.data.chunkLength;
          const progress = contentLength > 0
            ? Math.round((downloaded / contentLength) * 100)
            : 0;
          setState((prev) =>
            prev.phase === 'downloading' ? { phase: 'downloading', version, progress } : prev
          );
        } else if (event.event === 'Finished') {
          // Tauri signale la réception des octets avant de vérifier et installer le paquet.
          telechargementTermine = true;
          setState((prev) =>
            prev.phase === 'downloading' ? { phase: 'installing', version } : prev
          );
        }
      });

      installationLancee = true;
      // Sous Windows, l’installateur prend en charge la relance.
      setState({ phase: systeme === 'windows' ? 'installing' : 'ready', version });
    } catch (err) {
      console.error('[UpdateBanner] Erreur installation:', err);

      // L’IPC de Tauri rejette la promesse avec une chaîne.
      const detail = err instanceof Error ? err.message : typeof err === 'string' ? err : '';
      const motif = detail.toLowerCase();
      const reprise = 'Clique sur « Vérifier les mises à jour » pour réessayer.';
      let probleme = 'L’installation de la mise à jour a échoué.';
      if (!arretDemande) {
        probleme = 'La vérification de la mise à jour a échoué.';
      } else if (!telechargementTermine) {
        probleme = 'Le téléchargement de la mise à jour a échoué. Vérifie ta connexion.';
      } else if (motif.includes('signature') || motif.includes('minisign')) {
        probleme = 'Erreur de signature de la mise à jour. Le fichier reçu n’a pas pu être vérifié.';
      } else if (motif.includes('permission') || motif.includes('access denied')) {
        probleme = 'L’installation de la mise à jour a échoué. Vérifie les droits d’accès au dossier d’installation.';
      }

      // Revue 0.40.1 (F8) : le backend a été arrêté volontairement avant
      // l'installation (prepare_backend_shutdown + /api/shutdown). Si la mise
      // à jour échoue ici, la session resterait SANS moteur et sans relance
      // automatique - on le relance explicitement (réarme aussi le watcher).
      if (arretDemande) {
        setState({ phase: 'recovering' });
        try {
          const { invoke } = await import('@tauri-apps/api/core');
          await invoke('restart_backend');
        } catch {
          // Hors Tauri ou relance impossible : le bandeau moteur prendra le relais.
        }
      }
      setState({ phase: 'error', message: `${probleme} ${reprise}` });
    } finally {
      if (!installationLancee) installationVerrouillee.current = false;
    }
  }, []);

  const redemarrer = useCallback(async (version: string) => {
    if (redemarrageEnCours.current) return;
    redemarrageEnCours.current = true;
    setState({ phase: 'restarting', version });
    try {
      // Attendre un peu avant le redémarrage pour laisser le temps aux processus de finir
      await new Promise(resolve => setTimeout(resolve, 1000));

      const { relaunch } = await import('@tauri-apps/plugin-process');
      await relaunch();

    } catch (relaunchError) {
      console.error('[UpdateBanner] Erreur relaunch:', relaunchError);

      // L’installation est confirmée. Proposer un redémarrage manuel
      // quand la relance par Tauri échoue.
      redemarrageEnCours.current = false;
      setState({ phase: 'restart-required', version });
    }
  }, []);

  return { state, verifier, installer, redemarrer };
}

export type ControleMiseAJourNative = ReturnType<typeof useControleMiseAJourNative>;
export const ContexteMiseAJourNative = createContext<ControleMiseAJourNative | null>(null);

export function useMiseAJourNative(): ControleMiseAJourNative {
  const controle = useContext(ContexteMiseAJourNative);
  const controleAutonome = useControleMiseAJourNative();
  return controle ?? controleAutonome;
}
