import { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { getEmailMessage, updateEmailPriority, type EmailAccount, type EmailMessage } from '../../services/api';
import { request } from '../../services/api/core';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';
import { EmailPriorityBadge } from './EmailPriorityBadge';

const TITRE = 'Suggestions de tri';

interface Suggestion {
  message_id: string;
  sujet: string;
  raison: string;
  priorite: 'high' | 'medium' | 'low';
  compte_envoi: { account_id: string; email: string };
}

interface BoiteDeTri {
  account_id: string;
  email: string;
  suggestions: Suggestion[];
}

interface TriMultiBoitesDialogProps {
  comptes: EmailAccount[];
  onClose: () => void;
  onOuvrir: (accountId: string, message: EmailMessage) => void;
}

export function TriMultiBoitesDialog({ comptes, onClose, onOuvrir }: TriMultiBoitesDialogProps) {
  const [selection, setSelection] = useState(() => comptes.map((compte) => compte.id));
  const [boites, setBoites] = useState<BoiteDeTri[]>([]);
  const [charge, setCharge] = useState(false);
  const [chargement, setChargement] = useState(false);
  const [validation, setValidation] = useState(false);
  const [validees, setValidees] = useState<Set<string>>(() => new Set());
  const [erreur, setErreur] = useState('');
  const controle = useRef<AbortController | null>(null);

  useEffect(() => () => controle.current?.abort(), []);

  async function afficher() {
    controle.current?.abort();
    const lecture = new AbortController();
    controle.current = lecture;
    setChargement(true);
    setErreur('');
    setCharge(false);
    setBoites([]);
    setValidees(new Set());
    const query = new URLSearchParams(selection.map((id) => ['account_id', id]));
    try {
      const resultat = await request<{ boites: BoiteDeTri[] }>(`/api/email/tri-multi-boites?${query}`, {
        signal: lecture.signal,
      });
      if (!lecture.signal.aborted) {
        setBoites(resultat.boites);
        setCharge(true);
      }
    } catch (cause) {
      if (!lecture.signal.aborted) {
        setErreur(cause instanceof Error ? cause.message : 'Lecture des boîtes indisponible.');
      }
    } finally {
      if (!lecture.signal.aborted) setChargement(false);
    }
  }

  async function valider(compteId: string, suggestion: Suggestion) {
    setValidation(true);
    setErreur('');
    try {
      await getEmailMessage(compteId, suggestion.message_id);
      await updateEmailPriority(suggestion.message_id, compteId, suggestion.priorite);
      const cle = JSON.stringify([compteId, suggestion.message_id]);
      setValidees((precedentes) => new Set([...precedentes, cle]));
    } catch (cause) {
      setErreur(cause instanceof Error ? cause.message : 'La priorité n’a pas pu être appliquée.');
    } finally {
      setValidation(false);
    }
  }

  async function ouvrirPourRepondre(suggestion: Suggestion) {
    const lecture = new AbortController();
    controle.current = lecture;
    setValidation(true);
    setErreur('');
    const compteId = suggestion.compte_envoi.account_id;
    try {
      const message = await getEmailMessage(compteId, suggestion.message_id);
      if (!lecture.signal.aborted) onOuvrir(compteId, message);
    } catch (cause) {
      if (!lecture.signal.aborted) {
        setErreur(cause instanceof Error ? cause.message : 'La réponse n’a pas pu être ouverte.');
      }
    } finally {
      if (!lecture.signal.aborted) setValidation(false);
    }
  }

  return (
    <DialogShell open onClose={onClose} ariaLabel={TITRE}
      className="mx-4 max-h-[90dvh] w-full max-w-2xl overflow-y-auto rounded-md border border-border bg-surface p-5 text-text shadow-2xl">
      <header className="mb-4 flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">{TITRE}</h2>
        <Button type="button" variant="ghost" size="icon" aria-label="Fermer les suggestions" onClick={onClose}>
          <X size={18} />
        </Button>
      </header>
      <fieldset disabled={chargement || validation} className="space-y-2">
        <legend className="mb-2 text-sm font-medium">Boîtes de réception</legend>
        {comptes.map((compte) => (
          <label key={compte.id} className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={selection.includes(compte.id)} onChange={(event) => {
              const actif = event.target.checked;
              setSelection((ids) => actif ? [...ids, compte.id] : ids.filter((id) => id !== compte.id));
              setCharge(false);
              setBoites([]);
            }} />
            {compte.email}
          </label>
        ))}
        <Button type="button" size="sm" disabled={selection.length < 2} onClick={() => void afficher()}>
          Afficher les suggestions
        </Button>
      </fieldset>
      {chargement && <p role="status" className="mt-4 text-sm">Lecture des boîtes de réception…</p>}
      {erreur && <p role="alert" className="mt-4 text-sm text-error">{erreur}</p>}
      {charge && boites.map((boite) => (
        <section key={boite.account_id} aria-label={boite.email} className="mt-4 rounded-md border border-border p-3">
          <h3 className="font-medium">{boite.email}</h3>
          {boite.suggestions.length === 0 && <p className="text-sm text-text-muted">Aucune suggestion pour cette boîte.</p>}
          <ul className="divide-y divide-border">
            {boite.suggestions.map((suggestion) => {
              const validee = validees.has(JSON.stringify([boite.account_id, suggestion.message_id]));
              return (
                <li key={suggestion.message_id} className="space-y-1 py-3 text-sm [overflow-wrap:anywhere]">
                  <p className="font-medium">{suggestion.sujet}</p>
                  <EmailPriorityBadge priority={suggestion.priorite} showText />
                  <p>{suggestion.raison}</p>
                  <p className="text-text-muted">Compte d’envoi : {suggestion.compte_envoi.email}</p>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button type="button" size="sm" disabled={validation || validee}
                      onClick={() => void valider(boite.account_id, suggestion)}>Valider la priorité</Button>
                    <Button type="button" size="sm" variant="secondary" disabled={validation}
                      onClick={() => void ouvrirPourRepondre(suggestion)}>Ouvrir pour répondre</Button>
                    {validee && <p role="status">Priorité validée.</p>}
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </DialogShell>
  );
}
