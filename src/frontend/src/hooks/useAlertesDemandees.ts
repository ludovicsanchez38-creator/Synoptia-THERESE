import { useEffect, useRef } from 'react';
import { alertesAMontrer, markNotificationRead, type AppNotification } from '../services/api/notifications';
import { ouvrirLeFil, relireLeFil } from '../lib/filDuServeur';
import { useDemoStore } from '../stores/demoStore';
import { useEmailStore } from '../stores/emailStore';
import { useNavigationStore } from '../stores/navigationStore';
import { useStatusStore } from '../stores/statusStore';

/** Où mène le bouton d'une alerte. Une adresse inconnue n'en propose aucun. */
export function ouvrirDepuisLAlerte(alerte: Pick<AppNotification, 'action_url'>): (() => void) | null {
  const suivi = /^\/email\/suivis\/([\w-]+)$/.exec(alerte.action_url ?? '')?.[1];
  if (suivi) {
    return () => {
      useEmailStore.setState({ enAttenteDemandee: true, suiviDemande: suivi });
      useNavigationStore.getState().setView('email');
    };
  }
  const fil = filDeLAlerte(alerte);
  return fil ? () => { void ouvrirLeFil(fil); } : null;
}

function filDeLAlerte(alerte: Pick<AppNotification, 'action_url'>): string | undefined {
  return /^\/conversations\/([\w-]+)$/.exec(alerte.action_url ?? '')?.[1];
}

/**
 * 0.93 : ce que la personne a demandé à savoir (pas de réponse à un mail, point
 * programmé, rappel). Lu à l'ouverture puis chaque minute ; une alerte reste
 * affichée jusqu'à ce qu'on la ferme et n'est montrée qu'une fois.
 */
export function useAlertesDemandees(actif: boolean) {
  const demonstration = useDemoStore((etat) => etat.enabled);
  const montrees = useRef(new Set<string>());

  useEffect(() => {
    if (!actif || demonstration) return;
    let vivant = true;
    let lectureEnCours = false;
    const visible = () => vivant && document.visibilityState !== 'hidden';

    async function lire() {
      if (lectureEnCours || !visible()) return;
      lectureEnCours = true;
      try {
        const alertes = await alertesAMontrer();
        if (!Array.isArray(alertes)) return;
        for (const alerte of alertes) {
          // La fenêtre peut se masquer pendant la lecture du lot ou
          // l’acquittement de l’alerte précédente. Reprendre au retour.
          if (!visible()) return;
          if (!montrees.current.has(alerte.id)) {
            montrees.current.add(alerte.id);
            const ouvrir = ouvrirDepuisLAlerte(alerte);
            // Le fil du point rejoint « Récents » même si l'alerte est fermée sans l'ouvrir.
            const fil = filDeLAlerte(alerte);
            if (fil) void relireLeFil(fil).catch(() => undefined);
            useStatusStore.getState().addNotification({
              type: 'info', title: alerte.title, message: alerte.message, duration: 0,
              ...(ouvrir ? { action: { label: alerte.action_label ?? 'Ouvrir', onClick: ouvrir } } : {}),
            });
          }
          await markNotificationRead(alerte.id);
        }
      } catch {
        // Le prochain passage relit les alertes quand le moteur local répond.
      } finally {
        lectureEnCours = false;
      }
    }

    void lire();
    const minute = window.setInterval(lire, 60_000);
    document.addEventListener('visibilitychange', lire);
    return () => {
      vivant = false;
      window.clearInterval(minute);
      document.removeEventListener('visibilitychange', lire);
    };
  }, [actif, demonstration]);
}
