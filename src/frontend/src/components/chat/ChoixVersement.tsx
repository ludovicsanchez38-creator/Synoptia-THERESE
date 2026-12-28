/** Les valeurs et le reste sont calculés par le moteur sur la facture de cette carte. */
export interface VersementPropose {
  id: string;
  montant: string;
  date: string;
  extrait: string;
  reste: string;
}

export function ChoixVersement({ groupe, facture, avant, options, selection, choisir, occupe }: {
  groupe: string;
  facture: string;
  avant: string;
  options: VersementPropose[];
  selection?: VersementPropose;
  choisir: (id: string) => void;
  occupe: boolean;
}) {
  return (
    <>
      <p id={`facture-${groupe}`} className="mb-2 text-sm text-text [overflow-wrap:anywhere]">
        {facture}<span className="block whitespace-pre-line text-xs text-text-muted tabular-nums">{avant}</span>
      </p>
      <fieldset aria-describedby={`facture-${groupe}`} disabled={occupe} className="min-w-0 space-y-2 text-sm text-text">
        <legend className="font-semibold">Quel montant as-tu reçu ?</legend>
        {options.map(option => (
          <label key={option.id} className={`flex cursor-pointer items-start gap-2 rounded-md border p-2 focus-within:ring-2 focus-within:ring-ring ${
            option === selection ? 'border-accent-cyan bg-accent-tint' : 'border-border'
          }`}>
            <input type="radio" name={groupe} className="mt-1 shrink-0" checked={option === selection}
              onChange={() => choisir(option.id)} />
            <span className="[overflow-wrap:anywhere]">
              <strong className="tabular-nums">{option.montant}</strong> le {option.date}
              <span className="block text-text-muted">« {option.extrait} »</span>
            </span>
          </label>
        ))}
      </fieldset>
    </>
  );
}

export function BilanVersement({ id, selection }: { id: string; selection?: VersementPropose }) {
  return (
    <output id={id} aria-live="polite" aria-atomic="true" className="w-full text-sm text-text tabular-nums">
      {selection
        ? <>Après le versement de {selection.montant} le {selection.date}, il restera <strong>{selection.reste}</strong> à payer.</>
        : 'Vérifie ton relevé. Si aucun versement ne correspond, annule.'}
    </output>
  );
}
