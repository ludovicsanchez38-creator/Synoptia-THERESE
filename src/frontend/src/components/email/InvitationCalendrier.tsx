import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useDemoMask } from '../../hooks/useDemoMask';
import {
  apercuInvitationICS, importerInvitationICS, listCalendars,
  type ApercuInvitationICS, type Calendar,
} from '../../services/api/calendar';
import { ApiError } from '../../services/api/core';
import { lirePieceRecue, type PieceRecue } from '../../services/api/email';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';
import { FormField } from '../ui/FormField';
import { Select } from '../ui/Select';

const TITRE = 'Invitation à un rendez-vous';

function dateDeLInvitation(valeur: string, journee: boolean): string {
  const date = new Date(journee ? valeur : `${valeur}Z`);
  return new Intl.DateTimeFormat('fr-FR', {
    timeZone: 'UTC',
    dateStyle: 'long',
    ...(journee ? {} : { timeStyle: 'short' }),
  }).format(date);
}

interface InvitationLue {
  fichier: File;
  evenement: ApercuInvitationICS;
  agendas: Calendar[];
}

export function InvitationCalendrier({ accountId, messageId, piece }: {
  accountId: string;
  messageId: string;
  piece: PieceRecue;
}) {
  const { maskText } = useDemoMask();
  const idAgenda = useId();
  const lecture = useRef<AbortController | null>(null);
  const enregistrement = useRef(false);
  const [ouvert, setOuvert] = useState(false);
  const [invitation, setInvitation] = useState<InvitationLue | null>(null);
  const [agenda, setAgenda] = useState('');
  const [erreur, setErreur] = useState('');
  const [enCours, setEnCours] = useState(false);
  const [confirmation, setConfirmation] = useState('');

  useEffect(() => () => lecture.current?.abort(), []);

  async function ouvrir() {
    if (lecture.current) return;
    const controleur = new AbortController();
    const { signal } = controleur;
    lecture.current = controleur;
    setInvitation(null);
    setErreur('');
    setConfirmation('');
    setOuvert(true);
    try {
      if (piece.size > 1_000_000) {
        setErreur('Cette invitation dépasse la limite de 1 Mo.');
        return;
      }
      const octets = await lirePieceRecue(accountId, messageId, piece, signal);
      if (signal.aborted) return;
      const fichier = new File([octets], 'invitation.ics', { type: 'text/calendar' });
      const [evenement, agendas] = await Promise.all([
        apercuInvitationICS(fichier, signal),
        listCalendars(undefined, { createDefault: false, provider: 'local' }),
      ]);
      if (signal.aborted) return;
      setInvitation({ fichier, evenement, agendas });
      setAgenda(agendas.find(candidat => candidat.primary)?.id ?? agendas[0]?.id ?? '');
    } catch (cause) {
      if (signal.aborted) return;
      setErreur(cause instanceof ApiError && cause.status === 400
        ? cause.message : 'Impossible de lire l’invitation ou les agendas locaux. Réessaie.');
    }
  }

  function fermer() {
    if (enregistrement.current) return;
    lecture.current?.abort();
    lecture.current = null;
    setOuvert(false);
  }

  async function ajouter() {
    if (!invitation || enregistrement.current || !lecture.current) return;
    const { signal } = lecture.current;
    enregistrement.current = true;
    setEnCours(true);
    setErreur('');
    try {
      const resultat = await importerInvitationICS(invitation.fichier, agenda || undefined);
      if (signal.aborted) return;
      const nom = maskText(resultat.calendar_name ?? 'Mon calendrier');
      setConfirmation(resultat.imported > 0
        ? `Rendez-vous ajouté à « ${nom} ».`
        : `Ce rendez-vous figure déjà dans « ${nom} ».`);
      enregistrement.current = false;
      fermer();
    } catch {
      if (!signal.aborted) setErreur('Impossible de confirmer l’ajout. Réessaie.');
    } finally {
      enregistrement.current = false;
      setEnCours(false);
    }
  }

  const evenement = invitation?.evenement;
  const agendas = invitation?.agendas ?? [];
  return (
    <>
      <Button type="button" size="sm" variant="secondary" onClick={() => void ouvrir()}>
        Voir l’invitation
      </Button>
      <div aria-live="polite" aria-atomic="true" className="text-sm text-text-muted empty:absolute">{confirmation}</div>
      {ouvert && createPortal(
        <DialogShell open onClose={fermer} ariaLabel={TITRE}
          className="mx-3 max-h-[90vh] w-full max-w-md space-y-4 overflow-y-auto rounded-md border border-border bg-surface p-4 text-text shadow-xl">
          <h2 className="text-lg font-semibold">{TITRE}</h2>
          {!evenement && !erreur && <p role="status" className="text-sm text-text-muted">Lecture de l’invitation…</p>}
          {evenement && (
            <div className="space-y-2 break-words">
              <p className="font-semibold">{maskText(evenement.summary)}</p>
              <p className="text-sm">
                {dateDeLInvitation(evenement.start, evenement.all_day)}
                {evenement.end !== evenement.start && (
                  <> au {dateDeLInvitation(evenement.end, evenement.all_day)}</>
                )}
                {evenement.all_day ? ' (journée entière)' : ' (heure de Paris)'}
              </p>
              {evenement.location && <p className="text-sm">{maskText(evenement.location)}</p>}
              {evenement.recurring && <p className="text-sm">Rendez-vous récurrent</p>}
              {agendas.length > 0 ? (
                <FormField label="Agenda local" htmlFor={idAgenda}>
                  <Select id={idAgenda} value={agenda} disabled={enCours}
                    options={agendas.map(candidat => ({ value: candidat.id, label: maskText(candidat.summary) }))}
                    onChange={event => setAgenda(event.currentTarget.value)}
                  />
                </FormField>
              ) : <p className="text-sm">L’ajout crée l’agenda local « Mon calendrier ».</p>}
            </div>
          )}
          {erreur && <p role="alert" className="text-sm text-warning">{erreur}</p>}
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="secondary" disabled={enCours} onClick={fermer}>
              {evenement || !erreur ? 'Annuler' : 'Fermer'}
            </Button>
            {evenement && (
              <Button type="button" disabled={enCours} onClick={() => void ajouter()}>
                {enCours ? 'Ajout en cours…' : 'Ajouter à l’agenda'}
              </Button>
            )}
          </div>
        </DialogShell>,
        document.body,
      )}
    </>
  );
}
