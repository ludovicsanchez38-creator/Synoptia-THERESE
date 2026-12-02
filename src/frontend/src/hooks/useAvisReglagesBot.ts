import { useEffect, useRef } from 'react';
import { EVENEMENT_MOTEUR_IMAGES, lireDemandesReglagesBot } from '../services/api/reglagesBot';
import { useDemoStore } from '../stores/demoStore';
import { usePanelStore } from '../stores/panelStore';
import { useStatusStore } from '../stores/statusStore';

export function useAvisReglagesBot(actif: boolean) {
  const demonstration = useDemoStore((etat) => etat.enabled);
  const annoncees = useRef<string[]>([]);
  const revisionChat = useRef<number | null>(null);
  const revisionImages = useRef<number | null>(null);

  useEffect(() => {
    if (!actif || demonstration) return;
    const controle = new AbortController();
    let lectureEnCours = false;

    async function lire() {
      if (lectureEnCours || document.visibilityState === 'hidden') return;
      lectureEnCours = true;
      try {
        const etat = await lireDemandesReglagesBot(controle.signal);
        if (controle.signal.aborted || !Array.isArray(etat?.demandes)) return;
        const ids = etat.demandes;
        if (etat.revision_chat !== null && etat.revision_chat !== revisionChat.current) {
          window.dispatchEvent(new Event('therese:llm-config-changed'));
        }
        revisionChat.current = etat.revision_chat;
        if (typeof etat.revision_images === 'number' && etat.revision_images !== revisionImages.current) {
          window.dispatchEvent(new Event(EVENEMENT_MOTEUR_IMAGES));
        }
        revisionImages.current = etat.revision_images ?? null;
        if (ids.some((id) => !annoncees.current.includes(id))) {
          useStatusStore.getState().addNotification({
            type: 'info',
            title: 'Demande de réglage de Hermes',
            message: 'Relis le changement proposé dans Sécurité et confidentialité.',
            duration: 0,
            action: {
              label: 'Relire la demande',
              onClick: () => usePanelStore.getState().openSettings('privacy', 'reglagesBot'),
            },
          });
        }
        annoncees.current = ids;
      } catch {
        // La prochaine lecture reprend quand le moteur local répond.
      } finally {
        lectureEnCours = false;
      }
    }

    void lire();
    const intervalle = window.setInterval(lire, 30_000);
    document.addEventListener('visibilitychange', lire);
    return () => {
      controle.abort();
      window.clearInterval(intervalle);
      document.removeEventListener('visibilitychange', lire);
    };
  }, [actif, demonstration]);
}
