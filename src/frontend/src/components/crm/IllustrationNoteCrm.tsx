import { useEffect, useRef, useState } from 'react';
import { lireIllustrationNote } from '../../services/api/meetingNotes';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';

export function IllustrationNoteCrm({ activiteId }: { activiteId: string }) {
  const action = useRef<AbortController | null>(null);
  const url = useRef<string | null>(null);
  const [apercu, setApercu] = useState<string | null>(null);
  const [lecture, setLecture] = useState(false);
  const [erreur, setErreur] = useState('');
  useEffect(() => () => {
    action.current?.abort();
    if (url.current) URL.revokeObjectURL(url.current);
  }, []);

  async function ouvrir() {
    if (action.current) return;
    if (url.current) {
      URL.revokeObjectURL(url.current);
      url.current = null;
      setApercu(null);
      return;
    }
    const controleur = new AbortController();
    action.current = controleur;
    setErreur('');
    setLecture(true);
    try {
      const image = await lireIllustrationNote(activiteId, controleur.signal);
      if (!controleur.signal.aborted) {
        url.current = URL.createObjectURL(image);
        setApercu(url.current);
      }
    } catch (error) {
      if (!controleur.signal.aborted) {
        setErreur(error instanceof Error ? error.message : 'L’illustration est indisponible.');
      }
    } finally {
      action.current = null;
      if (!controleur.signal.aborted) setLecture(false);
    }
  }

  return (
    <div className="mt-2 space-y-2">
      <Button type="button" variant="secondary" size="sm" onClick={() => void ouvrir()} disabled={lecture} aria-expanded={!!apercu}>
        {apercu ? 'Masquer la photo ou le croquis' : 'Voir la photo ou le croquis'}
      </Button>
      {lecture && <p role="status" className="text-sm text-text-muted">Lecture de l’illustration…</p>}
      {apercu && <img src={apercu} alt="Photo ou croquis joint à la note" className="max-h-80 max-w-full rounded-md object-contain" />}
      {erreur && <Alerte>{erreur}</Alerte>}
    </div>
  );
}
