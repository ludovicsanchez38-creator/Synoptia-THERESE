import { useState } from 'react';
import { exporterDebat } from '../../services/api/board';
import { Button } from '../ui/Button';

export function ExportDebat({ id, compact = false }: { id: string; compact?: boolean }) {
  const [enCours, attendre] = useState(false);
  const [message, afficher] = useState('');
  const [erreur, signaler] = useState(false);
  async function exporter() {
    if (enCours) return;
    attendre(true);
    signaler(false);
    afficher('');
    try {
      const resultat = await exporterDebat(id);
      if (resultat === 'desktop_saved') afficher(compact ? 'Enregistré.' : 'Débat enregistré en Markdown.');
      if (resultat === 'browser_download_started') afficher(compact ? 'Export lancé.' : 'Téléchargement du débat lancé.');
    } catch {
      signaler(true);
    } finally {
      attendre(false);
    }
  }
  return (
    <div className={compact ? 'flex shrink-0 items-center gap-1 whitespace-nowrap text-sm' : 'flex flex-wrap items-center gap-2 text-sm'}>
      <Button variant={compact ? 'ghost' : 'secondary'} size="sm" onClick={() => void exporter()}
        className={compact ? 'h-6 px-1 aria-disabled:opacity-50' : 'aria-disabled:opacity-50'} aria-disabled={enCours}
        aria-label="Exporter en Markdown" title={compact && !message && !erreur ? 'Exporter en Markdown' : undefined}>
        {compact ? 'Exporter' : 'Exporter en Markdown'}
      </Button>
      {message && <span role="status">{message}</span>}
      {erreur && <span role="alert" className="text-error">{compact ? 'Échec.' : 'L’export a échoué. Réessaie.'}</span>}
    </div>
  );
}
