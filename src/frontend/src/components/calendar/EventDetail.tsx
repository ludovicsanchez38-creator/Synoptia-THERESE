/**
 * THÉRÈSE v2 - Event Detail
 *
 * Vue détaillée d'un événement calendrier.
 * Phase 2 - Calendar
 */

import { useEffect, useState } from 'react';
import {
  AlertCircle,
  ChevronLeft,
  Edit,
  Trash2,
  MapPin,
  Clock,
  Users,
  Repeat,
  } from '../../lib/icones';
import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import { useStatusStore } from '../../stores/statusStore';
import { Button } from '../ui/Button';
import { Etiquette } from '../ui/Etiquette';
import * as api from '../../services/api';
import { Spinner } from '../ui/Spinner';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { isPastCalendarEvent, localDateKey, parseLocalDateKey } from '../../lib/civilDate';

const FORMAT_DATE: Intl.DateTimeFormatOptions = {
  weekday: 'long', day: 'numeric', month: 'long', year: 'numeric',
};
const FORMAT_HEURE: Intl.DateTimeFormatOptions = { hour: '2-digit', minute: '2-digit' };

export function EventDetail() {
  const { calendars, events, currentEventId, setCurrentEvent, setIsEventFormOpen, removeEvent } =
    useCalendarStore();
  const { currentAccountId } = useEmailStore();

  const [deleting, setDeleting] = useState(false);
  // D62 : plus de confirm() natif (non garanti sous Tauri, hors charte) ; une
  // confirmation en ligne, fail-closed, comme le fichier joint de ProjectModal.
  const [suppressionDemandee, setSuppressionDemandee] = useState(false);

  const event = events.find((evt) => evt.id === currentEventId);

  // Changer de rendez-vous abandonne la question en cours ; Échap ne ferme
  // que la confirmation.
  useEffect(() => { setSuppressionDemandee(false); }, [currentEventId]);
  useEffect(() => {
    if (!suppressionDemandee) return;
    return pushEscapeHandler(() => setSuppressionDemandee(false));
  }, [suppressionDemandee]);

  function handleDelete() {
    if (!event) return;
    setSuppressionDemandee(true);
  }

  async function confirmerLaSuppression() {
    if (!event) return;
    setSuppressionDemandee(false);
    setDeleting(true);

    try {
      const calendrier = calendars.find((cal) => cal.id === event.calendar_id);
      const compteAgenda = calendrier ? calendrier.account_id || undefined : currentAccountId || undefined;
      await api.deleteEvent(event.id, event.calendar_id, compteAgenda);
      removeEvent(event.id);
      setCurrentEvent(null);
    } catch (err) {
      console.error('Failed to delete event:', err);
      useStatusStore.getState().addNotification({ type: 'error', title: 'Suppression impossible', message: 'Échec de la suppression du rendez-vous.' });
    } finally {
      setDeleting(false);
    }
  }

  function handleEdit() {
    setIsEventFormOpen(true);
  }

  if (!event) {
    return (
      <div className="flex items-center justify-center h-full">
        <p className="text-text-muted">Événement introuvable</p>
      </div>
    );
  }

  const startDate = event.all_day && event.start_date
    ? parseLocalDateKey(event.start_date)
    : new Date(event.start_datetime!);
  const endDate = event.all_day && event.end_date
    ? parseLocalDateKey(event.end_date)
    : new Date(event.end_datetime!);
  const finRenseignee = event.all_day ? event.end_date : event.end_datetime;
  const plusieursJours = finRenseignee && Number.isFinite(endDate.getTime())
    && localDateKey(startDate) !== localDateKey(endDate);
  const jourDebut = startDate.toLocaleDateString('fr-FR', FORMAT_DATE);
  const heureDebut = event.all_day ? '' : startDate.toLocaleTimeString('fr-FR', FORMAT_HEURE);
  const heureFin = event.all_day ? '' : endDate.toLocaleTimeString('fr-FR', FORMAT_HEURE);

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="px-6 py-4 border-b border-border">
        <div className="flex items-center justify-between mb-4">
          <Button variant="ghost" size="icon" onClick={() => setCurrentEvent(null)} aria-label="Retour">
            <ChevronLeft className="w-4 h-4" />
          </Button>

          <div className="flex items-center gap-2">
            <Button variant="ghost" size="icon" onClick={handleEdit} disabled={!!event.recurring_event_id} aria-label="Modifier l’événement">
              <Edit className="w-4 h-4" />
            </Button>
            <Button variant="ghost" size="icon" onClick={handleDelete} disabled={deleting || !!event.recurring_event_id} aria-label="Supprimer l’événement">
              {deleting ? (
                <Spinner taille="bouton" />
              ) : (
                <Trash2 className="w-4 h-4" />
              )}
            </Button>
          </div>
        </div>

        {suppressionDemandee && (
          <div className="mb-4 flex items-center gap-2 rounded-md border border-error/20 bg-[var(--color-error-tint)] px-3 py-3">
            <AlertCircle className="w-4 h-4 text-error shrink-0" />
            <div className="flex-1">
              <p className="text-sm font-medium text-error">Supprimer « {event.summary} » ?</p>
              <p className="text-xs text-error">Cette action est irréversible.</p>
            </div>
            <div className="flex gap-2">
              <Button variant="ghost" size="md" onClick={() => setSuppressionDemandee(false)}>Conserver le rendez-vous</Button>
              <Button variant="danger" size="md" onClick={confirmerLaSuppression} disabled={deleting}>Supprimer définitivement</Button>
            </div>
          </div>
        )}

        <h3 className="text-xl font-semibold text-text mb-2">{event.summary}</h3>
        {event.recurring_event_id && <p className="text-sm text-text-muted mb-3">Occurrence d’une série récurrente. La modification et la suppression d’une occurrence ne sont pas encore proposées ici.</p>}
        {/* P-117 (Claire, cycle 13) : la note d'après séance ne se trouvait que
            par l'Accueil. La coque ouvre le parcours sur cette séance ;
            l'événement voyage avec la demande (une séance passée n'est pas
            dans la liste que charge la préparation). */}
        <Button
          variant="secondary"
          size="md"
          className="mb-3"
          onClick={() => window.dispatchEvent(new CustomEvent('therese:preparer-seance', { detail: { evenement: event } }))}
        >
          {isPastCalendarEvent(event) ? 'Compte rendu de la séance' : 'Préparer la séance'}
        </Button>

        {/* Status : sans la garde, tout rendez-vous confirmé sortait « Annulé ». */}
        {event.status !== 'confirmed' && (
          <Etiquette ton={event.status === 'tentative' ? 'attention' : 'erreur'}>
            {event.status === 'tentative' ? 'Provisoire' : 'Annulé'}
          </Etiquette>
        )}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">
        {/* Date & Time */}
        <div className="flex items-start gap-3">
          <Clock aria-hidden="true" className="w-[18px] h-[18px] text-accent mt-0.5 shrink-0" />
          <div>
            <p className="text-sm font-medium text-text">
              {plusieursJours && heureDebut ? `${jourDebut} à ${heureDebut}` : jourDebut}
            </p>
            {plusieursJours && (
              <p className="text-sm text-text-muted mt-1">
                Fin le {endDate.toLocaleDateString('fr-FR', FORMAT_DATE)}{heureFin && ` à ${heureFin}`}
              </p>
            )}
            {!event.all_day && !plusieursJours && (
              <p className="text-sm text-text-muted mt-1">
                {heureDebut} - {heureFin}
              </p>
            )}
            {event.all_day && <p className="text-sm text-text-muted mt-1">Toute la journée</p>}
          </div>
        </div>

        {/* Location */}
        {event.location && (
          <div className="flex items-start gap-3">
            <MapPin aria-hidden="true" className="w-[18px] h-[18px] text-accent mt-0.5 shrink-0" />
            <p className="text-sm text-text">{event.location}</p>
          </div>
        )}

        {/* Attendees */}
        {event.attendees && event.attendees.length > 0 && (
          <div className="flex items-start gap-3">
            <Users aria-hidden="true" className="w-[18px] h-[18px] text-accent mt-0.5 shrink-0" />
            <div className="flex-1">
              <p className="text-sm font-medium text-text mb-2">
                {event.attendees.length} participant{event.attendees.length > 1 ? 's' : ''}
              </p>
              <div className="space-y-1">
                {event.attendees.map((email) => (
                  <p key={email} className="text-sm text-text-muted">
                    {email}
                  </p>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Recurrence */}
        {event.recurrence && event.recurrence.length > 0 && (
          <div className="flex items-start gap-3">
            <Repeat aria-hidden="true" className="w-[18px] h-[18px] text-accent mt-0.5 shrink-0" />
            <div>
              <p className="text-sm font-medium text-text mb-1">Événement récurrent</p>
              {event.recurrence.map((rule, i) => (
                <p key={i} className="text-sm text-text-muted font-mono">
                  {rule}
                </p>
              ))}
            </div>
          </div>
        )}

        {/* Description */}
        {event.description && (
          <div>
            <h4 className="text-sm font-medium text-text mb-2">Description</h4>
            <p className="text-sm text-text-muted whitespace-pre-wrap">{event.description}</p>
          </div>
        )}
      </div>
    </div>
  );
}
