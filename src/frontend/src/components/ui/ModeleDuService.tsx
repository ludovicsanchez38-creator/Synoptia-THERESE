/**
 * THÉRÈSE 0.90, lot 4 : le modèle utilisé s'affiche à côté de chaque bouton
 * qui appelle l'IA (le Mail d'abord : « Générer un brouillon de réponse »).
 *
 * Ces boutons passent par le service principal (Paramètres > Service d'IA) :
 * le libellé est lu dans sa configuration (lib/modeleDuService.ts), gardée trente secondes et relue dès
 * que les Paramètres la changent. Sans lecture possible, rien n'est affiché
 * plutôt qu'un nom deviné.
 */
import { useModeleDuService } from '../../lib/modeleDuService';
import { cn } from '../../lib/utils';

/** « avec Mistral · mistral-large-3 », à côté du bouton ; `id` pour `aria-describedby`. */
export function ModeleDuService({ id, className }: { id?: string; className?: string }) {
  const libelle = useModeleDuService();
  if (!libelle) return null;
  return (
    <span id={id} data-modele-du-service="" className={cn('text-xs text-text-muted', className)}>
      avec {libelle}
    </span>
  );
}
