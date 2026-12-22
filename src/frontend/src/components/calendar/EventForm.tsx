/**
 * THÉRÈSE v2 - Event Form
 *
 * Formulaire pour créer ou éditer un événement.
 * Phase 2 - Calendar
 */

import { useState, useEffect, useRef } from 'react';
import { useAbandonDeSaisie } from '../../hooks/useAbandonDeSaisie';
import { ChevronLeft, Save } from '../../lib/icones';
import { localDateKey } from '../../lib/civilDate';
import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import { useGuardedAction } from '../../hooks/useGuardedAction';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';
import { Textarea } from '../ui/Textarea';
import { useExternalActionConfirmation } from '../app/useExternalActionConfirmation';
import * as api from '../../services/api';
import { momentEnClair } from '../../lib/joursEnClair';
import { Spinner } from '../ui/Spinner';

export function EventForm() {
  const requestExternalAction = useExternalActionConfirmation();
  const {
    calendars,
    events,
    currentCalendarId,
    currentEventId,
    setIsEventFormOpen,
    setCurrentEvent,
    addEvent,
    updateEvent: updateEventInStore,
    clearDraft,
  } = useCalendarStore();

  const { currentAccountId } = useEmailStore();

  const [summary, setSummary] = useState('');
  const [description, setDescription] = useState('');
  const [location, setLocation] = useState('');
  const [startDate, setStartDate] = useState('');
  const [startTime, setStartTime] = useState('');
  const [endDate, setEndDate] = useState('');
  const [endTime, setEndTime] = useState('');
  const [allDay, setAllDay] = useState(false);
  const [attendeesInput, setAttendeesInput] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  // B-974 : état de référence de la saisie, fixé par l'effet de chargement
  // (valeurs par défaut d'un nouveau rendez-vous, ou fiche modifiée).
  const [reference, setReference] = useState<string | null>(null);

  const { execute, error: guardError, loading: guardLoading, clearError } = useGuardedAction([
    { check: currentCalendarId, message: 'Aucun agenda sélectionné. Choisis un agenda dans le menu déroulant.' },
  ]);

  const error = formError || guardError;
  const saving = guardLoading;

  const isEditing = !!currentEventId;
  // B-1005 : la liste VIVANTE (après un rechargement de période), pas celle du rendu.
  const ficheDansLaListe = () => useCalendarStore.getState().events.some((evt) => evt.id === currentEventId);
  const event = events.find((evt) => evt.id === currentEventId);
  const selectedCalendar = calendars.find((calendar) => calendar.id === currentCalendarId);
  const compteAgenda = selectedCalendar ? selectedCalendar.account_id || undefined : currentAccountId || undefined;

  // Load event data for editing.
  // B-979 : une fois par rendez-vous ouvert, pas à chaque nouvel objet de la
  // liste (même garde que #189 dans TaskForm) : une synchronisation qui
  // remplaçait `events` réécrivait la saisie en cours et sa référence.
  // B-990 : la clé suit l'identifiant ouvert, pas la présence de la fiche
  // dans `events` : changer de période rechargeait une liste sans elle, le
  // formulaire reprenait les dates du jour, puis réécrivait toute la saisie
  // au retour de la fiche.
  // B-989 : passer d'une modification à « Nouveau rendez-vous » repart d'un
  // formulaire vierge (titre, lieu, description, participants compris).
  const ficheChargeeRef = useRef<string | null>(null);
  const horairePonctuelCharge = useRef<string | null>(null);
  useEffect(() => {
    const cle = isEditing ? `evenement:${currentEventId}` : 'nouveau';
    if (ficheChargeeRef.current === cle) return;
    horairePonctuelCharge.current = null;
    const nouveauCreneau = (): [string, string, string, string] => {
      const now = new Date();
      const fin = new Date(now.getTime() + 60 * 60 * 1000);
      // La date de FIN se déduit de l'instant de fin, pas de la date du jour :
      // à 23 h 30, début + 1 h tombe le LENDEMAIN. Figer la date de fin sur
      // aujourd'hui rendait la fin antérieure au début, et la validation
      // refusait toute création entre 23 h et minuit.
      //
      // `localDateKey` plutôt que `toISOString()` : ce dernier rend la date
      // UTC alors que l'heure affichée est locale — un décalage d'un jour en
      // UTC+ (dates civiles, BUG-144).
      return [localDateKey(now), now.toTimeString().slice(0, 5), localDateKey(fin), fin.toTimeString().slice(0, 5)];
    };
    if (isEditing && !event) {
      // Fiche à modifier pas encore arrivée : créneau par défaut UNE fois,
      // sans référence (la question reste posée, fail-closed).
      const attente = `attente:${currentEventId}`;
      if (ficheChargeeRef.current === attente) return;
      ficheChargeeRef.current = attente;
      const [debutDate, debutHeure, finDate, finHeure] = nouveauCreneau();
      setStartDate(debutDate);
      setStartTime(debutHeure);
      setEndDate(finDate);
      setEndTime(finHeure);
      setReference(null);
      return;
    }
    ficheChargeeRef.current = cle;
    // B-974 : les valeurs posées ici sont aussi l'état de référence.
    let valeurs: [string, string, string, string, string, string, string, boolean, string];
    if (isEditing && event) {
      let debutDate = event.start_date || '';
      let debutHeure = '';
      let finDate = event.end_date || '';
      let finHeure = '';
      if (!event.all_day) {
        const start = new Date(event.start_datetime!);
        const end = new Date(event.end_datetime!);
        // B-901 : `toISOString()` rend la date UTC alors que l'heure est
        // locale : un rendez-vous à 00:30 s'ouvrait à la date de la veille.
        debutDate = localDateKey(start);
        debutHeure = start.toTimeString().slice(0, 5);
        finDate = localDateKey(end);
        finHeure = end.toTimeString().slice(0, 5);
        if (event.start_datetime && event.end_datetime && start.getTime() === end.getTime()) {
          horairePonctuelCharge.current = `${debutDate}T${debutHeure}`;
        }
      }
      const participants = event.attendees && event.attendees.length > 0 ? event.attendees.join(', ') : '';
      valeurs = [
        event.summary || '', event.description || '', event.location || '',
        debutDate, debutHeure, finDate, finHeure, event.all_day, participants,
      ];
    } else {
      const [debutDate, debutHeure, finDate, finHeure] = nouveauCreneau();
      valeurs = ['', '', '', debutDate, debutHeure, finDate, finHeure, false, ''];
    }
    const [titre, desc, lieu, debutDate, debutHeure, finDate, finHeure, journee, participants] = valeurs;
    // B-982 : tous les champs sont posés, heures vides comprises (toute la
    // journée) : un champ laissé tel quel faisait différer la saisie de sa
    // référence sans qu'on ait rien touché.
    setSummary(titre);
    setDescription(desc);
    setLocation(lieu);
    setAllDay(journee);
    setStartDate(debutDate);
    setStartTime(debutHeure);
    setEndDate(finDate);
    setEndTime(finHeure);
    setAttendeesInput(participants);
    setReference(JSON.stringify(valeurs));
  }, [isEditing, event, currentEventId]);

  async function handleSave() {
    // Validation formulaire (avant les guards)
    if (!summary.trim()) {
      setFormError('Ajoute un titre');
      return;
    }

    // B-998 : une fiche jamais chargée ne s'enregistre pas, ses valeurs par
    // défaut écraseraient le vrai rendez-vous.
    if (isEditing && ficheChargeeRef.current !== `evenement:${currentEventId}`) {
      setFormError('Le rendez-vous n’est pas encore chargé : réessaie dans un instant.');
      return;
    }

    if (!startDate || (!allDay && !startTime)) {
      setFormError('Définis la date et heure de début');
      return;
    }

    if (!endDate || (!allDay && !endTime)) {
      setFormError('Définis la date et heure de fin');
      return;
    }

    // Validation : la fin ne peut pas précéder le début (message explicite, BUG capov 0.20).
    // Comparaison sur l'heure MURALE (chaînes ISO triables à champs fixes) plutôt que sur
    // des timestamps locaux : juste même autour des changements d'heure (DST) — revue F3.
    const startKey = allDay ? startDate : `${startDate}T${startTime}`;
    const endKey = allDay ? endDate : `${endDate}T${endTime}`;
    // BUG-144 : en « toute la journée », début = fin est un événement d'un
    // seul jour, valide (la fin est INCLUSIVE dans l'app). Un rendez-vous
    // local importé sans durée peut aussi garder son horaire d'origine.
    const conserveHorairePonctuel = !allDay && selectedCalendar?.provider === 'local'
      && startKey === endKey && startKey === horairePonctuelCharge.current;
    const endInvalid = endKey < startKey || (!allDay && endKey === startKey && !conserveHorairePonctuel);
    if (endInvalid) {
      setFormError(
        allDay
          ? 'La date de fin ne peut pas précéder la date de début.'
          : "La date et l'heure de fin doivent être postérieures au début."
      );
      return;
    }

    setFormError(null);
    clearError();

    if (!currentCalendarId) {
      await execute(async () => undefined);
      return;
    }

    const attendees = attendeesInput
      .split(',')
      .map((e) => e.trim())
      .filter((e) => e);

    requestExternalAction({
      title: isEditing ? 'Confirmer la modification de l’événement' : 'Confirmer la création de l’événement',
      // B-573 : un agenda local enregistre les participants sans pouvoir
      // les inviter ; promettre des invitations serait faux.
      description: attendees.length === 0
        ? 'Vérifie les horaires et la destination avant d’enregistrer cet événement.'
        : !selectedCalendar || selectedCalendar.provider === 'local'
          ? 'Vérifie les horaires et les participants. Cet agenda local les enregistre mais ne peut pas leur envoyer d’invitation : préviens-les toi-même.'
          : 'Vérifie les horaires et les participants. Les invitations ne partiront qu’après ta confirmation.',
      confirmLabel: isEditing ? 'Confirmer la modification' : 'Confirmer la création',
      details: [
        { label: 'Titre', value: summary },
        { label: 'Début', value: allDay ? startDate : momentEnClair(startDate, startTime) },
        { label: 'Fin', value: allDay ? endDate : momentEnClair(endDate, endTime) },
        { label: 'Agenda', value: selectedCalendar?.summary || currentCalendarId },
        { label: 'Fournisseur', value: selectedCalendar?.provider || 'Destination locale' },
        { label: 'Compte', value: compteAgenda || 'Compte local' },
        { label: 'Participants', value: attendees.join(', ') },
        { label: 'Lieu', value: location },
        { label: 'Description', value: description },
      ],
    }, async () => {
      await execute(async () => {
        // B-998 : la modification suit l'identifiant ouvert, pas la présence
        // de la fiche dans `events` : hors de la période affichée, elle
        // manquait à la liste et l'enregistrement créait un doublon.
        if (isEditing && currentEventId) {
          // Update existing event
          const request: api.UpdateEventRequest = {
            summary,
            // Une valeur vidée doit être transmise explicitement pour être effacée.
            description: description || (event?.description ? '' : undefined),
            location: location || (event?.location ? '' : undefined),
            attendees: attendees.length > 0 || event?.attendees?.length ? attendees : undefined,
          };

          if (allDay) {
            request.start_date = startDate;
            request.end_date = endDate;
            if (selectedCalendar?.provider === 'microsoft') {
              request.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
            }
          } else if (!conserveHorairePonctuel) {
            request.start_datetime = `${startDate}T${startTime}:00`;
            request.end_datetime = `${endDate}T${endTime}:00`;
            // Fuseau réel du poste : sans lui, le backend retombe sur Europe/Paris
            // et l'heure se décale (ex: 9h30 à Toronto affichée à 3h30).
            request.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
          }

          const updated = await api.updateEvent(
            currentEventId,
            request,
            currentCalendarId,
            compteAgenda
          );
          updateEventInStore(currentEventId, updated);
          // B-1005 : hors de la période affichée, la fiche n'est pas dans la
          // liste : sa vue de détail dirait « Événement introuvable ».
          setCurrentEvent(ficheDansLaListe() ? currentEventId : null);
        } else {
          // Create new event
          const request: api.CreateEventRequest = {
            calendar_id: currentCalendarId,
            summary,
            description: description || undefined,
            location: location || undefined,
            attendees: attendees.length > 0 ? attendees : undefined,
          };

          if (allDay) {
            request.start_date = startDate;
            request.end_date = endDate;
            if (selectedCalendar?.provider === 'microsoft') {
              request.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
            }
          } else {
            request.start_datetime = `${startDate}T${startTime}:00`;
            request.end_datetime = `${endDate}T${endTime}:00`;
            // Fuseau réel du poste : sans lui, le backend retombe sur Europe/Paris
            // et l'heure se décale (ex: 9h30 à Toronto affichée à 3h30).
            request.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
          }

          const created = await api.createEvent(request, compteAgenda);
          addEvent(created);
          setCurrentEvent(created.id);
        }

        clearDraft();
        setIsEventFormOpen(false);
      });
    });
  }

  // B-872 : plus de confirm() natif (D62/D106) ; la question se pose dans le
  // formulaire. B-973, B-974 : seulement si la saisie a changé, et Échap y
  // répond au lieu de fermer la vue (useAbandonDeSaisie).
  function abandonner() {
    clearDraft();
    setIsEventFormOpen(false);
    if (isEditing && ficheDansLaListe()) {
      setCurrentEvent(currentEventId);
    } else {
      setCurrentEvent(null);
    }
  }
  const modifie =
    reference === null ||
    JSON.stringify([summary, description, location, startDate, startTime, endDate, endTime, allDay, attendeesInput]) !== reference;
  const { abandonDemande, demanderAbandon: handleCancel, continuerSaisie, racineSaisie, questionRef } = useAbandonDeSaisie({ modifie, abandonner });

  return (
    <div ref={racineSaisie} className="h-full flex flex-col">
      {/* Header */}
      <div className="px-6 py-4 border-b border-border flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="icon" onClick={handleCancel} aria-label="Retour">
            <ChevronLeft className="w-4 h-4" />
          </Button>
          <h3 className="text-lg font-semibold text-text">
            {isEditing ? "Modifier l'événement" : 'Nouveau rendez-vous'}
          </h3>
        </div>
        {abandonDemande && (
          <div ref={questionRef} className="flex flex-wrap items-center gap-2 rounded-sm border border-warning/40 bg-[var(--color-warning-tint)] px-3 py-2">
            <p role="alert" className="text-sm font-semibold text-text">Abandonner les modifications ?</p>
            <Button variant="ghost" size="md" onClick={continuerSaisie}>Continuer la saisie</Button>
            <Button variant="danger" size="md" onClick={abandonner}>Abandonner</Button>
          </div>
        )}

        <Button variant="primary" size="md" onClick={handleSave} disabled={saving}>
          {saving ? (
            <>
              <Spinner taille="bouton" className="mr-2" />
              Enregistrement...
            </>
          ) : (
            <>
              <Save className="w-4 h-4 mr-2" />
              Enregistrer
            </>
          )}
        </Button>
      </div>

      {/* Form */}
      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">
        {/* Un seul bandeau pour les deux sources : `formError` (saisie) et
            `guardError` (aucun agenda sélectionné). `FormField error` en
            rendrait un second, avec son propre `role="alert"`. */}
        {error && (
          <Alerte>{error}</Alerte>
        )}

        {/* Summary. L'astérisque de `FormField` est `aria-hidden` : c'est
            l'attribut `required` de l'`Input` qui porte l'obligation jusqu'au
            lecteur d'écran. Aucune validation native n'entre par là, il n'y a
            pas de `<form>` et l'enregistrement passe par `onClick`. */}
        <FormField label="Titre" htmlFor="eventform-titre" required>
          <Input
            id="eventform-titre"
            type="text"
            required
            value={summary}
            onChange={(e) => setSummary(e.target.value)}
            placeholder="Titre de l'événement"
          />
        </FormField>

        {/* All Day Toggle : hors `FormField`, dont le label est un bloc
            au-dessus du champ. Le libellé d'une case va à côté. */}
        <div className="flex items-center gap-3">
          <input
            type="checkbox"
            id="all-day"
            checked={allDay}
            onChange={(e) => setAllDay(e.target.checked)}
            className="w-4 h-4 rounded-sm border-border/50 bg-background/60 text-accent focus:ring-2 focus:ring-ring/50"
          />
          <label htmlFor="all-day" className="text-sm text-text cursor-pointer">
            Événement sur toute la journée
          </label>
        </div>

        {/* Start Date/Time */}
        <div className="grid grid-cols-2 max-[1023px]:grid-cols-1 gap-4">
          <FormField label="Date de début" htmlFor="eventform-date-de-debut" required>
            <Input
              id="eventform-date-de-debut"
              type="date"
              required
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </FormField>
          {!allDay && (
            <FormField label="Heure de début" htmlFor="eventform-heure-de-debut" required>
              <Input
                id="eventform-heure-de-debut"
                type="time"
                required
                value={startTime}
                onChange={(e) => setStartTime(e.target.value)}
              />
            </FormField>
          )}
        </div>

        {/* End Date/Time */}
        <div className="grid grid-cols-2 max-[1023px]:grid-cols-1 gap-4">
          <FormField label="Date de fin" htmlFor="eventform-date-de-fin" required>
            <Input
              id="eventform-date-de-fin"
              type="date"
              required
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </FormField>
          {!allDay && (
            <FormField label="Heure de fin" htmlFor="eventform-heure-de-fin" required>
              <Input
                id="eventform-heure-de-fin"
                type="time"
                required
                value={endTime}
                onChange={(e) => setEndTime(e.target.value)}
              />
            </FormField>
          )}
        </div>

        {/* Location */}
        <FormField label="Lieu ou visio" htmlFor="eventform-lieu">
          <Input
            id="eventform-lieu"
            type="text"
            value={location}
            onChange={(e) => setLocation(e.target.value)}
            placeholder="Atelier, adresse ou lien"
          />
        </FormField>

        {/* Description */}
        <FormField label="Description" htmlFor="eventform-description">
          {/* `resize-none` : sans `autoResize`, la primitive rend `resize-y`
              (`Textarea.tsx:66`) et ferait apparaître une poignée que `main`
              n'avait pas et que le design ne demande pas (revue du diff,
              point 8). */}
          <Textarea
            id="eventform-description"
            className="resize-none"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Description de l'événement"
            rows={4}
          />
        </FormField>

        {/* Attendees */}
        <FormField
          label="Participants"
          htmlFor="eventform-participants"
          description="Sépare les adresses e-mail par des virgules"
        >
          <Input
            id="eventform-participants"
            type="text"
            value={attendeesInput}
            onChange={(e) => setAttendeesInput(e.target.value)}
            placeholder="email1@example.com, email2@example.com"
          />
        </FormField>

        {/* Agenda : la destination de l'enregistrement, jusqu'ici visible dans
            la seule confirmation externe. Lecture seule et non `disabled` : un
            champ désactivé sort de la tabulation et sa valeur ne se copie pas.
            Le `?? ''` garde l'`Input` contrôlé quand aucun agenda n'est choisi. */}
        <FormField label="Agenda" htmlFor="eventform-agenda">
          <Input
            id="eventform-agenda"
            type="text"
            readOnly
            aria-readonly="true"
            value={selectedCalendar?.summary ?? ''}
          />
        </FormField>
      </div>
    </div>
  );
}
