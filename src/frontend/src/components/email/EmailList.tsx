/**
 * THÉRÈSE v2 - Email List
 *
 * List of email messages (virtualized for performance).
 * Phase 1 Frontend - Email
 */

import { useEffect, useState, useRef, type Ref } from 'react';
import { Star, Paperclip, Search, Trash2, Archive, MailOpen } from '../../lib/icones';
import { useEmailStore } from '../../stores/emailStore';
import {
  annonceVisibleDansLaLecture,
  annulerLArchivageDeLaLecture,
  delaiPourAnnulerLArchivage,
  oublierLAnnonceDeLaLecture,
  remettreLesMessages,
  useArchivageDeLaLecture,
  validerLArchivageDeLaLecture,
  type LotDArchivage,
} from '../../lib/archivageDiffere';
import * as api from '../../services/api';
import { ApiError } from '../../services/api/core';
import { EmailPriorityBadge } from './EmailPriorityBadge';
import { mapEmailList } from '../prototype/emailReadModels';
import { useExternalActionConfirmation } from '../app/useExternalActionConfirmation';
import { Spinner } from '../ui/Spinner';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { EtatVide } from '../ui/EtatVide';
import { Input } from '../ui/Input';

interface EmailListProps {
  accountId: string;
  onOuvrirMessage?: (id: string, bouton: HTMLButtonElement) => void;
  rechercheRef?: Ref<HTMLInputElement>;
}

export function EmailList({ accountId, onOuvrirMessage, rechercheRef }: EmailListProps) {
  const requestExternalAction = useExternalActionConfirmation();
  const {
    accounts = [],
    messages,
    setMessages,
    updateMessage,
    removeMessage,
    currentMessageId,
    setCurrentMessage,
    currentLabelId,
    searchQuery,
    setSearchQuery,
    setNeedsReauth,
    refreshCounter,
    hasMore,
    setHasMore,
    pageToken,
    setPageToken,
  } = useEmailStore();
  const fournisseur = accounts.find((compte) => compte.id === accountId)?.provider;
  const compteMicrosoft = fournisseur === 'microsoft';
  const compteAvecOAuth = compteMicrosoft || fournisseur === 'gmail';

  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // 0.90, lot 4 : la sélection multiple (Nathalie, audit 090 : cent mails par jour).
  const [selection, setSelection] = useState<ReadonlySet<string>>(() => new Set());
  const [actionGroupee, setActionGroupee] = useState<'archivage' | 'lecture' | null>(null);
  const [retourGroupe, setRetourGroupe] = useState<string | null>(null);
  const toutCocherRef = useRef<HTMLInputElement>(null);
  // Q4 de la carte des personas (Ludo, 05/12 à 19h10) : « Annuler » dans le
  // message qui confirme l'archivage, quelques secondes. Les messages quittent
  // la liste tout de suite ; le serveur n'est appelé qu'à la fin du délai (ou
  // dès qu'on quitte la liste), si personne n'a annulé.
  const [lotEnAttente, setLotEnAttente] = useState<LotDArchivage | null>(null);
  const lotRef = useRef<LotDArchivage | null>(null);
  const minuterieDuLotRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const monteRef = useRef(true);
  const listeAfficheeRef = useRef<{ accountId: string | null; labelId: string | null }>({ accountId, labelId: currentLabelId });
  listeAfficheeRef.current = { accountId, labelId: currentLabelId };
  /** La liste affichée ; démontée, celle que le store garde en cache. */
  const listeAffichee = () => (monteRef.current
    ? listeAfficheeRef.current
    : { accountId: useEmailStore.getState().currentAccountId, labelId: useEmailStore.getState().currentLabelId });
  // Q4 pour tout archivage : le message archivé depuis la lecture. Sans
  // message ouvert (pas de suivant), son annonce et « Annuler » vivent ici.
  const archivageDeLaLecture = useArchivageDeLaLecture();
  const annonceDeLaLecture = currentMessageId ? null : annonceVisibleDansLaLecture(archivageDeLaLecture, null);
  useEffect(() => {
    monteRef.current = true;
    return () => {
      monteRef.current = false;
      // Quitter la liste confirme l'archivage en attente : rien ne se perd.
      if (minuterieDuLotRef.current) clearTimeout(minuterieDuLotRef.current);
      const lot = lotRef.current;
      lotRef.current = null;
      if (lot) void validerLeLot(lot);
      void validerLArchivageDeLaLecture();
    };
    // validerLeLot ne lit que des refs et le store.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Load messages when label or account changes (avec retry automatique)
  const retryCountRef = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);
  const isLoadingRef = useRef(false);
  // B-506 : la tentative automatique meurt avec la rubrique qui l'a lancée.
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    if (retryTimerRef.current) {
      clearTimeout(retryTimerRef.current);
      retryTimerRef.current = null;
    }
    retryCountRef.current = 0;
    isLoadingRef.current = false;
    loadMessages();
  }, [accountId, currentLabelId, refreshCounter]);

  // Une autre boîte, une autre rubrique : la sélection ne la suit pas, et
  // l'archivage en attente part tout de suite.
  useEffect(() => {
    setSelection(new Set());
    setRetourGroupe(null);
    if (minuterieDuLotRef.current) clearTimeout(minuterieDuLotRef.current);
    const lot = lotRef.current;
    lotRef.current = null;
    setLotEnAttente(null);
    if (lot) void validerLeLot(lot);
    void validerLArchivageDeLaLecture().then(oublierLAnnonceDeLaLecture);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accountId, currentLabelId]);

  // Un message archivé depuis la lecture : le lot de la sélection encore en
  // attente part aussitôt, comme quand on archive un autre lot.
  useEffect(() => {
    if (!archivageDeLaLecture.lot || !lotRef.current) return;
    if (minuterieDuLotRef.current) clearTimeout(minuterieDuLotRef.current);
    minuterieDuLotRef.current = null;
    const lot = lotRef.current;
    lotRef.current = null;
    void validerLeLot(lot);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [archivageDeLaLecture.lot]);

  // Un message parti (archivé, supprimé, rechargé) quitte aussi la sélection.
  const idsAffiches = messages.map((m) => m.id).join('\n');
  useEffect(() => {
    const presents = new Set(idsAffiches.split('\n'));
    setSelection((avant) => {
      const garde = [...avant].filter((id) => presents.has(id));
      return garde.length === avant.size ? avant : new Set(garde);
    });
  }, [idsAffiches]);

  const nombreSelectionnes = selection.size;
  const toutSelectionne = messages.length > 0 && nombreSelectionnes === messages.length;
  useEffect(() => {
    if (toutCocherRef.current) toutCocherRef.current.indeterminate = nombreSelectionnes > 0 && !toutSelectionne;
  }, [nombreSelectionnes, toutSelectionne]);

  function basculerLaSelection(id: string) {
    setRetourGroupe(null);
    setSelection((avant) => {
      const apres = new Set(avant);
      if (apres.has(id)) apres.delete(id);
      else apres.add(id);
      return apres;
    });
  }

  function basculerToutLeMonde() {
    setRetourGroupe(null);
    setSelection(toutSelectionne ? new Set() : new Set(messages.map((m) => m.id)));
  }

  /** Archiver la sélection : elle quitte la liste, « Annuler » reste quelques secondes. */
  function archiverLaSelection() {
    const ids = [...selection];
    if (!ids.length || actionGroupee) return;
    // Un lot déjà en attente part avant le suivant, celui de la lecture aussi.
    if (minuterieDuLotRef.current) clearTimeout(minuterieDuLotRef.current);
    if (lotRef.current) void validerLeLot(lotRef.current);
    void validerLArchivageDeLaLecture();
    const affiches = useEmailStore.getState().messages;
    const lot: LotDArchivage = {
      accountId,
      labelId: currentLabelId,
      ids,
      retires: ids.flatMap((id) => {
        const index = affiches.findIndex((m) => m.id === id);
        return index === -1 ? [] : [{ message: affiches[index], index }];
      }),
    };
    for (const id of ids) {
      removeMessage(id);
      if (useEmailStore.getState().currentMessageId === id) setCurrentMessage(null);
    }
    lotRef.current = lot;
    setLotEnAttente(lot);
    setSelection(new Set());
    setRetourGroupe(`${ids.length} message${ids.length > 1 ? 's' : ''} archivé${ids.length > 1 ? 's' : ''}.`);
    minuterieDuLotRef.current = setTimeout(() => {
      minuterieDuLotRef.current = null;
      if (lotRef.current !== lot) return;
      lotRef.current = null;
      void validerLeLot(lot);
    }, delaiPourAnnulerLArchivage());
  }

  /** « Annuler » : les messages reviennent à leur place, sélectionnés ; rien n'est parti. */
  function annulerLArchivage() {
    const lot = lotRef.current;
    if (!lot) return;
    if (minuterieDuLotRef.current) clearTimeout(minuterieDuLotRef.current);
    minuterieDuLotRef.current = null;
    lotRef.current = null;
    setLotEnAttente(null);
    remettreLesMessages(lot, lot.retires, listeAffichee());
    setSelection(new Set(lot.retires.map((r) => r.message.id)));
    const n = lot.retires.length;
    setRetourGroupe(`Archivage annulé : ${n} message${n > 1 ? 's restent' : ' reste'} dans la boîte.`);
    toutCocherRef.current?.focus();
  }

  /** Le délai passé : un message après l'autre ; ce qui échoue revient, sélectionné. */
  async function validerLeLot(lot: LotDArchivage) {
    if (monteRef.current) {
      setLotEnAttente((actuel) => (actuel === lot ? null : actuel));
      setActionGroupee('archivage');
    }
    const restes: string[] = [];
    let refus: string | null = null;
    for (const [rang, id] of lot.ids.entries()) {
      try {
        await api.archiverEmailMessage(lot.accountId, id);
        // Une mise à jour de la liste pendant le délai a pu le ramener.
        useEmailStore.getState().removeMessage(id);
      } catch (err) {
        restes.push(id);
        // Un dossier d'archives absent vaut pour toute la boîte : inutile d'insister.
        if (err instanceof ApiError && err.status === 409) {
          refus = err.message;
          restes.push(...lot.ids.slice(rang + 1));
          break;
        }
      }
    }
    remettreLesMessages(lot, lot.retires.filter((r) => restes.includes(r.message.id)), listeAffichee());
    if (!monteRef.current) return;
    const archives = lot.ids.length - restes.length;
    setActionGroupee(null);
    if (restes.length) setSelection((avant) => new Set([...avant, ...restes]));
    if (!restes.length) return;
    setRetourGroupe(refus ?? `${archives} archivé${archives > 1 ? 's' : ''} ; ${restes.length} n’${restes.length > 1 ? 'ont' : 'a'} pas été confirmé${restes.length > 1 ? 's' : ''} par le serveur et reste${restes.length > 1 ? 'nt' : ''} sélectionné${restes.length > 1 ? 's' : ''}.`);
  }

  async function marquerLaSelectionCommeLue() {
    const ids = [...selection];
    if (!ids.length || actionGroupee) return;
    setActionGroupee('lecture');
    setRetourGroupe(null);
    let echecs = 0;
    for (const id of ids) {
      try {
        await api.modifyEmailMessage(accountId, id, { removeLabelIds: ['UNREAD'] });
        updateMessage(id, { is_read: true });
      } catch {
        echecs += 1;
      }
    }
    setActionGroupee(null);
    if (echecs) setRetourGroupe(`${echecs} message${echecs > 1 ? 's' : ''} n’${echecs > 1 ? 'ont' : 'a'} pas pu être marqué${echecs > 1 ? 's' : ''} comme lu${echecs > 1 ? 's' : ''}.`);
    else {
      setSelection(new Set());
      setRetourGroupe(`${ids.length} message${ids.length > 1 ? 's' : ''} marqué${ids.length > 1 ? 's' : ''} comme lu${ids.length > 1 ? 's' : ''}.`);
    }
  }

  // Cleanup au démontage
  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
      if (retryTimerRef.current) clearTimeout(retryTimerRef.current);
    };
  }, []);

  async function loadMessages() {
    // Garde : empêcher les chargements concurrents
    if (isLoadingRef.current) {
      console.log('[Email] loadMessages bloqué (chargement déjà en cours)');
      return;
    }
    isLoadingRef.current = true;
    console.log('[Email] loadMessages démarré', { accountId, labelId: currentLabelId, retry: retryCountRef.current });

    // Annuler le chargement précédent et créer un nouvel AbortController
    const controller = new AbortController();
    abortControllerRef.current = controller;

    // Cache-first : lire directement depuis le store (pas de closure stale)
    const hasCachedMessages = useEmailStore.getState().messages.length > 0;

    if (!hasCachedMessages) {
      setLoading(true);
    } else {
      setRefreshing(true);
    }
    setError(null);

    let repriseProgrammee = false;
    try {
      const labelIds = currentLabelId ? [currentLabelId] : undefined;
      const result = await api.listEmailMessages(accountId, {
        maxResults: 50,
        labelIds,
        query: searchQuery || undefined,
      });

      if (controller.signal.aborted) return;

      // BUG-122 : dossier spécial introuvable côté serveur -> le backend
      // assume une liste vide avec avertissement ; ne surtout pas laisser
      // l'ancienne liste (souvent l'INBOX) s'afficher sous cet onglet.
      if (result.warning) {
        setMessages([]);
        // F3b revue : sans purge de la sélection, le volet droit affichait
        // « Message introuvable » au lieu de l'état vide.
        setCurrentMessage(null);
        setError(result.warning);
        setHasMore(false);
        setPageToken(null);
        return;
      }

      // BUG-061: Utiliser les données enrichies du list endpoint directement
      // Plus besoin de re-fetch chaque message individuellement (économise 50+ appels API)
      const errorMessages = (result.messages as any[]).filter((msg) => msg.error);
      if (errorMessages.length > 0) {
        console.warn(`BUG-061b: ${errorMessages.length}/${result.messages.length} emails en erreur:`, errorMessages[0]?.error);
      }
      const mappedMessages = mapEmailList(
        result.messages,
        useEmailStore.getState().messages,
      );

      if (controller.signal.aborted) return;

      // Afficher les messages immédiatement (pas de blocage)
      setMessages(mappedMessages);
      // Lot F : le jeton existait dans le store, aucun bouton ne s'en servait.
      setPageToken(result.nextPageToken ?? null);
      setHasMore(Boolean(result.nextPageToken));

      // Classifier en arrière-plan (ne bloque plus le refresh)
      classifyInBackground(mappedMessages, accountId, controller);
    } catch (err) {
      if (controller.signal.aborted) return;

      // BUG-066: Diagnostic complet de l'erreur (avant c'était opaque)
      const errMsg = err instanceof Error ? err.message : String(err);
      const isNetworkError = err instanceof TypeError || errMsg.includes('Load failed') || errMsg.includes('Failed to fetch');
      const isAuthError = (err instanceof ApiError && err.status === 401)
        || errMsg.includes('expired') || errMsg.includes('revoked') || errMsg.includes('401') || errMsg.includes('Token');

      console.error('[Email] Échec chargement messages:', {
        message: errMsg,
        type: isNetworkError ? 'NETWORK' : isAuthError ? 'AUTH' : 'API',
        retry: `${retryCountRef.current}/3`,
        accountId,
        labelId: currentLabelId,
        error: err,
      });

      // Retry automatique (max 3 tentatives, délai croissant)
      if (retryCountRef.current < 3 && !(compteMicrosoft && isAuthError)) {
        retryCountRef.current++;
        const delay = retryCountRef.current * 1500; // 1.5s, 3s, 4.5s
        console.log(`[Email] Retry ${retryCountRef.current}/3 dans ${delay}ms...`);
        isLoadingRef.current = false;
        // B-826 : une tentative est programmée, l'état de chargement tient
        // jusqu'à elle ; sinon « Aucun message » s'affichait entre deux essais.
        repriseProgrammee = true;
        retryTimerRef.current = setTimeout(() => {
          retryTimerRef.current = null;
          if (!controller.signal.aborted) void loadMessages();
        }, delay);
        return;
      }

      // Détecter expiration token OAuth (BUG-029)
      if (compteAvecOAuth && isAuthError) {
        setError(compteMicrosoft ? errMsg : 'Connexion Gmail expirée - reconnecte-toi.');
        setNeedsReauth(true);
      } else if (isNetworkError) {
        // BUG-066: Erreur réseau identifiée clairement
        setError('Erreur réseau - le backend ne répond pas');
        const stillHasCache = useEmailStore.getState().messages.length > 0;
        if (stillHasCache) {
          setTimeout(() => setError(null), 4000);
        }
      } else {
        // BUG-066: Afficher l'erreur réelle au lieu du message générique
        const displayMsg = errMsg.length > 80 ? errMsg.slice(0, 80) + '...' : errMsg;
        setError(`Échec du rafraîchissement : ${displayMsg}`);
        const stillHasCache = useEmailStore.getState().messages.length > 0;
        if (stillHasCache) {
          setTimeout(() => setError(null), 6000);
        }
      }
    } finally {
      if (!controller.signal.aborted && !repriseProgrammee) {
        setLoading(false);
        setRefreshing(false);
      }
      isLoadingRef.current = false;
    }
  }

  // BUG-061: Classification en arrière-plan (ne bloque plus le refresh)
  async function classifyInBackground(
    msgs: api.EmailMessage[],
    acctId: string,
    controller: AbortController,
  ) {
    const unclassified = msgs.filter((m) => !m.priority);
    if (unclassified.length === 0) return;

    for (const msg of unclassified) {
      if (controller.signal.aborted) return;
      try {
        const classification = await api.classifyEmail(msg.id, acctId, false);
        if (controller.signal.aborted) return;
        // Mettre à jour le message individuellement dans le store
        updateMessage(msg.id, {
          priority: classification.priority,
          priority_score: classification.score,
          priority_reason: classification.reason,
          category: classification.category,
        });
      } catch {
        // Classification échouée = pas grave, on continue
      }
    }
  }

  async function loadMore() {
    const token = pageToken;
    if (!token || isLoadingRef.current) return;
    isLoadingRef.current = true;
    // B-855 : la page suivante appartient à la rubrique qui l'a demandée. Le
    // changement de compte ou de rubrique annule ce contrôleur (effet
    // ci-dessus) ; une réponse arrivée après est ignorée au lieu d'être
    // collée sous les messages d'une autre rubrique.
    const controller = new AbortController();
    abortControllerRef.current = controller;
    try {
      const labelIds = currentLabelId ? [currentLabelId] : undefined;
      const result = await api.listEmailMessages(accountId, {
        maxResults: 50,
        labelIds,
        query: searchQuery || undefined,
        pageToken: token,
      });
      if (controller.signal.aborted) return;
      const deja = new Set(useEmailStore.getState().messages.map((m) => m.id));
      const mapped = mapEmailList(
        result.messages,
        useEmailStore.getState().messages,
      ).filter((m) => !deja.has(m.id));
      setMessages([...useEmailStore.getState().messages, ...mapped]);
      setPageToken(result.nextPageToken ?? null);
      setHasMore(Boolean(result.nextPageToken));
    } catch (err) {
      if (controller.signal.aborted) return;
      console.error('[Email] Échec chargement page suivante:', err);
      setError('Impossible de charger la suite.');
    } finally {
      if (!controller.signal.aborted) isLoadingRef.current = false;
    }
  }

  function handleTrash(e: React.MouseEvent, messageId: string) {
    e.stopPropagation();
    const message = messages.find((item) => item.id === messageId);
    if (!message) return;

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
        // BUG-030 : attendre la confirmation API AVANT de retirer de l'UI
        await api.deleteEmailMessage(accountId, messageId, false);
        removeMessage(messageId);
        if (currentMessageId === messageId) {
          setCurrentMessage(null);
        }
      } catch (err: any) {
        console.error('Failed to trash message:', err);
        const msg = err?.message || '';
        // B-774 : le 401 vaut session expirée ici comme dans le détail (EmailDetail).
        const sessionExpiree = (err instanceof ApiError && err.status === 401)
          || msg.includes('expired') || msg.includes('revoked') || msg.includes('401') || msg.includes('Token');
        if (compteAvecOAuth && sessionExpiree) {
          setError(compteMicrosoft ? 'Reconnecte ton compte Microsoft.' : 'Connexion Gmail expirée - reconnecte-toi.');
          setNeedsReauth(true);
          setTimeout(() => setError(null), 5000);
        } else {
          // B-533 : sans confirmation du serveur, le message reste à l'écran.
          setError('La suppression n’a pas été confirmée par le serveur. Le message est conservé.');
          setTimeout(() => setError(null), 5000);
        }
      }
    });
  }

  function formatDate(dateStr: string): string {
    const date = new Date(dateStr);
    const now = new Date();
    const diffMs = now.getTime() - date.getTime();
    const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24));

    if (diffDays === 0) {
      return date.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
    } else if (diffDays === 1) {
      return 'Hier';
    } else if (diffDays < 7) {
      return date.toLocaleDateString('fr-FR', { weekday: 'short' });
    } else {
      return date.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
    }
  }

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col @min-[60rem]:w-96 @min-[60rem]:flex-none @min-[60rem]:border-r @min-[60rem]:border-border/30">
      {/* Search */}
      <div className="p-4 border-b border-border/30">
        <Input ref={rechercheRef} aria-label="Rechercher dans les messages"
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Rechercher..."
            icon={<Search className="h-4 w-4" />}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                // B-897 : une page suivante en vol ne doit pas avaler la
                // recherche ; elle est annulée et la recherche part.
                abortControllerRef.current?.abort();
                isLoadingRef.current = false;
                loadMessages();
              }
            }}
          />
      </div>

      {/* 0.90, lot 4 : tout cocher, puis Archiver ou Marquer comme lu. */}
      {(messages.length > 0 || lotEnAttente !== null || annonceDeLaLecture !== null) && (
        <div role="toolbar" aria-label="Sélection des messages" className="flex min-h-11 flex-wrap items-center gap-2 border-b border-border/30 px-4 py-1.5">
          <label className="inline-flex min-h-9 items-center gap-2 text-sm text-text-muted">
            <input
              ref={toutCocherRef}
              type="checkbox"
              checked={toutSelectionne}
              onChange={basculerToutLeMonde}
              className="h-4 w-4 accent-[var(--color-accent)]"
            />
            {nombreSelectionnes ? `${nombreSelectionnes} sélectionné${nombreSelectionnes > 1 ? 's' : ''}` : 'Tout sélectionner'}
          </label>
          {nombreSelectionnes > 0 && (
            <>
              <Button variant="secondary" size="sm" onClick={archiverLaSelection} disabled={actionGroupee !== null}>
                {actionGroupee === 'archivage' ? <Spinner taille="ligne" className="mr-1.5" /> : <Archive className="mr-1.5 h-4 w-4" aria-hidden="true" />}
                Archiver
              </Button>
              <Button variant="ghost" size="sm" onClick={() => void marquerLaSelectionCommeLue()} disabled={actionGroupee !== null}>
                {actionGroupee === 'lecture' ? <Spinner taille="ligne" className="mr-1.5" /> : <MailOpen className="mr-1.5 h-4 w-4" aria-hidden="true" />}
                Marquer comme lu
              </Button>
            </>
          )}
          <p role="status" className="text-xs text-text-muted empty:hidden">{annonceDeLaLecture?.texte ?? retourGroupe ?? ''}</p>
          {lotEnAttente && (
            <Button variant="ghost" size="sm" onClick={annulerLArchivage}>
              Annuler
            </Button>
          )}
          {!lotEnAttente && annonceDeLaLecture && archivageDeLaLecture.lot && (
            <Button variant="ghost" size="sm" onClick={annulerLArchivageDeLaLecture}>
              Annuler
            </Button>
          )}
        </div>
      )}

      {/* Messages */}
      <div className="flex-1 overflow-y-auto relative">
        {/* Indicateur de rafraîchissement */}
        {refreshing && (
          <div className="absolute top-0 left-0 right-0 z-10 flex items-center justify-center py-2 bg-accent-cyan/10 backdrop-blur-sm border-b border-accent-cyan/20">
            <Spinner taille="bouton" className="text-accent-cyan-ink mr-2" />
            <span className="text-sm font-medium text-accent-cyan-ink">Mise à jour des messages...</span>
          </div>
        )}
        {/* BUG-061: Erreur non-bloquante quand on a du cache */}
        {error && messages.length > 0 && (
          <Alerte className="absolute left-0 right-0 top-0 z-10 rounded-sm py-2">{error}</Alerte>
        )}
        {loading ? (
          <div className="flex items-center justify-center py-8">
            <Spinner taille="zone" className="text-accent-cyan-ink" />
          </div>
        ) : error && messages.length === 0 ? (
          <Alerte className="m-4">{error}</Alerte>
        ) : messages.length === 0 && !hasMore ? (
          <EtatVide titre="Aucun message">Cette rubrique ne contient aucun message.</EtatVide>
        ) : (
          <div className="divide-y divide-border/30">
            {messages.map((message) => {
              const isActive = currentMessageId === message.id;
              const isUnread = !message.is_read;

              return (
                // B-092 : la corbeille était un <span role="button"> sans
                // tabIndex, IMBRIQUÉ dans le bouton de la ligne — imbrication
                // interdite et hors de tout ordre de tabulation. Les deux
                // commandes sont désormais deux boutons frères.
                <div
                  key={message.id}
                  className={`group relative ${isActive ? 'bg-accent-cyan/5' : ''} ${
                    isUnread ? 'bg-background/40' : ''
                  }`}
                >
                {/* 0.90, lot 4 : la case de sélection, sœur du bouton de ligne (pas dedans). */}
                <input
                  type="checkbox"
                  checked={selection.has(message.id)}
                  onChange={() => basculerLaSelection(message.id)}
                  aria-label={`Sélectionner « ${message.subject || '(Sans objet)'} » de ${message.from_name || message.from_email}`}
                  className="absolute left-4 top-3.5 z-[1] h-4 w-4 accent-[var(--color-accent)]"
                />
                <button
                  onClick={(event) => {
                    if (onOuvrirMessage) onOuvrirMessage(message.id, event.currentTarget);
                    else setCurrentMessage(message.id);
                  }}
                  className="min-h-9 w-full py-3 pl-11 pr-4 text-left text-sm transition-colors hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                >
                  <div className="flex items-start justify-between gap-2 mb-1">
                    <div className="flex items-center gap-2 flex-1 min-w-0">
                      {message.is_starred && <Star className="w-3 h-3 text-warning shrink-0" />}
                      {/* 0.90, lot 4 : la place du badge n'est réservée que s'il y en a un. */}
                      {message.priority && (
                        <div className="w-8 shrink-0 flex items-center justify-center">
                          <EmailPriorityBadge
                            priority={message.priority}
                            score={message.priority_score || undefined}
                          />
                        </div>
                      )}
                      <span
                        className={`text-sm font-medium truncate ${
                          isUnread ? 'text-text' : 'text-text-muted'
                        }`}
                      >
                        {message.from_name || message.from_email}
                      </span>
                    </div>
                    {/* Bouton supprimer (visible au hover, remplace la date) */}
                    <span
                      className="shrink-0 text-sm text-text-muted group-hover:invisible group-focus-within:invisible"
                    >
                      {formatDate(message.date)}
                    </span>
                  </div>

                  <div className="flex items-center gap-2 mb-1">
                    <p
                      className={`text-sm font-medium truncate flex-1 ${
                        isUnread ? 'text-text' : 'text-text-muted'
                      }`}
                    >
                      {message.subject || '(Sans objet)'}
                    </p>
                    {message.has_attachments && (
                      <Paperclip className="w-3 h-3 text-text-muted shrink-0" />
                    )}
                  </div>

                  <p className="line-clamp-2 text-sm text-text-muted">{message.snippet}</p>
                </button>
                {/* Frère du bouton de ligne : atteignable au clavier (l'opacité
                    le montre au survol comme au focus ; `hidden` l'aurait
                    retiré de l'ordre de tabulation). */}
                <button
                  type="button"
                  onClick={(e) => handleTrash(e, message.id)}
                  className="absolute right-4 top-3 inline-flex min-h-9 min-w-9 shrink-0 items-center justify-center rounded-sm text-sm opacity-0 pointer-events-none transition-opacity group-hover:opacity-100 group-hover:pointer-events-auto group-focus-within:opacity-100 group-focus-within:pointer-events-auto focus-visible:opacity-100 focus-visible:pointer-events-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  title="Supprimer"
                  aria-label={`Supprimer le message « ${message.subject || '(Sans objet)'} »`}
                >
                  <Trash2 className="w-3.5 h-3.5 text-text-muted hover:text-error transition-colors" />
                </button>
                </div>
              );
            })}
            {hasMore && (
              <div className="p-3">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void loadMore()}
                  className="w-full"
                >
                  Charger la suite
                </Button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
