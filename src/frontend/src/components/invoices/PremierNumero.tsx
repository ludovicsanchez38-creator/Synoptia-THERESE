import { useState } from 'react';
import { choisirPremierNumero } from '../../services/api';
import { useBillingProfileStore } from '../../stores/billingProfileStore';
import { useExternalActionConfirmation } from '../app/useExternalActionConfirmation';
import { Button } from '../ui/Button';
import { FormField } from '../ui/FormField';

export function PremierNumero() {
  const serie = useBillingProfileStore((s) => s.numerotation);
  const relire = useBillingProfileStore((s) => s.refresh);
  const confirmer = useExternalActionConfirmation();
  const [choix, saisir] = useState<{ annee: number; valeur: string }>();
  if (!serie?.premiere_emission) return null;
  if (!serie.choix_possible) {
    return <p role="status" className="basis-full text-sm text-text-muted">Première facture prévue en {serie.annee} · {serie.prochain}</p>;
  }

  const saisie = choix?.annee === serie.annee ? choix.valeur : '';
  const rang = Number(saisie);
  const valide = /^\d{1,9}$/.test(saisie) && rang > 0;
  const numero = 'FACT-' + serie.annee + '-' + String(rang).padStart(3, '0');
  return (
    <details className="basis-full text-sm text-text-muted">
      <summary className="w-fit cursor-pointer font-medium text-text hover:underline">Premier numéro de facture</summary>
      <p className="mt-2">
        Numéro prévu par défaut · {serie.prochain}. Pour continuer une série, indique le numéro suivant, par exemple 42 après la facture 41.
      </p>
      <form className="mt-2 flex flex-wrap items-end gap-3" onSubmit={(e) => {
        e.preventDefault();
        if (!valide) return;
        confirmer({
          title: 'Confirmer le premier numéro de facture',
          description: `Choix définitif pour ${serie.annee}. Aucune facture ne sera émise. Les devis gardent leur propre série.`,
          details: [
            { label: 'Première facture', value: numero },
            { label: 'Facture ou avoir suivant', value: 'FACT-' + serie.annee + '-' + String(rang + 1).padStart(3, '0') },
          ],
          confirmLabel: 'Confirmer ce numéro',
        }, async () => {
          try {
            await choisirPremierNumero({ annee: serie.annee, rang });
          } finally {
            await relire();
          }
        });
      }}>
        <FormField label="Numéro de départ" htmlFor="premier-numero-facture"
          error={saisie && !valide ? 'Entre un entier positif de 1 à 9 chiffres.' : undefined}>
          <input id="premier-numero-facture" type="text" inputMode="numeric" value={saisie}
            className="w-36 rounded-md border border-border bg-bg px-3 py-2 text-text tabular-nums"
            onChange={(e) => saisir({ annee: serie.annee, valeur: e.target.value.trim() })} />
        </FormField>
        <Button type="submit" variant="secondary" disabled={!valide}>Vérifier le numéro</Button>
      </form>
    </details>
  );
}
