import { CpuTrait, PowerOff, Loader, Clock } from '../../lib/icones';
import { useStatusStore } from '../../stores/statusStore';
import { cn } from '../../lib/utils';

/**
 * État du MOTEUR LOCAL (le sidecar backend), pas du réseau.
 *
 * Campagne dix personas (28/08) : ce bandeau affichait « Connecté » avec une
 * icône Wifi. Une magistrate qui préparait ses interventions dans le train y a
 * lu, logiquement, qu'elle était en ligne. Le libellé et l'icône désignent
 * désormais ce qu'ils mesurent réellement.
 *
 * La détection réseau (`hooks/useOnlineStatus.ts`) existe et n'est branchée
 * nulle part : c'est un autre chantier. Ici, on se contente d'arrêter de faire
 * une promesse qu'on ne tient pas.
 */
export function ConnectionStatus() {
  const { connectionState, latency } = useStatusStore();

  const stateConfig = {
    connected: {
      icon: CpuTrait,
      color: 'text-success',
      bgColor: 'bg-success/10',
      label: 'Moteur actif',
    },
    connecting: {
      icon: Loader,
      color: 'text-warning',
      bgColor: 'bg-warning/10',
      label: 'Démarrage du moteur...',
    },
    slow: {
      icon: Clock,
      color: 'text-warning',
      bgColor: 'bg-warning/10',
      label: 'L’ordinateur est peut-être très chargé',
    },
    disconnected: {
      icon: PowerOff,
      color: 'text-text-muted',
      bgColor: 'bg-surface-elevated',
      label: 'Moteur arrêté',
    },
    error: {
      icon: PowerOff,
      color: 'text-error',
      bgColor: 'bg-error/10',
      label: 'Erreur du moteur',
    },
  };

  const config = stateConfig[connectionState];
  const Icon = config.icon;

  return (
    <div
      role="status"
      // P-113 : la latence est une mesure de développeur ; elle reste au survol.
      title={(connectionState === 'connected' || connectionState === 'slow') && latency
        ? `Temps de réponse du moteur : ${latency} ms` : undefined}
      className={cn(
        'flex items-center gap-2 px-3 py-1.5 rounded-sm text-xs',
        config.bgColor
      )}
    >
      <Icon
        aria-hidden="true"
        className={cn(
          'w-3.5 h-3.5 shrink-0',
          config.color,
          connectionState === 'connecting' && 'animate-spin'
        )}
      />
      <span className={cn(config.color, 'leading-tight')}>{config.label}</span>
    </div>
  );
}
