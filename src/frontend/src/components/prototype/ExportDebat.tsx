import { useState } from 'react';
import { exporterDebat } from '../../services/api/board';
import { Button } from '../ui/Button';

export function ExportDebat({ id }: { id: string }) {
  const [enCours, attendre] = useState(false);
  const [message, afficher] = useState('');
  const [erreur, signaler] = useState(false);
  async function exporter() {
    attendre(true);
    signaler(false);
    afficher('');
    try {
      const resultat = await exporterDebat(id);
      if (resultat === 'desktop_saved') afficher('Débat enregistré en Markdown.');
      if (resultat === 'browser_download_started') afficher('Téléchargement du débat lancé.');
    } catch {
      signaler(true);
    } finally {
      attendre(false);
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <Button variant="secondary" size="sm" onClick={() => void exporter()} disabled={enCours}>Exporter en Markdown</Button>
      {message && <span role="status">{message}</span>}
      {erreur && <span role="alert" className="text-error">L’export a échoué. Réessaie.</span>}
    </div>
  );
}
