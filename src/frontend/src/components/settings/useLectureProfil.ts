import { useEffect, useState } from 'react';

export function useLectureProfil<T>(lire: (signal: AbortSignal) => Promise<T>, revision = 0) {
  const [lecture, setLecture] = useState<{ revision: number; resultat: T | 'illisible' } | null>(null);

  useEffect(() => {
    const controleur = new AbortController();
    const { signal } = controleur;
    let reprise: ReturnType<typeof setTimeout> | undefined;

    async function charger(peutReprendre: boolean) {
      try {
        const resultat = await lire(signal);
        if (!signal.aborted) setLecture({ revision, resultat });
      } catch {
        if (signal.aborted) return;
        setLecture({ revision, resultat: 'illisible' });
        if (peutReprendre) reprise = setTimeout(() => { void charger(false); }, 3000);
      }
    }

    void charger(true);
    return () => {
      controleur.abort();
      clearTimeout(reprise);
    };
  }, [lire, revision]);

  return lecture?.revision === revision ? lecture.resultat : null;
}
