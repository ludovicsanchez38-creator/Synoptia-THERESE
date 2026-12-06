import { useEffect, useRef, useState } from 'react';
import { FileDown } from '../../lib/icones';
import { exporterMessage } from '../../services/api/email';
import { Button } from '../ui/Button';

export function ExporterMessage({ accountId, messageId }: { accountId: string; messageId: string }) {
  const requete = useRef<AbortController | null>(null);
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState(false);
  const [confirmation, setConfirmation] = useState<'enregistre' | 'telechargement' | null>(null);

  useEffect(() => () => requete.current?.abort(), []);

  async function exporter() {
    if (requete.current) return;
    const controleur = new AbortController();
    requete.current = controleur;
    setEnCours(true);
    setErreur(false);
    setConfirmation(null);
    try {
      const resultat = await exporterMessage(accountId, messageId, controleur.signal);
      if (resultat !== 'annule' && !controleur.signal.aborted) setConfirmation(resultat);
    } catch {
      if (!controleur.signal.aborted) setErreur(true);
    } finally {
      if (!controleur.signal.aborted) {
        requete.current = null;
        setEnCours(false);
      }
    }
  }

  return (
    <div className="mt-3">
      <Button
        type="button"
        variant="secondary"
        size="sm"
        className="gap-2 aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
        aria-disabled={enCours || undefined}
        onClick={() => void exporter()}
      >
        <FileDown className="h-4 w-4" aria-hidden="true" />
        Exporter le message
      </Button>
      {enCours && <p role="status" className="mt-2 text-sm text-text-muted">Préparation du message et de ses pièces jointes…</p>}
      {erreur && <p role="alert" className="mt-2 text-sm text-warning">Impossible d’exporter une copie complète du message. Réessaie.</p>}
      {confirmation && (
        <p role="status" className="mt-2 text-sm text-text-muted">
          {confirmation === 'enregistre' ? 'Archive enregistrée.' : 'Téléchargement de l’archive lancé.'}
          {' '}Extrais le ZIP puis ouvre message.html dans le dossier daté.
        </p>
      )}
    </div>
  );
}
