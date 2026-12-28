import { useState } from 'react';
import { setPreference } from '../../services/api';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';
import { TexteAccord } from './TexteAccord';

const TITRE = 'Ton accord pour les services d’IA';

/** Après synchronisation du profil, montrer le texte sans réécrire l’accord. */
export function RelireAccord({ services, onFermer }: { services: string[]; onFermer?: () => void }) {
  const [ferme, setFerme] = useState(false);
  if (ferme) return null;

  function fermer() {
    setFerme(true);
    onFermer?.();
    void setPreference('accord_messages_4_lu', true, 'onboarding').catch(() => {
      console.warn('Lecture du texte non enregistrée. Il sera proposé au prochain démarrage.');
    });
  }

  return (
    <DialogShell open isolateBackground ariaLabel={TITRE} onClose={fermer}
      className="mx-3 flex max-h-[90vh] w-full max-w-xl flex-col rounded-md border border-border bg-surface shadow-lg">
      <div className="min-h-0 overflow-y-auto p-5">
        <h2 tabIndex={-1} data-dialog-autofocus className="text-lg font-semibold">{TITRE}</h2>
        <p className="mb-4 mt-1 text-sm text-text-muted">Le texte a changé. Tes choix restent les mêmes.</p>
        <TexteAccord services={services} />
      </div>
      <div className="flex justify-end border-t border-border px-5 py-3">
        <Button type="button" onClick={fermer}>Fermer</Button>
      </div>
    </DialogShell>
  );
}
