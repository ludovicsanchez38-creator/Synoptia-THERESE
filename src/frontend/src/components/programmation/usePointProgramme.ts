import { useCallback, useEffect, useRef, useState } from 'react';
import {
  arreterProgrammation, listerProgrammations, preparerLePointMaintenant, type Programmation,
} from '../../services/api/programmations';
import { gesteBloqueEnDemo } from '../../lib/gesteEnDemo';
import { useRelireApresUnGeste } from '../../lib/listesARelire';
import { ouvrirLeFil } from '../../lib/filDuServeur';

/** Deux écrans montrent le point (accueil et conversation) : un changement dans l'un se voit dans l'autre. */
const CHANGEMENT = 'therese:programmations';
export const signalerUnChangement = () => window.dispatchEvent(new Event(CHANGEMENT));

export function useProgrammations() {
  const [liste, setListe] = useState<Programmation[] | null>(null);
  const [operation, setOperation] = useState(false);
  const [erreur, setErreur] = useState('');
  const vivant = useRef(true);

  const lecture = useRef(0);
  const relire = useCallback(async () => {
    const numero = ++lecture.current;
    try {
      const lues = await listerProgrammations();
      if (vivant.current && numero === lecture.current) setListe(Array.isArray(lues) ? lues : []);
    } catch {
      // Sans réponse du moteur, l'écran ne prétend pas qu'aucun point n'est programmé.
      if (vivant.current && numero === lecture.current) setListe(null);
    }
  }, []);

  useRelireApresUnGeste(true, relire);
  useEffect(() => {
    vivant.current = true;
    void relire();
    window.addEventListener(CHANGEMENT, relire);
    // Le prochain passage change après chaque échéance : relu au retour sur la fenêtre.
    window.addEventListener('focus', relire);
    return () => {
      vivant.current = false;
      window.removeEventListener(CHANGEMENT, relire);
      window.removeEventListener('focus', relire);
    };
  }, [relire]);

  const effectuer = useCallback(async (geste: () => Promise<unknown>): Promise<boolean> => {
    if (gesteBloqueEnDemo()) return false;
    setOperation(true);
    setErreur('');
    try {
      await geste();
      signalerUnChangement();
      return true;
    } catch (cause) {
      if (vivant.current) setErreur(cause instanceof Error ? cause.message : 'L’opération a échoué.');
      return false;
    } finally {
      if (vivant.current) setOperation(false);
    }
  }, []);

  return {
    lu: liste !== null, operation, erreur, effectuer,
    points: liste?.filter(({ genre }) => genre === 'point') ?? [],
    // Du plus proche au plus lointain : l'ordre de création mettait celui de tout à l'heure en troisième.
    rappels: (liste?.filter(({ genre }) => genre === 'rappel') ?? []).sort((a, b) => `${a.le} ${a.heure}`.localeCompare(`${b.le} ${b.heure}`)),
    arreter: (id: string) => effectuer(() => arreterProgrammation(id)),
    voirMaintenant: (id: string) => effectuer(async () => {
      const { conversation_id: fil } = await preparerLePointMaintenant(id);
      await ouvrirLeFil(fil);
    }),
  };
}
