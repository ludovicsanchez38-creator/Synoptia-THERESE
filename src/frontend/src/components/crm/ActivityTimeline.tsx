/**
 * THÉRÈSE v2 - Activity Timeline (CRM Phase 5)
 *
 * Timeline des activités d'un contact.
 */

import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { Mail, Phone, Users, FileText, TrendingUp, ArrowRight } from '../../lib/icones';
import { listActivities, type ActivityResponse } from '../../services/api';
import { presenterActivite } from '../../lib/activitesCrm';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { EtatVide } from '../ui/EtatVide';
import { useDemoMask } from '../../hooks';
import { Squelette } from '../ui/Squelette';
import { IllustrationNoteCrm } from './IllustrationNoteCrm';

interface ActivityTimelineProps {
  contactId: string;
  /** P-120 : colonne étroite (fiche de Retrouver), la date passe sous le titre. */
  compacte?: boolean;
}

const ACTIVITY_ICONS = {
  email: Mail,
  call: Phone,
  meeting: Users,
  note: FileText,
  stage_change: ArrowRight,
  score_change: TrendingUp,
};

const ACTIVITY_COLORS = {
  email: 'text-agent-blue',
  call: 'text-agent-green',
  meeting: 'text-agent-purple',
  note: 'text-warning',
  stage_change: 'text-agent-cyan',
  score_change: 'text-agent-magenta',
};
const jourDeLaNote = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeZone: 'UTC' });

// B-566 puis B-1353 : `extra_data` (JSON brut), « Score: » et « Raison: »
// ne s'affichent jamais ; `presenterActivite` en fait des phrases.

export function ActivityTimeline({ contactId, compacte = false }: ActivityTimelineProps) {
  const [activities, setActivities] = useState<ActivityResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [erreurActivites, setErreurActivites] = useState(false);
  // B-1414 : une note de séance porte des noms ; en démonstration, masqués.
  const { enabled: modeDemo, maskText } = useDemoMask();

  useEffect(() => {
    loadActivities();
  }, [contactId]);

  const loadActivities = async () => {
    try {
      setLoading(true);
      const data = await listActivities({ contact_id: contactId, limit: 50 });
      setActivities(data);
      setErreurActivites(false);
    } catch (error) {
      console.error('Failed to load activities:', error);
      setErreurActivites(true);
    } finally {
      setLoading(false);
    }
  };

  const formatDate = (dateStr: string) => {
    const date = new Date(dateStr);
    const now = new Date();
    const diffMs = now.getTime() - date.getTime();
    const diffMins = Math.floor(diffMs / 60000);
    const diffHours = Math.floor(diffMs / 3600000);
    const diffDays = Math.floor(diffMs / 86400000);

    if (diffMins < 1) return 'À l\'instant';
    if (diffMins < 60) return `Il y a ${diffMins}min`;
    if (diffHours < 24) return `Il y a ${diffHours}h`;
    if (diffDays < 7) return `Il y a ${diffDays}j`;

    return date.toLocaleDateString('fr-FR', {
      day: 'numeric',
      month: 'short',
      year: date.getFullYear() !== now.getFullYear() ? 'numeric' : undefined,
    });
  };

  if (loading) {
    return <Squelette lignes={3} />;
  }

  if (erreurActivites) {
    return (
      <Alerte
        titre="Activités indisponibles"
        action={<Button type="button" variant="secondary" size="sm" onClick={() => void loadActivities()}>Réessayer</Button>}
      >
        Les activités de ce contact n’ont pas pu être lues.
      </Alerte>
    );
  }

  if (activities.length === 0) {
    return <EtatVide titre="Aucune activité pour ce contact" />;
  }

  return (
    <div className="space-y-4">
      {activities.map((activity, index) => {
        const Icon = ACTIVITY_ICONS[activity.type as keyof typeof ACTIVITY_ICONS] || FileText;
        const color = ACTIVITY_COLORS[activity.type as keyof typeof ACTIVITY_COLORS] || 'text-text-muted';
        // Une trace retirée par son auteur reste lisible, mais elle ne doit
        // pas se lire comme un fait courant.
        const annulee = activity.statut === 'annulee';
        const presentee = presenterActivite(activity);
        const titre = maskText(presentee.titre);
        const description = presentee.description ? maskText(presentee.description) : presentee.description;

        return (
          <motion.div
            key={activity.id}
            initial={{ opacity: 0, x: -20 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: index * 0.05 }}
            className={compacte ? 'flex gap-2' : 'flex gap-4'}
          >
            {/* Timeline line */}
            <div className="relative flex flex-col items-center">
              <div className={`${color} bg-surface rounded-full p-2`}>
                <Icon className="w-4 h-4" />
              </div>
              {index < activities.length - 1 && (
                <div className="w-0.5 h-full bg-surface mt-2"></div>
              )}
            </div>

            {/* Content */}
            <div className={compacte ? 'min-w-0 flex-1 pb-3' : 'flex-1 pb-6'}>
              <div className={compacte ? 'bg-surface rounded-md p-3' : 'bg-surface rounded-md p-4'}>
                <div className={compacte ? 'mb-1 flex flex-col' : 'flex items-start justify-between mb-2'}>
                  <h4
                    className={`font-medium text-text-primary${annulee ? ' line-through opacity-60' : ''}`}
                  >
                    {titre}
                  </h4>
                  <span className={compacte ? 'text-xs text-text-muted' : 'text-xs text-text-muted whitespace-nowrap ml-2'}>
                    {activity.date_metier
                      ? <time dateTime={activity.date_metier}>{jourDeLaNote.format(new Date(activity.date_metier))}</time>
                      : formatDate(activity.created_at)}
                  </span>
                </div>

                {/* Un texte barré ne se lit pas au lecteur d'écran : le mot
                    doit être écrit. */}
                {annulee && (
                  <p className="mb-2 text-xs font-medium text-text-muted">
                    Note annulée par son auteur
                  </p>
                )}

                {description && (
                  <p className={`whitespace-pre-wrap break-words text-sm text-text-muted${annulee ? ' line-through opacity-60' : ''}`}>
                    {description}
                  </p>
                )}
                {!!activity.prochaines_etapes?.length && (
                  <div className={`mt-2 text-sm text-text-muted${annulee ? ' line-through opacity-60' : ''}`}>
                    <p className="font-semibold">Prochaines étapes</p>
                    <ul className="ml-4 list-disc break-words">
                      {activity.prochaines_etapes.map((etape, position) => (
                        <li key={position}>{maskText(etape)}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {activity.avec_illustration && !modeDemo && <IllustrationNoteCrm activiteId={activity.id} />}
              </div>
            </div>
          </motion.div>
        );
      })}
    </div>
  );
}
