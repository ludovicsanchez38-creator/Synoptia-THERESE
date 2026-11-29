/**
 * THÉRÈSE v2 - Surveillance du moteur local
 */

import { useEffect, useCallback, useRef } from 'react';
import { useStatusStore, type ConnectionState } from '../stores/statusStore';
import { checkHealth } from '../services/api';
import { DELAI_MOTEUR_LENT_MS, signalerLenteurMoteur } from '../services/api/core';

const HEALTH_CHECK_INTERVAL = 30_000;
const RETRY_DELAY = 2_000;
const MAX_RETRIES = 5;
const SEUIL_LENTEUR_MS = 5_000;

export function useHealthCheck(enabled: boolean = true) {
  const { setConnectionState, updatePing, addNotification } = useStatusStore();
  const retriesRef = useRef(0);
  const sondeRef = useRef<Promise<boolean> | null>(null);
  const lenteurRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const generationRef = useRef(0);
  const outageNotifiedRef = useRef(false);
  const wasConnectedRef = useRef(false);

  const performCheck = useCallback((): Promise<boolean> => {
    if (!enabled) return Promise.resolve(false);
    if (sondeRef.current) return sondeRef.current;

    const génération = generationRef.current;
    const début = Date.now();
    const publierÉtat = (état: ConnectionState) => {
      signalerLenteurMoteur(état === 'slow');
      setConnectionState(état);
    };
    lenteurRef.current = setTimeout(() => {
      // Une coupure déjà constatée reste visible pendant sa vérification.
      if (retriesRef.current === 0) publierÉtat('slow');
    }, SEUIL_LENTEUR_MS);

    const sonde = checkHealth(DELAI_MOTEUR_LENT_MS).then(
      (health) => {
        if (generationRef.current !== génération) return false;
        const latency = Date.now() - début;
        updatePing(latency);
        publierÉtat(latency >= SEUIL_LENTEUR_MS ? 'slow' : 'connected');
        retriesRef.current = 0;
        outageNotifiedRef.current = false;

        if (!wasConnectedRef.current) {
          console.log(`[THÉRÈSE] Connected to backend v${health.version}`);
        }
        wasConnectedRef.current = true;
        return true;
      },
      (error: unknown) => {
        if (generationRef.current !== génération) return false;
        const nom = (error as { name?: string } | null)?.name;
        publierÉtat(nom === 'TimeoutError' ? 'error' : 'disconnected');
        retriesRef.current++;
        wasConnectedRef.current = false;
        console.warn(`[THÉRÈSE] Health check failed (attempt ${retriesRef.current}):`, error);

        // Une seule notification par coupure. La reconnexion continue.
        if (retriesRef.current >= MAX_RETRIES && !outageNotifiedRef.current) {
          outageNotifiedRef.current = true;
          addNotification({
            type: 'error',
            title: 'Moteur local indisponible',
            message: 'Nouvelle tentative automatique en arrière-plan',
          });
        }
        return false;
      },
    ).finally(() => {
      if (generationRef.current === génération) {
        clearTimeout(lenteurRef.current);
        sondeRef.current = null;
      }
    });
    sondeRef.current = sonde;
    return sonde;
  }, [enabled, setConnectionState, updatePing, addNotification]);

  useEffect(() => {
    if (!enabled) return;

    const génération = generationRef.current;
    let prochaineSonde: ReturnType<typeof setTimeout> | undefined;
    retriesRef.current = 0;
    outageNotifiedRef.current = false;

    const checkAndSchedule = async () => {
      const success = await performCheck();
      if (generationRef.current !== génération) return;
      prochaineSonde = setTimeout(
        () => void checkAndSchedule(),
        success || retriesRef.current >= MAX_RETRIES ? HEALTH_CHECK_INTERVAL : RETRY_DELAY,
      );
    };

    void checkAndSchedule();

    return () => {
      generationRef.current = génération + 1;
      signalerLenteurMoteur(false);
      sondeRef.current = null;
      clearTimeout(lenteurRef.current);
      clearTimeout(prochaineSonde);
    };
  }, [enabled, performCheck]);

  return { refresh: performCheck };
}
