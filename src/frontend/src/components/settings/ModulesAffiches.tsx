import { MODULES_INTERFACE } from '../../lib/modulesInterface';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { Button } from '../ui/Button';

export function ModulesAffiches() {
  const modulesMasques = usePersonalisationStore((etat) => etat.modulesMasques);
  const basculerModule = usePersonalisationStore((etat) => etat.basculerModule);
  const afficherLesModules = usePersonalisationStore((etat) => etat.afficherLesModules);

  return (
    <fieldset aria-describedby="modules-affiches-description" className="min-w-0 space-y-3">
      <legend className="text-sm font-medium text-text">Modules affichés</legend>
      <p id="modules-affiches-description" className="text-xs leading-5 text-text-muted">
        Choisis tes raccourcis sur l’accueil et les suggestions de recherche. La recherche permet toujours d’ouvrir un module masqué.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="secondary" onClick={() => afficherLesModules('technico-commercial')}>
          Technico-commercial
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={() => afficherLesModules('complet')}>
          Tout afficher
        </Button>
      </div>
      <div className="grid gap-x-4 gap-y-1 rounded-md border border-border bg-surface-2 p-2 min-[540px]:grid-cols-2 min-[800px]:grid-cols-3">
        {MODULES_INTERFACE.map(({ id, label }) => (
          <label key={id} className="flex min-h-9 cursor-pointer items-center gap-2 rounded-sm px-2 text-sm text-text hover:bg-surface">
            <input
              type="checkbox"
              className="h-4 w-4 shrink-0 accent-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              checked={!modulesMasques.includes(id)}
              onChange={() => basculerModule(id)}
            />
            <span>{label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
