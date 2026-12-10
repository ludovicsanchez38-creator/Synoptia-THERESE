import { useState } from 'react';
import { Button } from '../ui/Button';

export function CopierDiagnosticMicrosoft({ message }: { message: string }) {
  const [retour, setRetour] = useState('');
  if (!message.startsWith('Code Microsoft ')) return null;

  async function copier() {
    try {
      await navigator.clipboard.writeText(message);
      setRetour('Diagnostic copié.');
    } catch {
      setRetour('Impossible de copier automatiquement. Tu peux sélectionner le texte du diagnostic.');
    }
  }

  return (
    <div className="space-y-1">
      <Button type="button" variant="secondary" size="sm" onClick={() => void copier()}>
        Copier le diagnostic
      </Button>
      {retour && <p role="status" className="text-sm text-text-muted">{retour}</p>}
    </div>
  );
}
