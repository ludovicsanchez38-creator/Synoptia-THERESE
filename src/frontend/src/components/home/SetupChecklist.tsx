/**
 * THERESE v2 - SetupChecklist : mise en route guidee qui se retire.
 * N'affiche que les etapes NON faites ; se masque entierement quand tout est branche.
 */
import { Calendar, Mail, FileSignature, KeyRound, ArrowRight, AlertCircle } from '../../lib/icones';
import type { SetupStatus } from '../../services/api/dashboard';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';

export function SetupChecklist({ status, niveau = 'h2' }: { status: SetupStatus; niveau?: 'h2' | 'h3' }) {
  // Lot 2 DA : monté dans la carte du brief, qui porte déjà le h2.
  const Titre = niveau;
  const modulesMasques = usePersonalisationStore((etat) => etat.modulesMasques);
  // Une vérification qui a échoué ne dit RIEN de l'état réel : la présenter
  // comme « à faire » enverrait l'utilisateur reconfigurer un service qui
  // marche. On l'écarte de la liste, et on le dit.
  const invérifiables = new Set(status.indisponibles ?? []);
  const steps = [
    {
      // US-012 : sans clé LLM, le premier message du chat échoue - cette
      // étape passe en tête (Ollama local reste l'alternative sans clé).
      done: status.has_llm_key,
      cle: 'cle_ia',
      label: 'Configurer une clé IA (ou Ollama)',
      icon: KeyRound,
      // B-1363 : sans onglet, Paramètres s'ouvrait sur le Profil.
      action: () => usePanelStore.getState().openSettings('ai'),
    },
    {
      done: status.has_calendar || modulesMasques.includes('calendar'),
      cle: 'calendrier',
      label: 'Connecter ton agenda',
      icon: Calendar,
      action: () => useNavigationStore.getState().setView('calendar'),
    },
    {
      done: status.has_email || modulesMasques.includes('email'),
      cle: 'email',
      label: 'Connecter ta messagerie',
      icon: Mail,
      action: () => useNavigationStore.getState().setView('email'),
    },
    {
      done: status.billing_complete || modulesMasques.includes('billing'),
      cle: 'facturation',
      label: 'Compléter le profil de facturation',
      icon: FileSignature,
      // B-1346 : la facturation est en bas du profil ; on y mène directement.
      action: () => usePanelStore.getState().openSettings('profile', 'facturation'),
    },
  ].filter((s) => !s.done && !invérifiables.has(s.cle));

  if (steps.length === 0 && invérifiables.size === 0) return null;

  return (
    <section className="rounded-md border border-border bg-surface-2 p-4">
      <Titre className="text-sm font-semibold text-text mb-3">Mise en route</Titre>
      {invérifiables.size > 0 && (
        <p className="mb-3 flex items-start gap-2 rounded-md border border-warning/30 bg-[var(--color-warning-tint)] px-3 py-2 text-xs leading-5 text-warning">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            Une partie de ta configuration n’a pas pu être vérifiée pour l’instant.
            Rien n’est perdu : réessaie dans un moment.
          </span>
        </p>
      )}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
        {steps.map(({ label, icon: Icon, action }) => (
          <button
            key={label}
            type="button"
            onClick={action}
            className="flex items-center gap-2.5 p-2.5 rounded-md border border-border bg-surface hover:border-[color-mix(in_srgb,var(--color-accent)_40%,var(--color-border))] transition-colors text-left"
          >
            <Icon className="w-4 h-4 text-accent shrink-0" />
            <span className="text-sm text-text leading-tight flex-1">{label}</span>
            <ArrowRight className="w-3.5 h-3.5 text-text-muted shrink-0" />
          </button>
        ))}
      </div>
    </section>
  );
}
