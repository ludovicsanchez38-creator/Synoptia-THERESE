import { useEffect, useRef } from 'react';
import { lireRappelCourrier } from '../services/api/courrierEnAttente';
import { markNotificationRead } from '../services/api/notifications';
import { useDemoStore } from '../stores/demoStore';
import { useEmailStore } from '../stores/emailStore';
import { useNavigationStore } from '../stores/navigationStore';
import { useStatusStore } from '../stores/statusStore';

export function useRappelCourrier(actif: boolean) {
  const demonstration = useDemoStore((etat) => etat.enabled);
  const dernier = useRef<string | null>(null);

  useEffect(() => {
    if (!actif || demonstration) return;
    const controle = new AbortController();
    let lectureEnCours = false;

    async function lire() {
      if (lectureEnCours || document.visibilityState === 'hidden') return;
      lectureEnCours = true;
      try {
        const rappel = await lireRappelCourrier(controle.signal);
        if (controle.signal.aborted || typeof rappel?.id !== 'string') return;
        if (dernier.current !== rappel.id) {
          dernier.current = rappel.id;
          useStatusStore.getState().addNotification({
            type: 'info', title: rappel.title, message: rappel.message, duration: 0,
            action: {
              label: 'Voir les mails en attente',
              onClick: () => {
                useEmailStore.setState({ enAttenteDemandee: true });
                useNavigationStore.getState().setView('email');
              },
            },
          });
        }
        await markNotificationRead(rappel.id);
      } catch {
        // Le prochain réveil relit le rappel quand le moteur local répond.
      } finally {
        lectureEnCours = false;
      }
    }

    void lire();
    const minute = window.setInterval(lire, 60_000);
    document.addEventListener('visibilitychange', lire);
    return () => {
      controle.abort();
      window.clearInterval(minute);
      document.removeEventListener('visibilitychange', lire);
    };
  }, [actif, demonstration]);
}
