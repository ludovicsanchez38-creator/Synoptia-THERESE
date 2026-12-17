import { MEMORY_CARDS_CATEGORY } from '../../lib/consent';

interface Props {
  title: string;
  dataCategories: string[];
  /** Ce que devient la demande en attente (affiché sous le titre). */
  explication?: string;
  erreur?: string;
  /** 0.91 (Nadia) : « Autoriser » seul quand rien ne sera renvoyé. */
  libelleConfirmer?: string;
  onCancel: () => void;
  onConfirm: () => void;
  busy?: boolean;
  testId: string;
}

/** Même demande explicite et même présentation des données dans le chat et l’Atelier. */
export function CloudConsentDialog({ title, dataCategories, explication, erreur, libelleConfirmer = 'Autoriser et envoyer', onCancel, onConfirm, busy = false, testId }: Props) {
  return (
    <div role="alertdialog" aria-label={title} className="mb-3 rounded-md border border-warning/40 bg-[var(--color-warning-tint)] p-4 text-sm text-warning [@media(max-height:700px)]:mb-2 [@media(max-height:700px)]:p-2.5 [@media(max-height:700px)]:text-xs" data-testid={testId}>
      <p className="font-semibold">{title}</p>
      {/* 0.92 (N-05, 800 x 600) : le texte entier faisait 290 px, écrasait le
          fil et poussait les cartes hors de l'écran. Sur un écran bas, il
          défile ; le titre et les boutons restent visibles. */}
      <div className="[@media(max-height:700px)]:max-h-[min(6rem,14vh)] [@media(max-height:700px)]:overflow-y-auto" data-testid={`${testId}-details`} tabIndex={-1}>
        {explication && <p className="mt-1" data-testid={`${testId}-explication`}>{explication}</p>}
        <p className="mt-1">Données transmises : {dataCategories.filter(c => c !== MEMORY_CARDS_CATEGORY).join(', ')}.</p>
      </div>
      {erreur && <p role="alert" className="mt-2 font-semibold">{erreur}</p>}
      <div className="mt-3 flex justify-end gap-2 [@media(max-height:700px)]:mt-2">
        <button type="button" onClick={onCancel} className="rounded-sm border border-border bg-surface px-3 py-2 text-sm font-semibold text-text">Annuler</button>
        <button type="button" onClick={onConfirm} disabled={busy} className="rounded-sm bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink">{busy ? 'Enregistrement de ton accord…' : libelleConfirmer}</button>
      </div>
    </div>
  );
}
