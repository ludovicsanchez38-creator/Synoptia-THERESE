/**
 * THÉRÈSE v2 - Email Detail
 *
 * Detailed view of an email message.
 * Phase 1 Frontend - Email
 */

import { useState, useEffect, useRef, type Ref } from 'react';
import {
  Reply,
  ReplyAll,
  Forward,
  Star,
  Trash2,
  Mail,
  ChevronLeft,
  Sparkles,
  Bell,
  CalendarClock,
  Archive,
  ChevronUp,
  ChevronDown,
  StarTrait,
} from '../../lib/icones';
import { useEmailStore } from '../../stores/emailStore';
import { Button } from '../ui/Button';
import * as api from '../../services/api';
import { ApiError } from '../../services/api/core';
import { ResponseGeneratorModal } from './ResponseGeneratorModal';
import { EmailPriorityBadge } from './EmailPriorityBadge';
import { sanitizeEmailHtml } from '../../lib/sanitizeEmailHtml';
import { useExternalActionConfirmation } from '../app/useExternalActionConfirmation';
import { Spinner } from '../ui/Spinner';
import { texteDuCorps } from '../../lib/texteDuCorpsEmail';
import { citerPourReponse, destinatairesDeReponse, objetDeReponse, formatDateCourriel as formatDate } from '../../lib/reponseCourriel';
import { Alerte } from '../ui/Alerte';
import { EtatVide } from '../ui/EtatVide';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';
import { PiecesRecues } from './PiecesRecues';
import { ExporterMessage } from './ExporterMessage';
import { ModeleDuService } from '../ui/ModeleDuService';
import { usePanelStore } from '../../stores/panelStore';
import { useDansLeVolet } from '../../lib/dansLeVolet';
import { demanderLaFicheClient } from '../../lib/demandeDeFicheClient';
import { runAction } from '../../lib/actionRegistry';
import {
  annonceVisibleDansLaLecture,
  annulerLArchivageDeLaLecture,
  archiverLeMessageLu,
  useArchivageDeLaLecture,
} from '../../lib/archivageDiffere';

/** 0.90, lot 4 : ce que la recherche de la fiche de l'expéditeur a trouvé. */
type EtatDeLaFiche =
  | { etat: 'recherche' }
  | { etat: 'aucune' }
  | { etat: 'plusieurs'; nombre: number; plus: boolean }
  | { etat: 'erreur' };

/** « Paul Fictif » : Paul en prénom, Fictif en nom ; une adresse seule ne remplit rien. */
function nomEnDeux(nom: string | null | undefined): { first_name?: string; last_name?: string } {
  const propre = (nom ?? '').replace(/["']/g, '').trim();
  if (!propre || propre.includes('@')) return {};
  const [premier, ...reste] = propre.split(/\s+/);
  return reste.length ? { first_name: premier, last_name: reste.join(' ') } : { last_name: premier };
}

interface EmailDetailProps {
  accountId: string;
  messageId: string;
  boutonRetourRef?: Ref<HTMLButtonElement>;
  onRetourListe?: () => void;
}


export function EmailDetail({ accountId, messageId, boutonRetourRef, onRetourListe }: EmailDetailProps) {
  const requestExternalAction = useExternalActionConfirmation();
  const { messages, accounts = [], setCurrentMessage, updateMessage, removeMessage, startComposing, setNeedsReauth } = useEmailStore();
  const [_loading, _setLoading] = useState(false);
  const [bodyLoading, setBodyLoading] = useState(false);
  const [bodyError, setBodyError] = useState(false);
  // BUG-151 : opt-in PAR MESSAGE pour charger les images distantes (pixels de
  // traçage) - jamais persisté. F3 revue : l'état est DÉRIVÉ (un reset en
  // useEffect s'exécutait APRÈS le commit DOM : le mail B s'affichait un
  // rendu avec images avant le reset - pixel déjà parti). Clé COMPOSITE
  // compte+message : les UID IMAP sont locaux à un compte, deux comptes
  // peuvent porter le même messageId.
  const [imagesAllowedFor, setImagesAllowedFor] = useState<string | null>(null);
  const showRemoteImages = imagesAllowedFor === `${accountId}:${messageId}`;
  const [showResponseModal, setShowResponseModal] = useState(false);
  const [trashError, setTrashError] = useState<string | null>(null);
  // Q4 pour tout archivage (publication 0.90) : « Annuler » quelques secondes,
  // comme pour une sélection ; l'état vit hors du composant (lib/archivageDiffere).
  const archivageDeLaLecture = useArchivageDeLaLecture();
  const annonceDArchivage = annonceVisibleDansLaLecture(archivageDeLaLecture, messageId);
  const archiverRef = useRef<HTMLButtonElement>(null);
  const [fiche, setFiche] = useState<EtatDeLaFiche | null>(null);
  const dansLeVolet = useDansLeVolet();
  const [showFollowUpForm, setShowFollowUpForm] = useState(false);
  const [followUpDate, setFollowUpDate] = useState(() => {
    const date = new Date();
    date.setDate(date.getDate() + 2);
    return date.toISOString().slice(0, 10);
  });
  const [followUpNote, setFollowUpNote] = useState('');
  const [followUpSaving, setFollowUpSaving] = useState(false);
  const [followUpFeedback, setFollowUpFeedback] = useState<string | null>(null);

  const message = messages.find((m) => m.id === messageId);
  // 0.90, lot 4 : le message suivant et le précédent, dans l'ordre de la liste.
  const rang = messages.findIndex((m) => m.id === messageId);
  const precedent = rang > 0 ? messages[rang - 1] : null;
  const suivant = rang >= 0 && rang < messages.length - 1 ? messages[rang + 1] : null;
  useEffect(() => {
    setFiche(null);
    setTrashError(null);
  }, [messageId]);
  const fournisseur = accounts.find((compte) => compte.id === accountId)?.provider;

  // Mark as read when opened
  useEffect(() => {
    if (message && !message.is_read) {
      markAsRead();
    }
  }, [messageId]);

  // BUG-102 : la liste ne charge que les métadonnées (snippet), pas le corps.
  // On récupère le message complet à l'ouverture si le corps est absent, sinon
  // le mail s'affiche vide et la réponse ne peut rien citer de l'original.
  useEffect(() => {
    if (!message) return;
    if ((message.body_html || message.body_plain) && message.reply_to_emails != null) return;
    let cancelled = false;
    setBodyLoading(true);
    setBodyError(false);
    api
      .getEmailMessage(accountId, messageId)
      .then((full) => {
        if (cancelled) return;
        updateMessage(messageId, {
          body_html: full.body_html,
          body_plain: full.body_plain,
          snippet: full.snippet ?? message.snippet,
          reply_to_emails: full.reply_to_emails ?? [],
          to_emails: full.to_emails ?? message.to_emails,
          cc_emails: full.cc_emails ?? message.cc_emails,
          has_attachments: full.has_attachments ?? message.has_attachments,
        });
      })
      .catch((err) => {
        console.error('Failed to load full email body:', err);
        if (!cancelled) setBodyError(true);
      })
      .finally(() => {
        if (!cancelled) setBodyLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [messageId, accountId]);

  async function markAsRead() {
    try {
      await api.modifyEmailMessage(accountId, messageId, {
        removeLabelIds: ['UNREAD'],
      });
      updateMessage(messageId, { is_read: true });
    } catch (err) {
      console.error('Failed to mark as read:', err);
    }
  }

  async function toggleStar() {
    if (!message) return;

    try {
      if (message.is_starred) {
        await api.modifyEmailMessage(accountId, messageId, {
          removeLabelIds: ['STARRED'],
        });
        updateMessage(messageId, { is_starred: false });
      } else {
        await api.modifyEmailMessage(accountId, messageId, {
          addLabelIds: ['STARRED'],
        });
        updateMessage(messageId, { is_starred: true });
      }
    } catch (err) {
      console.error('Failed to toggle star:', err);
    }
  }

  function handleTrash() {
    if (!message) return;
    setTrashError(null);

    requestExternalAction({
      title: 'Confirmer la mise à la corbeille',
      description: 'Vérifie le message. Il ne sera déplacé qu’après ta confirmation.',
      confirmLabel: 'Mettre à la corbeille',
      details: [
        { label: 'Expéditeur', value: message.from_name || message.from_email },
        { label: 'Objet', value: message.subject || '(Sans objet)' },
      ],
    }, async () => {
      try {
        await api.deleteEmailMessage(accountId, messageId, false);
        removeMessage(messageId);
        setCurrentMessage(null);
      } catch (err: any) {
        console.error('Failed to trash message:', err);
        const msg = err?.message || '';
        const sessionExpiree = (err instanceof ApiError && err.status === 401)
          || msg.includes('expired') || msg.includes('revoked') || msg.includes('401') || msg.includes('Token');
        if (sessionExpiree && (fournisseur === 'gmail' || fournisseur === 'microsoft')) {
          setTrashError(fournisseur === 'microsoft'
            ? 'Reconnecte ton compte Microsoft via la bannière en haut.'
            : 'Connexion Gmail expirée. Reconnecte-toi via la bannière en haut.');
          setNeedsReauth(true);
        } else {
          // B-533 : sans confirmation du serveur, le message reste à l'écran.
          setTrashError('La suppression n’a pas été confirmée par le serveur. Le message est conservé.');
        }
      }
    });
  }

  /**
   * 0.90, lot 4 : Archiver, puis le message suivant (cent mails ne font plus
   * deux cents clics). Q4 : le message part de la liste tout de suite,
   * « Annuler » reste quelques secondes, le serveur n'est appelé qu'après.
   */
  function handleArchive() {
    if (!message) return;
    archiverLeMessageLu(message, accountId, suivant ? suivant.id : null, fournisseur);
  }

  // « Annuler » (ou un refus du serveur) rouvre le message : le focus revient
  // sur son bouton Archiver, au lieu de se perdre avec le bouton disparu.
  useEffect(() => {
    if (!message || archivageDeLaLecture.aFocaliser !== messageId) return;
    archiverRef.current?.focus();
    useArchivageDeLaLecture.setState({ aFocaliser: null });
  }, [archivageDeLaLecture.aFocaliser, messageId, message]);

  /** 0.90, lot 4 : le nom de l'expéditeur ouvre la fiche du client. */
  async function ouvrirLaFiche() {
    if (!message) return;
    setFiche({ etat: 'recherche' });
    try {
      const { contacts, plus } = await api.fichesParAdresse(message.from_email);
      if (contacts.length === 1) {
        setFiche(null);
        // Q5 des personas (05/12) : la fiche en lecture du Pipeline, avec
        // Modifier dedans ; hors du volet (fenêtre classique), l'édition.
        if (dansLeVolet) demanderLaFicheClient(contacts[0].id);
        else usePanelStore.getState().openEditContact(contacts[0]);
      } else if (contacts.length === 0) {
        setFiche({ etat: 'aucune' });
      } else {
        setFiche({ etat: 'plusieurs', nombre: contacts.length, plus });
      }
    } catch {
      setFiche({ etat: 'erreur' });
    }
  }

  function creerLaFiche() {
    if (!message) return;
    setFiche(null);
    usePanelStore.getState().openNewContactPrerempli({ ...nomEnDeux(message.from_name), email: message.from_email });
  }

  function handleUseResponse(response: string, generationId?: string) {
    // Un seul set() atomique pour éviter les problèmes de timing
    // entre le démontage d'EmailDetail et le montage d'EmailCompose
    if (!message || message.reply_to_emails == null) return;
    const recipients = adressesDeReponse();
    const subject = message ? objetDeReponse(message.subject) : '';
    setShowResponseModal(false);
    startComposing(recipients, subject, response, message.reply_to_emails, generationId, accountId, messageId);
  }

  // BUG-102 : construit une réponse citant le message d'origine (comme un vrai
  // client mail), au lieu d'un corps vide.
  function buildQuotedReply(): string {
    return message ? citerPourReponse(message) : '';
  }

  function adressesDeReponse() {
    return message ? destinatairesDeReponse(message) : [];
  }

  function handleReply() {
    if (!message || message.reply_to_emails == null) return;
    startComposing(adressesDeReponse(), objetDeReponse(message.subject), buildQuotedReply(), message.reply_to_emails,
      undefined, accountId, messageId);
  }

  function handleReplyAll() {
    if (!message || message.reply_to_emails == null) return;
    const moi = accounts.find((a) => a.id === accountId)?.email.toLowerCase();
    const vus = new Set<string>();
    const allRecipients = [...adressesDeReponse(), ...message.to_emails, ...(message.cc_emails || [])].filter((email) => {
      const cle = email.toLowerCase();
      if (cle === moi || vus.has(cle)) return false;
      vus.add(cle);
      return true;
    });
    startComposing(allRecipients, objetDeReponse(message.subject), buildQuotedReply(), message.reply_to_emails,
      undefined, accountId, messageId);
  }

  function handleForward() {
    if (!message) return;
    const forwardBody = `\n\n---------- Message transféré ----------\nDe : ${message.from_name || message.from_email} <${message.from_email}>\nDate : ${formatDate(message.date)}\nObjet : ${message.subject || '(Sans objet)'}\nÀ : ${message.to_emails.join(', ')}\n\n${texteDuCorps(message)}`;
    startComposing([], `Fwd: ${message.subject || ''}`, forwardBody);
  }

  async function handleCreateFollowUp() {
    if (!followUpDate || followUpSaving) return;
    setFollowUpSaving(true);
    setFollowUpFeedback(null);
    try {
      await api.createFollowUp({
        email_message_id: messageId,
        account_id: accountId,
        due_date: `${followUpDate}T09:00:00`,
        note: followUpNote.trim() || undefined,
      });
      setFollowUpFeedback('Relance créée. Elle apparaît dans Relances et alertes.');
      setFollowUpNote('');
      setShowFollowUpForm(false);
    } catch (err) {
      setFollowUpFeedback(err instanceof Error ? err.message : 'Impossible de créer la relance.');
    } finally {
      setFollowUpSaving(false);
    }
  }

  const boutonRetour = (
    <Button
      variant="ghost"
      size="icon"
      ref={boutonRetourRef}
      onClick={onRetourListe ?? (() => setCurrentMessage(null))}
      aria-label="Revenir à la liste des messages"
    >
      <ChevronLeft className="w-5 h-5 text-text-muted" />
    </Button>
  );

  if (_loading) {
    return (
      <div className="flex min-w-0 flex-1 flex-col items-center justify-center gap-2">
        {boutonRetour}
        <Spinner taille="zone" className="text-accent-cyan-ink" />
      </div>
    );
  }

  if (!message) {
    return (
      <div className="flex min-w-0 flex-1 flex-col items-center justify-center gap-2">
        {boutonRetour}
        <EtatVide titre="Message introuvable">Sélectionne un autre message dans la liste.</EtatVide>
      </div>
    );
  }

  return (
    <div className="flex min-w-0 flex-1 flex-col overflow-y-auto bg-background/20 @min-[60rem]:overflow-hidden">

      {/* Header */}
      <div className="border-b border-border/30 px-4 py-4 @max-[60rem]:shrink-0 @min-[60rem]:px-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1">
            {boutonRetour}
            {/* 0.90, lot 4 : passer d'un message à l'autre sans revenir à la liste. */}
            {precedent && (
              <Button variant="ghost" size="icon" onClick={() => setCurrentMessage(precedent.id)}
                aria-label={`Message précédent : ${precedent.subject || '(Sans objet)'}`} title="Message précédent">
                <ChevronUp className="w-4 h-4 text-text-muted" />
              </Button>
            )}
            {suivant && (
              <Button variant="ghost" size="icon" onClick={() => setCurrentMessage(suivant.id)}
                aria-label={`Message suivant : ${suivant.subject || '(Sans objet)'}`} title="Message suivant">
                <ChevronDown className="w-4 h-4 text-text-muted" />
              </Button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 max-[840px]:basis-full">
            <Button ref={archiverRef} variant="secondary" size="sm" onClick={handleArchive}>
              <Archive className="mr-1.5 h-4 w-4" aria-hidden="true" />
              Archiver
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={toggleStar}
              aria-label={message.is_starred ? 'Retirer l’étoile' : 'Marquer d’une étoile'}
            >
              {message.is_starred ? (
                <Star className="w-4 h-4" aria-hidden="true" />
              ) : (
                <StarTrait className="w-4 h-4" aria-hidden="true" />
              )}
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={handleTrash}
              aria-label="Mettre à la corbeille"
            >
              <Trash2 className="w-4 h-4" />
            </Button>
          </div>
        </div>

        {/* Q4 : le message qui confirme l'archivage, avec « Annuler » le temps
            du délai. La région d'état reste montée pour être annoncée. */}
        <div className="flex flex-wrap items-center gap-2">
          <p role="status" className="mb-3 text-xs text-text-muted empty:hidden">
            {annonceDArchivage && !annonceDArchivage.erreur ? annonceDArchivage.texte : ''}
          </p>
          {archivageDeLaLecture.lot && (
            <Button variant="ghost" size="sm" className="mb-3" onClick={annulerLArchivageDeLaLecture}>
              Annuler
            </Button>
          )}
        </div>

        {/* Subject */}
        <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1">
          {message.priority && (
            <EmailPriorityBadge
              priority={message.priority}
              score={message.priority_score || undefined}
              className="shrink-0"
              showText
            />
          )}
          <h3 className="min-w-0 grow basis-48 text-xl font-semibold text-text [overflow-wrap:anywhere]">
            {message.subject || '(Sans objet)'}
          </h3>
        </div>

        {/* From/To */}
        <div className="space-y-2 [overflow-wrap:anywhere]">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-full bg-accent-tint border border-border flex items-center justify-center shrink-0">
              <Mail className="w-5 h-5 text-accent-cyan-ink" />
            </div>
            <div className="min-w-0 flex-1">
              {/* 0.90, lot 4 : le nom ouvre la fiche du client (Nathalie, audit 090). */}
              <button
                type="button"
                onClick={() => void ouvrirLaFiche()}
                title="Ouvrir la fiche du client"
                className="rounded-sm text-left text-sm font-medium text-text underline decoration-dotted underline-offset-4 hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {message.from_name || message.from_email}
                <span className="sr-only"> : ouvrir la fiche du client</span>
              </button>
              <p className="text-xs text-text-muted">{message.from_email}</p>
              {fiche?.etat === 'recherche' && <p role="status" className="mt-1 text-xs text-text-muted">Recherche de la fiche…</p>}
              {fiche?.etat === 'aucune' && (
                <p role="status" className="mt-1 flex flex-wrap items-center gap-2 text-xs text-text-muted">
                  Aucune fiche n’a cette adresse.
                  <Button variant="secondary" size="sm" onClick={creerLaFiche}>Créer la fiche</Button>
                </p>
              )}
              {fiche?.etat === 'plusieurs' && (
                <p role="status" className="mt-1 flex flex-wrap items-center gap-2 text-xs text-text-muted">
                  {fiche.plus ? 'Plus de cinq' : fiche.nombre} fiches ont cette adresse : choisis la bonne dans Contacts.
                  <Button variant="secondary" size="sm" onClick={() => runAction('memory.open')}>Ouvrir Contacts</Button>
                </p>
              )}
              {fiche?.etat === 'erreur' && (
                <p role="alert" className="mt-1 text-xs text-error-ink">La fiche n’a pas pu être cherchée. Réessaie dans un instant.</p>
              )}
              <p className="text-xs text-text-muted mt-1">{formatDate(message.date)}</p>
            </div>
          </div>

          {message.to_emails.length > 0 && (
            <div className="text-xs text-text-muted pl-13">
              À : {message.to_emails.join(', ')}
            </div>
          )}
          {!!message.cc_emails?.length && (
            <div className="text-xs text-text-muted pl-13">
              Cc : {message.cc_emails.join(', ')}
            </div>
          )}
          {!!message.reply_to_emails?.length && <p className="text-xs text-text-muted">Adresse de réponse : {message.reply_to_emails.join(', ')}</p>}
          {bodyError && message.reply_to_emails == null && <p role="alert" className="text-xs text-warning">Impossible de vérifier l’adresse de réponse. Rouvre ce message une fois la connexion rétablie.</p>}
        </div>
        <ExporterMessage key={JSON.stringify([accountId, messageId])} accountId={accountId} messageId={messageId} />
      </div>

      {/* Body */}
      <div className="px-4 py-6 @max-[60rem]:shrink-0 @min-[60rem]:flex-1 @min-[60rem]:overflow-y-auto @min-[60rem]:px-6">
        {bodyLoading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-sm text-text-muted">
            <Spinner taille="zone" className="text-accent-cyan-ink" /> Chargement du message…
          </div>
        ) : message.body_html ? (
          (() => {
            const sanitized = sanitizeEmailHtml(message.body_html, {
              allowRemoteImages: showRemoteImages,
            });
            const hasBlockedImages = !showRemoteImages && sanitized.includes('data-remote-blocked');
            return (
              <>
                {hasBlockedImages && (
                  <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface-2 px-3 py-2 text-sm text-text-muted">
                    <span>Les images distantes sont bloquées pour protéger ta vie privée.</span>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setImagesAllowedFor(`${accountId}:${messageId}`)}
                    >
                      Afficher les images
                    </Button>
                  </div>
                )}
                <div
                  className="prose prose-invert max-w-none [&_*]:!text-text [&_a]:!text-accent-cyan-ink [&_a]:hover:!text-accent-cyan-ink [&_*]:!bg-transparent"
                  dangerouslySetInnerHTML={{ __html: sanitized }}
                />
              </>
            );
          })()
        ) : message.body_plain ? (
          <pre className="whitespace-pre-wrap text-sm text-text font-sans [overflow-wrap:anywhere]">{message.body_plain}</pre>
        ) : (
          <div className="text-sm text-text-muted">
            {bodyError && (
              <p className="mb-2 text-warning">
                Impossible de charger le message complet. Aperçu seulement :
              </p>
            )}
            <p className="italic">{message.snippet || 'Aucun contenu à afficher.'}</p>
          </div>
        )}
        {message.has_attachments && (
          <PiecesRecues key={JSON.stringify([accountId, messageId])} accountId={accountId} messageId={messageId} />
        )}
      </div>

      {/* Erreur suppression */}
      {trashError && (
        <Alerte className="mx-6 mb-2 shrink-0">{trashError}</Alerte>
      )}
      {annonceDArchivage?.erreur && (
        <Alerte className="mx-6 mb-2 shrink-0">{annonceDArchivage.texte}</Alerte>
      )}

      {followUpFeedback && (
        <div role="status" className="mx-6 mb-2 shrink-0 rounded-md border border-accent-cyan/20 bg-accent-cyan/5 px-3 py-2">
          <p className="text-xs text-text-muted">{followUpFeedback}</p>
        </div>
      )}

      {/* Actions — shrink-0 : la barre ne doit jamais être compressée ni poussée
          hors du cadre par le corps du mail (sinon « Générer une réponse » se
          retrouve coupé en bas). flex-wrap : sur un volet étroit, les boutons
          passent à la ligne au lieu d'être rognés (BUG-105). */}
      <div className="flex shrink-0 flex-wrap items-center gap-2 border-t border-border/30 px-4 py-4 @min-[60rem]:px-6">
        {/* 0.90, lot 4 : le bouton dit qu'il prépare un brouillon, et avec quel modèle. */}
        <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
          <Button variant="primary" size="sm" onClick={() => setShowResponseModal(true)} aria-describedby={`modele-reponse-${messageId}`}>
            <Sparkles className="w-4 h-4 mr-2" />
            Générer un brouillon de réponse
          </Button>
          <ModeleDuService id={`modele-reponse-${messageId}`} />
        </span>
        {/* 0.90, lot 4 : « Répondre » reste lisible. Tant que l'adresse de réponse
            n'est pas lue, le bouton garde ses couleurs et le dit, au lieu de pâlir
            sans explication (Jean-Marc, Nathalie : 2,1:1, audit 090). */}
        <Button variant="secondary" size="sm" onClick={handleReply} aria-disabled={message.reply_to_emails == null}
          aria-describedby={message.reply_to_emails == null ? `reponse-attente-${messageId}` : undefined}>
          <Reply className="w-4 h-4 mr-2" />
          Répondre
        </Button>
        <Button variant="secondary" size="sm" onClick={handleReplyAll} aria-disabled={message.reply_to_emails == null}
          aria-describedby={message.reply_to_emails == null ? `reponse-attente-${messageId}` : undefined}>
          <ReplyAll className="w-4 h-4 mr-2" />
          Répondre à tous
        </Button>
        <Button variant="secondary" size="sm" onClick={handleForward}>
          <Forward className="w-4 h-4 mr-2" />
          Transférer
        </Button>
        <Button variant="ghost" size="sm" onClick={() => { setShowFollowUpForm((open) => !open); setFollowUpFeedback(null); }}>
          <Bell className="w-4 h-4 mr-2" />
          Créer une relance
        </Button>
        {message.reply_to_emails == null && (
          <p id={`reponse-attente-${messageId}`} className="basis-full text-xs text-text-muted">
            {bodyError
              ? 'Répondre attend l’adresse de réponse du message, qui n’a pas pu être lue.'
              : 'Répondre attend l’adresse de réponse du message, en cours de lecture.'}
          </p>
        )}
      </div>

      {/* B-286 : le formulaire est rendu APRÈS la barre qui l'ouvre. Placé
          avant, il mettait le champ d'échéance en 3e position de tabulation
          et le déclencheur en dernière : depuis « Créer une relance », Tab
          sortait du volet au lieu d'entrer dans le formulaire (RULES-DESIGN
          §9.2, WCAG 2.4.3). */}
      {showFollowUpForm && (
        <div className="mx-6 mb-3 mt-1 shrink-0 rounded-md border border-border bg-surface p-3" data-testid="email-follow-up-form">
          <div className="grid gap-3 sm:grid-cols-[180px_1fr]">
            <FormField label="Échéance" htmlFor="email-follow-up-date">
              <Input id="email-follow-up-date" aria-label="Échéance de la relance" type="date" value={followUpDate} onChange={(event) => setFollowUpDate(event.target.value)} />
            </FormField>
            <FormField label="Note" htmlFor="email-follow-up-note">
              <Input id="email-follow-up-note" aria-label="Note de la relance" value={followUpNote} onChange={(event) => setFollowUpNote(event.target.value)} placeholder="Ce qu’il faudra vérifier ou demander…" />
            </FormField>
          </div>
          <div className="mt-3 flex flex-wrap justify-end gap-2 max-[840px]:justify-start"><Button variant="ghost" size="sm" onClick={() => setShowFollowUpForm(false)}>Annuler</Button><Button variant="primary" size="sm" onClick={() => void handleCreateFollowUp()} disabled={!followUpDate || followUpSaving}>{followUpSaving ? <Spinner taille="ligne" className="mr-1.5" /> : <CalendarClock className="mr-1.5 h-3.5 w-3.5" />}Créer la relance</Button></div>
        </div>
      )}

      {/* Response Generator Modal */}
      <ResponseGeneratorModal
        isOpen={showResponseModal}
        onClose={() => setShowResponseModal(false)}
        messageId={messageId}
        accountId={accountId}
        onUseResponse={handleUseResponse}
      />
    </div>
  );
}
