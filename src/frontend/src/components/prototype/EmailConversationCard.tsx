import { useEffect, useRef, useState, type ReactNode } from 'react';
import { BoutonOuvrirLaVue } from './BoutonOuvrirLaVue';
import {
  AlertCircle,
  CheckCircle2,
  ChevronRight,
  Inbox,
  Mail,
  RefreshCw,
  Save,
  ShieldCheck,
  Sparkles,
} from '../../lib/icones';
import type { EmailMessage, SendEmailRequest } from '../../services/api/email';
import {
  emailSenderLabel,
  formatEmailDate,
  selectInboxMessages,
} from './emailReadModels';
import type {
  EmailInboxData,
  EmailLength,
  EmailTone,
} from './usePrototypeEmailData';
import type { ReadResource } from './usePrototypeReadData';
import { Spinner } from '../ui/Spinner';
import { PiecesRecues } from '../email/PiecesRecues';
import { EmailReplyIntent } from '../email/EmailReplyIntent';

function EmailStateShell({ children }: { children: ReactNode }) {
  return <div className="flex min-h-44 items-center justify-center px-5 py-8">{children}</div>;
}

function priorityLabel(message: EmailMessage): string | null {
  if (message.priority === 'high') return 'Prioritaire';
  if (message.priority === 'medium') return 'À examiner';
  return null;
}

export function EmailInboxCard({
  resource,
  onRetry,
  onOpenMessage,
  onOpenClassic,
}: {
  resource: ReadResource<EmailInboxData>;
  onRetry: () => void;
  onOpenMessage: (messageId: string) => void;
  onOpenClassic: () => void;
}) {
  const visibleMessages = resource.status === 'ready'
    ? selectInboxMessages(resource.data.messages, 6)
    : [];
  const unreadCount = resource.status === 'ready'
    ? resource.data.messages.filter((message) => !message.is_read && !message.is_draft).length
    : 0;

  return (
    <section
      aria-labelledby="email-inbox-title"
      className="overflow-hidden rounded-md border border-border bg-surface shadow-[0_12px_28px_-22px_rgba(16,28,54,0.45)]"
      data-testid="email-inbox-card"
    >
      <div className="flex items-center justify-between border-b border-border px-4 py-3">
        <div className="flex items-center gap-2.5">
          <span className="grid h-8 w-8 place-items-center rounded-md border border-text bg-domaine-prospects-tint text-domaine-prospects">
            <Mail className="h-4 w-4" />
          </span>
          <div>
            <h2 id="email-inbox-title" className="text-base font-semibold text-text">Messages reçus</h2>
            <div className="text-xs text-text-muted">
              {resource.status === 'ready' && resource.data.currentAccount
                ? `${unreadCount} non lu${unreadCount > 1 ? 's' : ''}${resource.data.listeIncomplete ? ' parmi les 30 plus récents' : ''} · ${resource.data.currentAccount.email}`
                : resource.status === 'loading'
                  ? 'Chargement…'
                  : resource.status === 'error'
                    ? 'Messagerie indisponible'
                    // B-810 : sans compte, ne pas promettre une boîte connectée.
                    : 'Aucune messagerie branchée'}
            </div>
          </div>
        </div>
        <BoutonOuvrirLaVue vue="email" onOuvrir={onOpenClassic} />
      </div>

      {resource.status === 'loading' ? (
        <EmailStateShell>
          <div className="flex items-center gap-2 text-sm text-text-muted" role="status">
            <Spinner taille="bouton" className="text-domaine-prospects" />
            Je consulte tes messages…
          </div>
        </EmailStateShell>
      ) : resource.status === 'error' ? (
        <EmailStateShell>
          <div className="max-w-sm text-center" data-testid="email-inbox-error">
            <AlertCircle className="mx-auto h-5 w-5 text-warning" />
            <p className="mt-2 text-sm font-semibold text-text">Boîte email indisponible</p>
            <p className="mt-1 text-xs leading-5 text-text-muted">{resource.error}</p>
            <div className="mt-4 flex justify-center gap-2">
              {/* Un seul « Ouvrir Email » : celui de l'en-tête. Même choix que
                  l'agenda, deux contrôles au même nom ne disent pas lequel. */}
              <button
                type="button"
                onClick={onRetry}
                className="inline-flex items-center gap-1.5 rounded-md border border-accent-fill bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Réessayer
              </button>
            </div>
          </div>
        </EmailStateShell>
      ) : !resource.data.currentAccount ? (
        <EmailStateShell>
          <div className="text-center" data-testid="email-no-account">
            <Inbox className="mx-auto h-6 w-6 text-text-muted" />
            <p className="mt-2 text-sm font-semibold text-text">Aucun compte email connecté</p>
            <p className="mt-1 text-xs text-text-muted">Configure Gmail ou IMAP dans la vue Mail complète.</p>
            <BoutonOuvrirLaVue vue="email" onOuvrir={onOpenClassic} />
          </div>
        </EmailStateShell>
      ) : visibleMessages.length === 0 ? (
        <EmailStateShell>
          <div className="text-center" data-testid="email-inbox-empty">
            <CheckCircle2 className="mx-auto h-6 w-6 text-success" />
            <p className="mt-2 text-sm font-semibold text-text">Aucun message dans la boîte de réception</p>
            <p className="mt-1 text-xs text-text-muted">La source est connectée et ne renvoie aucun message.</p>
          </div>
        </EmailStateShell>
      ) : (
        <div className="divide-y divide-border">
          {visibleMessages.map((message) => {
            const priority = priorityLabel(message);
            return (
              <button
                key={message.id}
                type="button"
                onClick={() => onOpenMessage(message.id)}
                aria-label={`${message.is_read ? '' : 'Non lu. '}${emailSenderLabel(message)}. ${message.subject || 'Sans objet'}. ${formatEmailDate(message.date)}`}
                className="flex w-full items-start gap-3 px-4 py-3.5 text-left hover:bg-surface-2"
              >
                <span className={`mt-1 h-2.5 w-2.5 shrink-0 rounded-full ${message.is_read ? 'bg-border' : 'bg-domaine-prospects'}`} />
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className={`truncate text-sm text-text ${message.is_read ? 'font-medium' : 'font-bold'}`}>
                      {emailSenderLabel(message)}
                    </span>
                    {priority && (
                      <span className="rounded-full bg-domaine-factures-tint px-2 py-0.5 text-xs font-semibold text-domaine-factures">{priority}</span>
                    )}
                  </span>
                  <span className="mt-0.5 block truncate text-xs font-semibold text-text">{message.subject || '(Sans objet)'}</span>
                  <span className="mt-0.5 block truncate text-xs text-text-muted">{message.snippet || 'Aucun aperçu disponible.'}</span>
                </span>
                <span className="shrink-0 text-xs text-text-muted">{formatEmailDate(message.date)}</span>
                <ChevronRight className="mt-1 h-4 w-4 shrink-0 text-text-muted" />
              </button>
            );
          })}
        </div>
      )}

      {resource.status === 'ready' && resource.data.failedMessages > 0 && (
        <div className="border-t border-border bg-[var(--color-warning-tint)] px-4 py-2 text-xs text-warning">
          {resource.data.failedMessages} message{resource.data.failedMessages > 1 ? 's' : ''} non chargé{resource.data.failedMessages > 1 ? 's' : ''} par le fournisseur.
        </div>
      )}
    </section>
  );
}

export function EmailMessageCanvas({
  resource,
  nouvelleRedaction = false,
  aucuneBoite = false,
  onRetry,
  onGenerateDraft,
  onSaveDraft,
  onOpenClassic,
  dansLesOngletsDuMail = false,
}: {
  resource: ReadResource<EmailMessage> | null;
  /**
   * B-1435 : aucune boîte branchée. Un brouillon ne s'enregistre que chez un
   * fournisseur : la rédaction le dit avant toute confirmation, et le texte
   * reste dans le champ.
   */
  aucuneBoite?: boolean;
  /**
   * Écrire sans partir d'un message reçu (entrée 10, plan du 28/08).
   *
   * « Écrire » menait à « Messages à consulter », puis « Email complet », puis
   * « Nouveau » : trois clics pour le verbe le plus simple de l'établi, quand
   * « Facturer » ouvre un devis d'un geste. Les champs vivaient déjà ici, ils
   * ne savaient pas fonctionner sans message source.
   *
   * Cette surface ne peut pas envoyer, et ne le doit pas : elle promet un
   * brouillon. La sortie vers la messagerie est là pour expédier.
   */
  nouvelleRedaction?: boolean;
  onRetry: () => void;
  onGenerateDraft: (messageId: string, tone: EmailTone, length: EmailLength, intent?: string) => Promise<string | { draft: string; ai_generation_id: string }>;
  onSaveDraft: (request: SendEmailRequest, draftId?: string | null) => Promise<{ id: string }>;
  onOpenClassic: () => void;
  /** 0.90, Q7 : dans l'onglet Rédaction du volet Mail, l'onglet nomme déjà
   * l'écran et l'onglet Boîte mène à la boîte : ni titre ni bouton de pied. */
  dansLesOngletsDuMail?: boolean;
}) {
  const messageId = resource?.status === 'ready' ? resource.data.id : null;
  const [tone, setTone] = useState<EmailTone>('formal');
  const [length, setLength] = useState<EmailLength>('medium');
  const [intention, setIntention] = useState('');
  const [dictéeEnCours, setDictéeEnCours] = useState(false);
  const [recipient, setRecipient] = useState('');
  const [subject, setSubject] = useState('');
  const [draft, setDraft] = useState('');
  const [generationId, setGenerationId] = useState<string | undefined>();
  const [previousGenerationId, setPreviousGenerationId] = useState<string | undefined>();
  const [generating, setGenerating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [confirmSave, setConfirmSave] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorField, setErrorField] = useState<'recipient' | 'subject' | 'draft' | null>(null);
  /**
   * B-060 : deux etats, parce qu'ils ne meurent pas au meme moment.
   *
   * `savedDraftId` designe le brouillon qui EXISTE chez le fournisseur ; il
   * survit a la frappe suivante, sans quoi le prochain enregistrement
   * n'aurait plus rien a remplacer et en creerait un second.
   *
   * Ce qui l'efface : tout ce qui VIDE le composeur, c'est-a-dire l'effet de
   * reinitialisation ci-dessous - changement de message, passage en redaction
   * libre, et re-ouverture du meme message (« Reessayer » rend un nouvel
   * objet `resource`). Frontiere volontaire : le composeur repart vide, le
   * lier au brouillon deja pose reviendrait a ECRASER ce brouillon avec un
   * texte qui n'a plus rien a voir.
   *
   * `brouillonAJour` dit si le texte a l'ecran est celui qui a ete enregistre.
   * C'est lui, et lui seul, qui allume le bandeau vert.
   */
  const [savedDraftId, setSavedDraftId] = useState<string | null>(null);
  const [brouillonAJour, setBrouillonAJour] = useState(false);
  const [confirmReplace, setConfirmReplace] = useState(false);
  const [previousDraft, setPreviousDraft] = useState<string | null>(null);
  const génération = useRef(0);
  const contexte = useRef({ resource, nouvelleRedaction });
  contexte.current = { resource, nouvelleRedaction };

  useEffect(() => {
    setIntention('');
    setDictéeEnCours(false);
    setGenerating(false);
    // B-061 : en rédaction libre, aucun message d'origine ne prête ses champs.
    // Ne PAS se contenter de sauter le préremplissage : le composant n'est pas
    // remonté quand le verbe « Écrire » bascule `nouvelleRedaction` (même
    // instance dans le canevas de contexte), donc l'adresse et le « Re: ... »
    // d'une lecture précédente resteraient dans l'état. On les efface.
    if (nouvelleRedaction) {
      setRecipient('');
      setSubject('');
      setDraft('');
      setGenerationId(undefined);
      setError(null);
      setConfirmSave(false);
      setConfirmReplace(false);
      setPreviousDraft(null);
      setErrorField(null);
      setSavedDraftId(null);
      setBrouillonAJour(false);
      return;
    }
    if (resource?.status !== 'ready') return;
    setRecipient(resource.data.from_email || '');
    setSubject(`Re: ${resource.data.subject || ''}`);
    setDraft('');
    setGenerationId(undefined);
    setError(null);
    setConfirmSave(false);
    setConfirmReplace(false);
    setPreviousDraft(null);
    setErrorField(null);
    setSavedDraftId(null);
    setBrouillonAJour(false);
    return () => { génération.current += 1; };
  }, [messageId, resource, nouvelleRedaction]);

  function markDraftDirty() {
    // Le texte a change : le bandeau ne peut plus promettre qu'il est
    // enregistre. L'identifiant du brouillon deja pose, lui, reste : c'est
    // celui-la qu'il faudra remplacer.
    setBrouillonAJour(false);
    setConfirmSave(false);
  }

  async function generateDraft(replacing: boolean) {
    if (resource?.status !== 'ready' || generating || dictéeEnCours) return;
    const tentative = ++génération.current;
    const estCourante = () => tentative === génération.current
      && contexte.current.resource === resource && !contexte.current.nouvelleRedaction;
    setGenerating(true);
    setError(null);
    setErrorField(null);
    markDraftDirty();
    try {
      const consigne = intention.trim();
      const argumentsOptionnels: [string?] = consigne ? [consigne] : [];
      const generated = await onGenerateDraft(resource.data.id, tone, length, ...argumentsOptionnels);
      if (!estCourante()) return;
      if (replacing) { setPreviousDraft(draft); setPreviousGenerationId(generationId); }
      setDraft(typeof generated === 'string' ? generated : generated.draft);
      setGenerationId(typeof generated === 'string' ? undefined : generated.ai_generation_id);
      setConfirmReplace(false);
    } catch (reason) {
      if (!estCourante()) return;
      // BUG-171. Ce bloc remplaçait TOUTE erreur par un message unique, qui ne
      // disait ni ce qui s'était passé, ni quoi faire. Le testeur l'a résumé :
      // « c'est amusant de préciser tu peux écrire la réponse manuellement,
      // sans déconner ! » Un échec technique était transformé en conseil
      // évident.
      //
      // Le backend renvoie désormais une cause déjà traduite et nettoyée —
      // clé refusée, modèle sans outils, délai dépassé, fournisseur injoignable.
      // On l'affiche telle quelle, et on ne retombe sur une phrase générique
      // que si le serveur n'a rien dit.
      const cause = (reason as { message?: string } | null)?.message?.trim();
      setError(
        cause && cause.length > 10
          ? cause
          : "La rédaction assistée n'a pas abouti. Réessaie, ou vérifie ton modèle dans Réglages, rubrique IA.",
      );
    } finally {
      if (estCourante()) setGenerating(false);
    }
  }

  async function handleGenerate() {
    if (draft.trim()) {
      setConfirmReplace(true);
      return;
    }
    await generateDraft(false);
  }

  function validateDraft(): { message: string; field: 'recipient' | 'subject' | 'draft' } | null {
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(recipient.trim())) return { message: 'Le destinataire doit être une adresse email valide.', field: 'recipient' };
    if (!subject.trim()) return { message: 'L’objet est obligatoire.', field: 'subject' };
    if (!draft.trim()) return { message: 'Le brouillon est vide.', field: 'draft' };
    return null;
  }

  function requestSave() {
    if (aucuneBoite) return;
    const validationError = validateDraft();
    if (validationError) {
      setError(validationError.message);
      setErrorField(validationError.field);
      requestAnimationFrame(() => document.getElementById(`email-${validationError.field}`)?.focus());
      return;
    }
    setError(null);
    setErrorField(null);
    setConfirmSave(true);
  }

  async function confirmDraftSave() {
    setSaving(true);
    setError(null);
    setErrorField(null);
    try {
      const demande = {
        to: [recipient.trim()],
        subject: subject.trim(),
        body: draft,
        ...(generationId ? { ai_generation_id: generationId } : {}),
        html: false,
      };
      // Sans brouillon deja pose, c'est une creation - et on n'invente pas un
      // identifiant a remplacer.
      const result = savedDraftId
        ? await onSaveDraft(demande, savedDraftId)
        : await onSaveDraft(demande);
      // L'identifiant rendu prend la place du precedent : remplacer un
      // brouillon IMAP le re-depose sous un UID neuf.
      setSavedDraftId(result.id);
      setBrouillonAJour(true);
      setConfirmSave(false);
    } catch (reason) {
      // B-615 : la cause connue (« Aucun compte email actif ») accusait le fournisseur.
      setError(reason instanceof Error && reason.message ? reason.message : 'Impossible d’enregistrer le brouillon chez le fournisseur email.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className={dansLesOngletsDuMail ? 'border-b border-border px-5 py-3' : 'border-b border-border px-5 py-4 pr-16'}>
        {!dansLesOngletsDuMail && (
          <>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">
              <Mail className="h-3.5 w-3.5" />
              {/* B-614 : « Email connecté » écrit en dur face à « Aucun compte email connecté ». */}
              {nouvelleRedaction ? 'Nouveau message' : 'Mail'}
            </div>
            <h2 className="mt-2 text-xl font-bold tracking-[-0.02em] text-text">Rédaction</h2>
          </>
        )}
        <p className={dansLesOngletsDuMail ? 'text-sm text-text-muted' : 'mt-1 text-sm text-text-muted'}>
          {/* Q7 : sous l'onglet Rédaction, le sur-titre disparaît ; l'écran
              dit encore s'il s'agit d'un nouveau message (B-614). */}
          {dansLesOngletsDuMail && nouvelleRedaction && <><strong className="font-semibold text-text">Nouveau message</strong> : </>}
          {nouvelleRedaction && dansLesOngletsDuMail
            ? 'ton brouillon reste ici, rien ne part tant que tu ne l’envoies pas depuis ta messagerie.'
            : nouvelleRedaction
            ? 'Ton brouillon reste ici : rien ne part tant que tu ne l’envoies pas depuis ta messagerie.'
            : 'Le message d’origine reste en lecture seule. Enregistrer un brouillon ne l’envoie pas.'}
        </p>
      </div>

      {!nouvelleRedaction && (!resource || resource.status === 'loading') ? (
        <div className="flex flex-1 items-center justify-center gap-2 text-sm text-text-muted" role="status">
          <Spinner taille="bouton" className="text-domaine-prospects" />
          Chargement du message…
        </div>
      ) : !nouvelleRedaction && resource?.status === 'error' ? (
        <div className="flex flex-1 items-center justify-center px-6 text-center" data-testid="email-message-error">
          <div>
            <AlertCircle className="mx-auto h-5 w-5 text-warning" />
            <p className="mt-2 text-sm font-semibold text-text">{resource.error}</p>
            <button type="button" onClick={onRetry} className="mt-4 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink">
              Réessayer
            </button>
          </div>
        </div>
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {/* En rédaction libre, il n'y a pas de message d'origine à relire :
              seulement le brouillon à écrire. B-061 : la garde ne disait que
              `ready` et laissait donc reparaître le dernier message lu, que
              rien ne décharge (`usePrototypeEmailData` ne remet jamais la
              ressource à null). Le commentaire promettait ce que le code ne
              faisait pas. */}
          {!nouvelleRedaction && resource?.status === 'ready' && (
          <article className="rounded-md border border-border bg-surface p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-base font-bold text-text">{resource.data.subject || '(Sans objet)'}</h3>
                <p className="mt-1 text-xs text-text-muted">
                  {emailSenderLabel(resource.data)} · {formatEmailDate(resource.data.date)}
                </p>
              </div>
              {!resource.data.is_read && (
                <span className="rounded-full bg-domaine-prospects-tint px-2 py-1 text-xs font-semibold text-domaine-prospects">Non lu</span>
              )}
            </div>
            <div className="mt-4 max-h-52 overflow-y-auto whitespace-pre-wrap border-t border-border pt-4 text-sm leading-6 text-text">
              {resource.data.body_plain || resource.data.snippet || 'Aucun contenu texte disponible.'}
            </div>
            {resource.data.has_attachments && resource.data.account_id && (
              <PiecesRecues key={JSON.stringify([resource.data.account_id, resource.data.id])}
                accountId={resource.data.account_id} messageId={resource.data.id} />
            )}
          </article>
          )}

          <section className="mt-4 rounded-md border border-border bg-surface p-4" aria-labelledby="email-draft-title">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 id="email-draft-title" className="flex items-center gap-2 text-sm font-bold text-text">
                  {!nouvelleRedaction && <Sparkles className="h-4 w-4 text-domaine-prospects" />}
                  {nouvelleRedaction ? 'Ton message' : 'Brouillon de réponse'}
                </h3>
                <p className="mt-1 text-xs text-text-muted">Modifiable avant toute sauvegarde.</p>
              </div>
              {!nouvelleRedaction && <div className="flex gap-2">
                <select
                  aria-label="Ton du brouillon"
                  value={tone}
                  onChange={(event) => { setTone(event.target.value as EmailTone); }}
                  className="rounded-sm border border-border bg-surface-2 px-2 py-1.5 text-sm text-text"
                >
                  <option value="formal">Formel</option>
                  <option value="friendly">Amical</option>
                  <option value="neutral">Neutre</option>
                </select>
                <select
                  aria-label="Longueur du brouillon"
                  value={length}
                  onChange={(event) => { setLength(event.target.value as EmailLength); }}
                  className="rounded-sm border border-border bg-surface-2 px-2 py-1.5 text-sm text-text"
                >
                  <option value="short">Court</option>
                  <option value="medium">Moyen</option>
                  <option value="detailed">Détaillé</option>
                </select>
              </div>}
            </div>

            {!nouvelleRedaction && resource?.status === 'ready' && (
              <div className="mt-4">
                <EmailReplyIntent
                  key={JSON.stringify([resource.data.id, resource.data.account_id])}
                  value={intention}
                  onChange={setIntention}
                  onDictationBusy={setDictéeEnCours}
                  disabled={generating}
                />
              </div>
            )}

            <div className="mt-4 grid gap-2">
              <label className="grid grid-cols-[72px_1fr] items-center gap-2 text-xs text-text-muted">
                À
                <input
                  id="email-recipient"
                  aria-label="Destinataire du brouillon"
                  aria-invalid={errorField === 'recipient'}
                  aria-describedby={errorField === 'recipient' ? 'email-draft-error' : undefined}
                  value={recipient}
                  onChange={(event) => { setRecipient(event.target.value); markDraftDirty(); if (errorField === 'recipient') { setError(null); setErrorField(null); } }}
                  className="rounded-sm border border-border px-2.5 py-2 text-sm text-text outline-none focus:border-domaine-prospects"
                />
              </label>
              <label className="grid grid-cols-[72px_1fr] items-center gap-2 text-xs text-text-muted">
                Objet
                <input
                  id="email-subject"
                  aria-label="Objet du brouillon"
                  aria-invalid={errorField === 'subject'}
                  aria-describedby={errorField === 'subject' ? 'email-draft-error' : undefined}
                  value={subject}
                  onChange={(event) => { setSubject(event.target.value); markDraftDirty(); if (errorField === 'subject') { setError(null); setErrorField(null); } }}
                  className="rounded-sm border border-border px-2.5 py-2 text-sm text-text outline-none focus:border-domaine-prospects"
                />
              </label>
            </div>

            <textarea
              id="email-draft"
              aria-label="Corps du brouillon"
              aria-invalid={errorField === 'draft'}
              aria-describedby={errorField === 'draft' ? 'email-draft-error' : undefined}
              value={draft}
              onChange={(event) => {
                setDraft(event.target.value);
                markDraftDirty();
                setPreviousDraft(null);
                if (errorField === 'draft') { setError(null); setErrorField(null); }
              }}
              placeholder={nouvelleRedaction ? 'Écris ton message…' : 'Écris ta réponse ou génère une proposition…'}
              className="mt-3 h-40 w-full resize-y rounded-md border border-border p-3 text-sm leading-6 text-text outline-none focus:border-domaine-prospects"
            />

            {error && <p id="email-draft-error" className="mt-2 text-sm font-medium text-error" role="alert">{error}</p>}
            {confirmReplace && (
              <div role="alert" className="mt-3 rounded-md border border-warning/40 bg-[var(--color-warning-tint)] p-3 text-sm text-warning">
                <p><strong>Remplacer le brouillon actuel par une proposition IA ?</strong> Ton texte restera disponible avec Annuler le remplacement.</p>
                <div className="mt-3 flex justify-end gap-2"><button type="button" onClick={() => setConfirmReplace(false)} className="rounded-sm border border-border bg-surface px-3 py-2 font-semibold text-text">Conserver mon texte</button><button type="button" onClick={() => void generateDraft(true)} disabled={generating || dictéeEnCours} className="rounded-sm bg-warning-fill px-3 py-2 font-semibold text-warning-ink disabled:opacity-60">Remplacer</button></div>
              </div>
            )}
            {previousDraft !== null && (
              <button type="button" onClick={() => { setDraft(previousDraft); setGenerationId(previousGenerationId); setPreviousDraft(null); markDraftDirty(); }} className="mt-2 rounded-sm border border-border px-3 py-2 text-sm font-semibold text-text">Annuler le remplacement IA</button>
            )}
            {brouillonAJour && (
              <div role="status" className="mt-3 flex items-start gap-2 rounded-md border border-success/40 bg-[var(--color-success-tint)] p-3 text-sm text-success" data-testid="email-draft-saved">
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                <span><strong>Brouillon enregistré.</strong> Aucun message n’a été envoyé.</span>
              </div>
            )}

            {confirmSave && (
              <div className="mt-3 rounded-md border border-accent-cyan/30 bg-accent-tint p-3" data-testid="email-draft-confirmation">
                <div className="flex items-start gap-2 text-xs text-accent">
                  <ShieldCheck className="h-4 w-4 shrink-0 text-accent" />
                  <div>
                    <strong>Confirmer l’enregistrement chez le fournisseur email</strong>
                    <p className="mt-1">Destinataire : {recipient}</p>
                    <p>Objet : {subject}</p>
                    <p className="mt-1 font-semibold">
                      {savedDraftId
                        ? 'Cette action remplace le brouillon déjà enregistré. Elle n’envoie rien.'
                        : 'Cette action crée un brouillon. Elle n’envoie rien.'}
                    </p>
                  </div>
                </div>
                <div className="mt-3 flex justify-end gap-2">
                  <button type="button" onClick={() => setConfirmSave(false)} className="rounded-sm border border-border bg-surface px-3 py-2 text-sm font-semibold text-text">
                    Annuler
                  </button>
                  <button type="button" onClick={() => void confirmDraftSave()} disabled={saving} className="rounded-sm bg-success-fill px-3 py-2 text-sm font-semibold text-success-ink disabled:opacity-60">
                    {saving ? 'Enregistrement…' : 'Confirmer le brouillon'}
                  </button>
                </div>
              </div>
            )}

            <div className="mt-3 flex flex-wrap justify-between gap-2">
              {/* B-596 : en rédaction libre il n'y a pas de message source ;
                  generateDraft sortait sans rien faire et le bouton restait actif. */}
              {nouvelleRedaction ? (
                <p className="self-center text-xs text-text-muted">Rédaction libre : aucune proposition à générer sans message source.</p>
              ) : (
              <button
                type="button"
                onClick={() => void handleGenerate()}
                disabled={generating || dictéeEnCours}
                className="inline-flex items-center gap-1.5 rounded-md border border-domaine-prospects bg-surface px-3 py-2 text-sm font-semibold text-domaine-prospects disabled:opacity-60"
              >
                {generating ? <Spinner taille="ligne" /> : <Sparkles className="h-3.5 w-3.5" />}
                {generating ? 'Génération…' : 'Générer une proposition'}
              </button>
              )}
              <button
                type="button"
                onClick={requestSave}
                disabled={saving || aucuneBoite}
                className="inline-flex items-center gap-1.5 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink disabled:opacity-60"
              >
                <Save className="h-3.5 w-3.5" />
                Enregistrer comme brouillon
              </button>
            </div>
            {aucuneBoite && (
              <p className="mt-2 text-xs text-text-muted" data-testid="email-sans-boite">
                Aucune boîte n’est branchée : le brouillon ne peut pas encore s’enregistrer. Ton texte reste ici ; branche Gmail ou IMAP depuis la vue Mail.
              </p>
            )}
          </section>
        </div>
      )}

      {!dansLesOngletsDuMail && (
        <div className="border-t border-border bg-surface p-4">
          <BoutonOuvrirLaVue vue="email" onOuvrir={onOpenClassic} />
        </div>
      )}
    </div>
  );
}
