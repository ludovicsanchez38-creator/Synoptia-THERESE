import type { EvenementDebat } from '../../services/api/board';
import { ajouterAuFil } from './filDebat';

interface Lecture {
  signal: AbortSignal;
  flux: (apres: number) => AsyncIterable<EvenementDebat>;
  publier: (fil: EvenementDebat[]) => void;
  coupure: () => void;
  auRaccord?: (recevoir: (evenement: EvenementDebat) => void) => void;
  pause?: (ms: number, signal: AbortSignal) => Promise<void>;
}

function attendre(ms: number, signal: AbortSignal) {
  return new Promise<void>(resolve => {
    const minuterie = setTimeout(terminer, ms);
    function terminer() {
      clearTimeout(minuterie);
      signal.removeEventListener('abort', terminer);
      resolve();
    }
    signal.addEventListener('abort', terminer, { once: true });
  });
}

/** Une seule lecture du débat lancé. La reconnexion ne redemande jamais le lancement. */
export async function suivreFilDebat({ signal, flux, publier, coupure, auRaccord, pause = attendre }: Lecture) {
  let fil: EvenementDebat[] = [];
  let delai = 250;

  function recevoir(e: EvenementDebat) {
    if (signal.aborted) return;
    const suite = ajouterAuFil(fil, e);
    if (suite === fil) return;
    fil = suite;
    delai = 250;
    publier(fil);
  }

  // La réponse à l’intervention peut arriver avant sa copie dans le flux.
  // Si une autre réplique la précède, laisser le flux fournir les deux dans l’ordre.
  auRaccord?.(e => {
    if (e.type === 'intervention' && fil.length && e.seq === fil.length + 1) recevoir(e);
  });

  while (!signal.aborted) {
    try {
      for await (const evenement of flux(fil.length)) {
        if (signal.aborted) return;
        recevoir(evenement);
        if (fil.at(-1)?.type === 'fin') return;
      }
    } catch (e) {
      // Un refus explicite de lecture doit être présenté au dirigeant.
      if (e instanceof Error && 'status' in e && typeof e.status === 'number'
        && e.status >= 400 && e.status < 500) throw e;
    }
    if (signal.aborted) return;
    coupure();
    if (signal.aborted) return;
    await pause(delai, signal);
    delai = Math.min(4000, delai * 2);
  }
}
