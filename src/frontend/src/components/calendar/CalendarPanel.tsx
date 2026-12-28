/**
 * THÉRÈSE v2 - Calendar Panel
 *
 * Panel principal pour afficher et gérer les calendriers.
 * Phase 2 - Calendar
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { motion, AnimatePresence } from 'framer-motion';
import {
  X,
  Calendar as CalendarIcon,
  Upload,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
  AlertCircle,
  AlertTriangle,
  CalendarClock,
  ExternalLink,
  Download,
} from '../../lib/icones';
import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import { usePanelStore } from '../../stores/panelStore';
import { CalendarView } from './CalendarView';
import { useCalqueEcheances, type OuvrirOrigineEcheance } from './CalqueEcheances';
import { EventForm } from './EventForm';
import { EventDetail } from './EventDetail';
import { plageAffichee } from './plageAffichee';
import { classifyCalendarError, estConseilCalDAV } from './calendarErrors';
import { Button } from '../ui/Button';
import { BoutonNouveau } from '../ui/BoutonNouveau';
import { useDansLeVolet } from '../../lib/dansLeVolet';
import { Alerte } from '../ui/Alerte';
import { Segments } from '../ui/Segments';
import { Select } from '../ui/Select';
import { Squelette } from '../ui/Squelette';
import * as api from '../../services/api';
import { useStatusStore } from '../../stores/statusStore';
import { Z_LAYER } from '../../styles/z-layers';
import { Spinner } from '../ui/Spinner';
import { sortieRetenueParUneSaisie } from '../../lib/saisieEnCours';
import { useRelireApresUnGeste } from '../../lib/listesARelire';
import { CopierDiagnosticMicrosoft } from '../email/CopierDiagnosticMicrosoft';

/** Le type de vue, dérivé du store et non recopié : le jour où la liste des
 *  vues change là-bas, elle change ici sans intervention. */
type ModeDeVue = ReturnType<typeof useCalendarStore.getState>['viewMode'];

/** Les quatre vues, dans l'ordre visuel de la maquette ; les identifiants
 *  restent ceux du store — et l'annotation le prouve désormais à la
 *  compilation : sans elle, `VUES` s'inférait en `{ id: string }[]`, une faute
 *  de frappe dans un `id` compilait et cassait `choisirVue` en silence
 *  (revue du diff, point 10). */
const VUES: { id: ModeDeVue; label: string }[] = [
  { id: 'day', label: 'Jour' },
  { id: 'week', label: 'Semaine' },
  { id: 'month', label: 'Mois' },
  { id: 'list', label: 'Liste' },
];

/** Première lettre en capitale, jamais `capitalize` : la classe CSS
 *  capitaliserait chaque mot (« Mercredi 2 Septembre 2026 »). */
function capitaleInitiale(texte: string): string {
  return texte.charAt(0).toUpperCase() + texte.slice(1);
}

/** « 1er » le premier du mois, le nombre décimal sinon. */
function jourDuMois(date: Date): string {
  return date.getDate() === 1 ? '1er' : String(date.getDate());
}

function moisLong(date: Date): string {
  return date.toLocaleDateString('fr-FR', { month: 'long' });
}

interface CalendarPanelProps {
  isOpen?: boolean;
  onClose?: () => void;
  standalone?: boolean;
  onOuvrirOrigine?: OuvrirOrigineEcheance;
}

export function CalendarPanel({ isOpen, onClose, standalone = false, onOuvrirOrigine }: CalendarPanelProps) {
  const dansLeVolet = useDansLeVolet();
  // 0.90, lot 4 : dans le volet, la Semaine tant que la personne n'a choisi
  // aucune vue (le Mois de la 0.89 y tient sur 720 px, en cases illisibles).
  // Avant la peinture, pour que le Mois ne s'affiche pas un instant.
  useLayoutEffect(() => {
    if (!dansLeVolet) return;
    const { viewMode: vue, viewModeChoisi } = useCalendarStore.getState();
    if (!viewModeChoisi && vue === 'month') useCalendarStore.getState().setViewMode('week');
  }, [dansLeVolet]);
  const {
    calendars,
    currentCalendarId,
    currentEventId,
    viewMode,
    selectedDate,
    isEventFormOpen,
    afficherLesEcheances,
    basculerLesEcheances,
    setCalendars,
    setCurrentCalendar,
    setEvents,
    setCurrentEvent,
    setIsEventFormOpen,
    clearDraft,
    setSelectedDate,
    setLastSyncAt,
    lastSyncAt,
  } = useCalendarStore();

  const { accounts, currentAccountId, setAccounts, setCurrentAccount, needsReauth, setNeedsReauth } = useEmailStore();
  const [loading, setLoading] = useState(standalone);
  const [syncing, setSyncing] = useState(false);
  const [enregistrement, setEnregistrement] = useState(false);
  const [erreurChoix, setErreurChoix] = useState(false);
  const revisionChoix = useRef(0);
  const [error, setError] = useState<string | null>(null);
  const [reauthing, setReauthing] = useState(false);
  const [reconnexionMicrosoft, setReconnexionMicrosoft] = useState<{
    compteId: string | null;
    message?: string | null;
  } | null>(null);
  const annulationReauthRef = useRef<AbortController | null>(null);
  // B-491 : le sondage de réautorisation meurt avec le panneau et DIT quand
  // il abandonne, au lieu de s'éteindre après cinq minutes sans un mot.
  const sondageReauthRef = useRef<ReturnType<typeof setInterval> | null>(null);
  /** #124 : l'erreur affichée vient des agendas ; le chargement des événements ne l'efface pas. */
  const erreurDesAgendasRef = useRef(false);
  const lectureEvenementsRef = useRef(0);
  const lectureAgendasRef = useRef(0);
  const panneauActifRef = useRef(false);
  useEffect(() => () => {
    if (sondageReauthRef.current) clearInterval(sondageReauthRef.current);
    annulationReauthRef.current?.abort();
  }, []);
  const icsInputRef = { current: null as HTMLInputElement | null };

  const currentAccount = accounts.find((acc) => acc.id === currentAccountId);
  const compteGoogle = currentAccount?.provider === 'gmail' || currentAccount?.provider === 'google';
  const microsoft = currentAccount?.provider === 'microsoft';
  const requiertReconnexion = microsoft
    ? reconnexionMicrosoft?.compteId === currentAccountId
    : compteGoogle && needsReauth;

  function actualiserReconnexion(valeur: boolean | undefined, message?: string | null) {
    if (valeur === undefined) return;
    if (microsoft) {
      setReconnexionMicrosoft(valeur ? { compteId: currentAccountId, message } : null);
    } else if (compteGoogle) {
      setNeedsReauth(valeur);
    }
  }

  const effectiveOpen = standalone || isOpen;
  const calque = useCalqueEcheances(
    Boolean(effectiveOpen && onOuvrirOrigine && afficherLesEcheances),
    selectedDate,
    viewMode,
  );

  // En standalone, charger les comptes email si pas encore disponibles
  useEffect(() => {
    if (standalone && !currentAccountId) {
      api.getEmailAuthStatus().then((status) => {
        setAccounts(status.accounts);
        if (status.accounts.length > 0) {
          if (status.accounts[0].provider === 'microsoft' && !useEmailStore.getState().currentAccountId) {
            setCurrentCalendar(null);
          }
          setCurrentAccount(status.accounts[0].id);
        } else {
          setLoading(false);
        }
      }).catch((err) => {
        console.error('Failed to load email accounts for calendar:', err);
        setLoading(false);
        setError('Impossible de charger les comptes email');
      });
    }
  }, [standalone, currentAccountId]);

  // B-236 : semé depuis le cache, ce drapeau lançait le chargement des
  // événements AVANT la réponse de loadCalendars, avec l'identifiant rehydraté
  // de « calendar-storage » — donc potentiellement celui d'une base morte. La
  // réconciliation (`currentStillExists`, plus bas) existe, mais elle arrivait
  // après : la requête prenait un 400 que le rechargement suivant effaçait
  // aussitôt. On attend désormais la liste du serveur, ou son échec — le `catch`
  // de loadCalendars relève le drapeau quand il reste du cache à afficher.
  const [calendarsReady, setCalendarsReady] = useState(false);
  // B-271 : marqueur discret quand le cache est affiché mais le rafraîchissement a échoué.
  const [staleWarning, setStaleWarning] = useState<string | null>(null);
  // B-359 : en fenêtre, l'agenda se dit modal ; il piège donc le focus.
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocusTrap(dialogRef, { active: !standalone && !!isOpen, onEscape: () => onClose?.() });

  // Load calendars on mount (séquentiel : events se chargent APRÈS)
  useEffect(() => {
    if (!effectiveOpen) {
      setCalendarsReady(false);
      return;
    }
    panneauActifRef.current = true;
    const agendaEnCache = useCalendarStore.getState().calendars
      .find((cal) => cal.provider === 'microsoft' && cal.account_id !== currentAccountId);
    if (agendaEnCache) {
      setCalendarsReady(false);
      setCalendars([]);
      setEvents([]);
      setCurrentCalendar(null);
      setCurrentEvent(null);
    }
    void loadCalendars();
    return () => {
      panneauActifRef.current = false;
      lectureEvenementsRef.current += 1;
      lectureAgendasRef.current += 1;
    };
  }, [effectiveOpen, currentAccountId]);

  // Load events APRÈS les calendriers, ou quand le mois/calendrier change
  useEffect(() => {
    if (calendarsReady && currentCalendarId) {
      void loadEvents();
    }
  }, [calendarsReady, currentCalendarId, currentAccountId, selectedDate, viewMode]);
  useRelireApresUnGeste(Boolean(calendarsReady && currentCalendarId), () => void loadEvents());

  async function loadCalendars() {
    const lecture = ++lectureAgendasRef.current;
    const revision = revisionChoix.current;
    const estCourante = () => lecture === lectureAgendasRef.current
      && useEmailStore.getState().currentAccountId === currentAccountId;
    const cacheDisponible = useCalendarStore.getState().calendars.length > 0;
    if (!cacheDisponible) setLoading(true);
    setError(null);
    erreurDesAgendasRef.current = false;

    try {
      let cals = await api.listCalendars(currentAccountId || undefined);
      if (!estCourante()) return;
      // Ne pas effacer un choix enregistré pendant cette synchronisation.
      if (revision !== revisionChoix.current) {
        const choisi = useCalendarStore.getState().calendars.find((cal) => cal.par_defaut);
        cals = cals.map((cal) => ({ ...cal, par_defaut: cal.id === choisi?.id }));
      }
      setCalendars(cals);

      // BUG-162 : désarmer la bannière « Connexion Google expirée » quand la
      // situation redevient normale. Elle n'était écrite que dans les `catch`,
      // donc une erreur passagère (jeton rafraîchi entre-temps, réseau, dérive
      // d'horloge) restait affichée jusqu'au redémarrage de l'application, en
      // demandant à l'utilisateur de reconnecter un compte parfaitement valide.
      //
      // Le garde-fou compte : seul un calendrier GOOGLE réellement rendu prouve
      // que le jeton fonctionne. Un succès sur un calendrier local n'apprend
      // rien sur Google et ne doit pas éteindre une vraie expiration.
      if ((compteGoogle && cals.some((cal) => cal.provider === 'google'))
        || (microsoft && cals.some((cal) => cal.provider === 'microsoft'))) {
        actualiserReconnexion(false);
      }

      // Auto-select : calendrier primaire, sinon le PREMIER disponible.
      // BUG-120 : un calendrier local (repli hors Google) n'est pas marqué
      // "primary" ; sans ce fallback, rien n'était sélectionné et la création
      // d'événement restait bloquée sur « Aucun calendrier sélectionné ».
      const primary = cals.find((c) => c.par_defaut) ?? cals.find((c) => c.primary) ?? cals[0];
      // Le choix peut changer pendant le rafraîchissement de la liste.
      const agendaChoisi = useCalendarStore.getState().currentCalendarId;
      if (primary && !cals.some((c) => c.id === agendaChoisi)) {
        setCurrentCalendar(primary.id);
      }

      setCalendarsReady(true);
    } catch (err: any) {
      if (!estCourante()) return;
      console.error('Failed to load calendars:', err);
      const msg = err?.message || '';
      const action = classifyCalendarError(msg, {
        fallback: 'Impossible de charger les calendriers', google: compteGoogle, microsoft,
      });
      if (action.error !== null) {
        setError(action.error);
        erreurDesAgendasRef.current = true;
      }
      actualiserReconnexion(action.needsReauth, action.error);
      if (microsoft) {
        // Ces listes dépendent de la base locale, même si Outlook a perdu son accès.
        const fournisseurs = ['local', 'caldav'] as const;
        const horsOutlook = await Promise.allSettled(
          fournisseurs.map((provider) => api.listCalendars(undefined, { provider })),
        );
        if (!estCourante()) return;

        const { calendars: agendasEnCache, currentCalendarId: agendaChoisi } = useCalendarStore.getState();
        const disponibles = horsOutlook.flatMap((resultat, index) => resultat.status === 'fulfilled'
          ? resultat.value
          : agendasEnCache.filter((cal) => cal.provider === fournisseurs[index]));
        if (disponibles.length > 0) {
          const agendas = action.needsReauth ? disponibles : [
            ...agendasEnCache.filter((cal) => cal.provider === 'microsoft' && cal.account_id === currentAccountId),
            ...disponibles,
          ];
          setCalendars(agendas);
          if (!agendas.some((cal) => cal.id === agendaChoisi)) {
            setEvents([]);
            setCurrentEvent(null);
            setCurrentCalendar((agendas.find((cal) => cal.primary) ?? agendas[0]).id);
          }
          setCalendarsReady(true);
          return;
        }
      }
      // Si on a du cache, laisser les events se charger quand même
      if (cacheDisponible) setCalendarsReady(true);
    } finally {
      if (estCourante()) setLoading(false);
    }
  }

  async function loadEvents() {
    // La synchronisation et l'import peuvent se terminer après un changement
    // de période. Lire le choix courant au moment de lancer la requête.
    const { calendars, currentCalendarId, selectedDate, viewMode } = useCalendarStore.getState();
    const { currentAccountId } = useEmailStore.getState();
    if (!panneauActifRef.current || !currentCalendarId) return;

    const lecture = ++lectureEvenementsRef.current;
    function estCourante() {
      const courant = useCalendarStore.getState();
      return lecture === lectureEvenementsRef.current
        && courant.currentCalendarId === currentCalendarId
        && courant.selectedDate === selectedDate
        && courant.viewMode === viewMode
        && useEmailStore.getState().currentAccountId === currentAccountId;
    }

    // #124 : garder l'erreur de liste. La reconnexion Microsoft a son propre bandeau.
    if (!erreurDesAgendasRef.current || (microsoft && requiertReconnexion)) setError(null);
    const currentCal = calendars.find((cal) => cal.id === currentCalendarId);
    const agendaGoogle = currentCal?.provider === 'google';
    const agendaMicrosoft = microsoft && currentCal?.provider === 'microsoft';
    const agendaDuCompteCourant = currentCal?.account_id === currentAccountId;

    try {
      // B-1429 : la plage couvre exactement ce que la vue affiche (le dernier
      // jour du mois était exclu, comme les jours voisins de la grille).
      const { debut, fin } = plageAffichee(selectedDate, viewMode);

      // L'account_id doit venir du calendrier sélectionné, pas seulement du
      // compte email « courant » qui peut être vide (ouverture de l'agenda à
      // froid) : un calendrier Google sans account_id renvoyait 400 (recette
      // Ludo 16/07). On dérive donc l'account du calendrier lui-même.
      if (currentCal?.provider === 'microsoft' && currentCal.account_id !== currentAccountId) return;
      const effectiveAccountId = currentCal ? currentCal.account_id || undefined : currentAccountId || undefined;

      const evts = await api.listEvents(effectiveAccountId, currentCalendarId, {
        time_min: debut.toISOString(),
        time_max: fin.toISOString(),
        max_results: 250,
      });

      if (!estCourante()) return;
      setEvents(evts);
      setStaleWarning(null); // B-271 : le rafraîchissement a réussi

      // BUG-162 : même désarmement que dans loadCalendars, sur le chemin le
      // plus fréquent (changer de mois recharge les événements).
      if (agendaMicrosoft || (agendaGoogle && !microsoft)) {
        if (agendaDuCompteCourant) actualiserReconnexion(false);
        // Revue Grok 0.70.0 (P2) : un succès DEPUIS GOOGLE rend faux le message
        // posé par loadCalendars (403, expiration) ; il tombe avec le geste.
        if (erreurDesAgendasRef.current) {
          erreurDesAgendasRef.current = false;
          setError(null);
        }
      }
    } catch (err: any) {
      if (!estCourante()) return;
      console.error('Failed to load events:', err);
      const msg = err?.message || '';
      const action = classifyCalendarError(msg, {
        fallback: 'Impossible de charger les événements',
        google: agendaGoogle,
        microsoft: agendaMicrosoft,
        hasCache: useCalendarStore.getState().events.some((event) => event.calendar_id === currentCalendarId),
      });
      if (action.error !== null) setError(action.error);
      if (action.staleWarning) setStaleWarning(action.staleWarning);
      if (agendaDuCompteCourant && (agendaGoogle || agendaMicrosoft)) {
        actualiserReconnexion(action.needsReauth, action.error);
      }
    }
  }

  async function handleSync() {
    if (afficherLesEcheances) calque.relire();
    setSyncing(true);
    setError(null);

    try {
      const result = await api.syncCalendar(currentAccountId || undefined);
      if (useEmailStore.getState().currentAccountId !== currentAccountId) return;
      setLastSyncAt(result.synced_at);

      // Reload calendars and events
      await loadCalendars();
      await loadEvents();
    } catch (err: any) {
      if (useEmailStore.getState().currentAccountId !== currentAccountId) return;
      console.error('Failed to sync calendar:', err);
      const msg = err?.message || '';
      const action = classifyCalendarError(msg, {
        fallback: 'Échec de la synchronisation', google: compteGoogle, microsoft,
      });
      if (action.error !== null) setError(action.error);
      actualiserReconnexion(action.needsReauth, action.error);
    } finally {
      setSyncing(false);
    }
  }

  function handleNewEvent() {
    // B-989 : en modification, un rendez-vous modifié retient ce changement
    // de fiche (la question d'abandon est posée) ; sinon le formulaire repart
    // vierge. En création, le bouton ne change rien et ne demande rien.
    if (isEventFormOpen && currentEventId && sortieRetenueParUneSaisie()) return;
    setCurrentEvent(null);
    setIsEventFormOpen(true);
  }

  async function handleImportICS(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const addNotification = useStatusStore.getState().addNotification;
    try {
      const result = await api.importICSFile(file);
      addNotification({ type: 'success', title: 'Import ICS', message: result.message });
      // Recharger les événements
      await loadCalendars();
      await loadEvents();
    } catch (err: any) {
      addNotification({ type: 'error', title: 'Erreur import', message: err.message });
    }
    // Reset l'input pour permettre de reimporter le même fichier
    e.target.value = '';
  }

  async function handleExportICS() {
    const addNotification = useStatusStore.getState().addNotification;
    try {
      const blob = await api.exportICSFile(currentCalendarId || undefined);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'therese-calendrier.ics';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      addNotification({ type: 'success', title: 'Export ICS', message: 'Calendrier exporté avec succès' });
    } catch (err: any) {
      addNotification({ type: 'error', title: 'Erreur export', message: err.message });
    }
  }

  function changerPeriode(sens: -1 | 1) {
    const nouvelleDate = new Date(selectedDate);
    if (viewMode === 'day') {
      nouvelleDate.setDate(nouvelleDate.getDate() + sens);
    } else if (viewMode === 'week') {
      nouvelleDate.setDate(nouvelleDate.getDate() + 7 * sens);
    } else {
      const moisCible = nouvelleDate.getMonth() + sens;
      const finMoisCible = new Date(nouvelleDate);
      finMoisCible.setMonth(moisCible + 1, 0);
      // Le 31 doit rester dans le mois cible, même si ce mois est plus court.
      nouvelleDate.setMonth(moisCible, Math.min(nouvelleDate.getDate(), finMoisCible.getDate()));
    }
    setSelectedDate(nouvelleDate);
  }

  function handleToday() {
    setSelectedDate(new Date());
  }

  function choisirCompte(id: string) {
    if (id === currentAccountId || (isEventFormOpen && sortieRetenueParUneSaisie())) return;
    if (sondageReauthRef.current) clearInterval(sondageReauthRef.current);
    sondageReauthRef.current = null;
    annulationReauthRef.current?.abort();
    setReauthing(false);
    setReconnexionMicrosoft(null);
    setError(null);
    setStaleWarning(null);
    setLastSyncAt(null);
    setCalendarsReady(false);
    setCalendars([]);
    setEvents([]);
    setCurrentCalendar(null);
    setCurrentEvent(null);
    clearDraft();
    setIsEventFormOpen(false);
    setCurrentAccount(id);
  }

  async function retenirAgenda(id: string | null) {
    setEnregistrement(true);
    setErreurChoix(false);
    try {
      await api.choisirAgendaParDefaut(id);
      revisionChoix.current += 1;
      setCalendars(useCalendarStore.getState().calendars.map((cal) => ({ ...cal, par_defaut: cal.id === id })));
    } catch {
      setErreurChoix(true);
    } finally {
      setEnregistrement(false);
    }
  }

  function choisirAgenda(id: string) {
    if (id === currentCalendarId) return;

    if (currentEventId) {
      if (isEventFormOpen && sortieRetenueParUneSaisie()) return;
      if (isEventFormOpen) {
        clearDraft();
        setIsEventFormOpen(false);
      }
      setCurrentEvent(null);
    }

    setStaleWarning(null);
    setCurrentCalendar(id);
  }

  /** B-238 : choisir une vue est un geste qui RANGE la surface, pas seulement
   *  un changement de `viewMode`. La cascade de rendu donne la priorité à
   *  `currentEventId` (la fiche) : après une création, `EventForm` la pose, et
   *  les quatre boutons ne ramenaient donc jamais la grille — seul l'intitulé
   *  de période changeait.
   *  B-1006 : un formulaire ouvert passait en « Nouveau rendez-vous » vide et
   *  la saisie était perdue sans question. Modifié, il retient le geste (la
   *  question d'abandon est posée) ; intact, il se range avec la surface. */
  function choisirVue(mode: ModeDeVue) {
    if (isEventFormOpen && sortieRetenueParUneSaisie()) return;
    // Un choix de la personne : il est gardé, y compris dans le volet.
    useCalendarStore.getState().choisirLaVue(mode);
    if (isEventFormOpen) {
      clearDraft();
      setIsEventFormOpen(false);
    }
    setCurrentEvent(null);
  }

  /** Libellé de navigation adapté au mode de vue. La semaine s'écrit en
   *  toutes lettres (« Semaine du 1er au 7 septembre 2026 ») : `month: 'short'`
   *  donnait « 31 août - 6 sept. 2026 », deux abréviations pour une période
   *  qu'on lit à voix haute. Les bornes lundi-dimanche ne changent pas. */
  function getNavLabel(): string {
    if (viewMode === 'day') {
      return capitaleInitiale(
        selectedDate.toLocaleDateString('fr-FR', {
          weekday: 'long',
          day: 'numeric',
          month: 'long',
          year: 'numeric',
        }),
      );
    }
    if (viewMode === 'week') {
      // Calculer lundi et dimanche de la semaine
      const dayOfWeek = selectedDate.getDay();
      const mondayOffset = dayOfWeek === 0 ? -6 : 1 - dayOfWeek;
      const monday = new Date(selectedDate);
      monday.setDate(selectedDate.getDate() + mondayOffset);
      const sunday = new Date(monday);
      sunday.setDate(monday.getDate() + 6);

      const debut = jourDuMois(monday);
      const fin = jourDuMois(sunday);
      if (monday.getFullYear() !== sunday.getFullYear()) {
        return `Semaine du ${debut} ${moisLong(monday)} ${monday.getFullYear()} au ${fin} ${moisLong(sunday)} ${sunday.getFullYear()}`;
      }
      if (monday.getMonth() !== sunday.getMonth()) {
        return `Semaine du ${debut} ${moisLong(monday)} au ${fin} ${moisLong(sunday)} ${sunday.getFullYear()}`;
      }
      return `Semaine du ${debut} au ${fin} ${moisLong(monday)} ${monday.getFullYear()}`;
    }
    // month / list
    return capitaleInitiale(selectedDate.toLocaleDateString('fr-FR', { month: 'long', year: 'numeric' }));
  }

  async function handleReauthorize() {
    if (!currentAccountId || reauthing) return;
    setReauthing(true);
    const annulation = new AbortController();
    annulationReauthRef.current?.abort();
    annulationReauthRef.current = annulation;

    try {
      const flow = await (microsoft ? api.reconnecterMicrosoft(currentAccountId) : api.reauthorizeEmail(currentAccountId));
      if (annulation.signal.aborted) return;
      const { open } = await import('@tauri-apps/plugin-shell');
      try {
        await open(flow.auth_url);
      } catch {
        window.open(flow.auth_url, '_blank');
      }

      if (annulation.signal.aborted) return;
      function terminerReconnexion(message?: string) {
        if (sondageReauthRef.current) clearInterval(sondageReauthRef.current);
        sondageReauthRef.current = null;
        annulation.abort();
        actualiserReconnexion(false);
        setReauthing(false);
        setError(message || null);
      }

      // Poller le status pour détecter quand le token est renouvelé
      if (sondageReauthRef.current) clearInterval(sondageReauthRef.current);
      let attempts = 0;
      const poll = setInterval(async () => {
        attempts++;
        if (attempts > 100) {
          clearInterval(poll);
          sondageReauthRef.current = null;
          setReauthing(false);
          if (microsoft) {
            terminerReconnexion('La connexion Microsoft a expiré. Réessaie depuis l’Agenda.');
          } else {
            setError('La réautorisation Google n’a pas abouti en cinq minutes. Relance-la depuis la bannière.');
          }
          return;
        }
        try {
          if (microsoft) {
            const resultat = await api.voirStatutMicrosoft(flow.state, annulation.signal);
            if (annulation.signal.aborted || resultat.status === 'pending') return;
            if (resultat.status === 'failed') {
              terminerReconnexion(resultat.message);
              return;
            }
            terminerReconnexion();
            await loadCalendars();
            if (useEmailStore.getState().currentAccountId === currentAccountId) await loadEvents();
            return;
          }
          const cals = await api.listCalendars(currentAccountId);
          if (annulation.signal.aborted) return;
          // B-057 : le succès était déduit de l'absence d'exception. Une liste
          // vide, ou qui ne contient que des agendas locaux, éteignait la
          // bannière et arrêtait le sondage sans que Google ait jamais répondu.
          // Même garde qu'aux deux autres sites qui écrivent ce drapeau
          // (BUG-162) : seul un calendrier GOOGLE réellement rendu prouve que le
          // jeton fonctionne.
          if (!cals.some((cal) => cal.provider === 'google')) return;
          terminerReconnexion();
          void loadCalendars();
        } catch {
          // Pas encore réautorisé
        }
      }, 3000);
      sondageReauthRef.current = poll;
    } catch (err) {
      if (annulation.signal.aborted) return;
      if (microsoft) {
        actualiserReconnexion(false);
        setError(err instanceof Error ? err.message : 'La reconnexion Microsoft a échoué.');
      } else {
        console.error('Reauthorize failed:', err);
      }
      setReauthing(false);
    }
  }

  if (!effectiveOpen) return null;
  const agendaCourant = calendars.find((cal) => cal.id === currentCalendarId);

  // Contenu interne partagé entre les deux modes.
  // Une SEULE rangée : les deux barres d'hier (titre et navigation) portaient
  // deux fois la même bordure et coupaient l'écran en trois avant la grille.
  const calendarHeader = (
    <div className={`flex flex-wrap items-center gap-3 px-4 border-b border-border ${dansLeVolet ? 'pt-2 pb-2' : 'pt-4 pb-3'}`}>
      {/* Dans le volet (0.90, lot 4), son en-tête porte déjà « Agenda ». */}
      {!dansLeVolet && (
        <div className="w-8 h-8 rounded-full bg-accent-tint text-accent flex items-center justify-center shrink-0">
          <CalendarIcon aria-hidden="true" className="w-[18px] h-[18px]" />
        </div>
      )}
      <div>
        {/* B-241 : la coque `PrototypeUnifiedViewCanvas` pose déjà le titre de
            la vue, et en fait le nom accessible de la région. Ce libellé reste
            visible mais n'est plus un titre : deux titres de même texte, c'est
            un plan de page qui ment. */}
        {!dansLeVolet && <p className="text-lg font-semibold text-text">Agenda</p>}
        {accounts.length > 1 && accounts.some((compte) => compte.provider === 'microsoft') ? (
          <Select
            aria-label="Compte de l’agenda"
            value={currentAccountId || ''}
            onChange={(e) => choisirCompte(e.target.value)}
            options={accounts.map((compte) => ({ value: compte.id, label: compte.email }))}
          />
        ) : currentAccount && (
          <p className="text-sm text-text-muted">{currentAccount.email}</p>
        )}
      </div>

      <div className="flex items-center gap-2">
        <Button variant="secondary" size="icon" onClick={() => changerPeriode(-1)} aria-label="Période précédente" title="Période précédente">
          <ChevronLeft className="w-4 h-4" />
        </Button>
        <Button variant="secondary" size="md" onClick={handleToday}>
          Aujourd'hui
        </Button>
        <Button variant="secondary" size="icon" onClick={() => changerPeriode(1)} aria-label="Période suivante" title="Période suivante">
          <ChevronRight className="w-4 h-4" />
        </Button>
      </div>

      {/* L'`id` n'est pas décoratif : il nomme les quatre sections de vue par
          `aria-labelledby`, donc le nom suit toujours le libellé affiché. */}
      <h3 id="agenda-periode" className="text-base font-semibold text-text">
        {getNavLabel()}
      </h3>

      {/* B-1021 (BUG-181) : l'enveloppe portait la couche de l'onboarding
          (`z-[100]`, posée pour BUG-049), au-dessus des modales, de la palette
          et des toasts : le sélecteur restait peint sur les Paramètres, la
          palette, la Décision et « Aperçu avant action ». Un `<select>` natif
          ouvre sa liste hors de la pile CSS : aucune couche n'est nécessaire,
          le sélecteur suit l'ordre normal de la barre. */}
      <div className="min-w-0 max-w-full">
        <Select
          aria-label="Agenda affiché"
          value={currentCalendarId || ''}
          onChange={(e) => choisirAgenda(e.target.value)}
          options={calendars.map((cal) => ({
            value: cal.id, label: cal.par_defaut ? `${cal.summary} · par défaut` : cal.summary,
          }))}
        />
        {agendaCourant && agendaCourant.par_defaut != null && (
          <label className="mt-1 flex cursor-pointer items-center gap-2 text-xs text-text-muted">
            <input type="checkbox" className="h-4 w-4 shrink-0 accent-[var(--color-accent)]"
              checked={agendaCourant.par_defaut} disabled={!calendarsReady || enregistrement}
              onChange={(e) => void retenirAgenda(e.target.checked ? agendaCourant.id : null)} />
            Par défaut pour les rendez-vous du fil
          </label>
        )}
        {erreurChoix && <p role="alert" className="mt-1 text-xs text-error">
          Impossible de changer l’agenda par défaut. Actualise la liste et réessaie.
        </p>}
      </div>

      {onOuvrirOrigine && (
        <Button variant={afficherLesEcheances ? 'secondary' : 'ghost'} size="md"
          aria-pressed={afficherLesEcheances} onClick={basculerLesEcheances}>
          <CalendarClock className="mr-2 h-4 w-4" aria-hidden="true" />
          Échéances et relances
        </Button>
      )}
      <Button variant="ghost" size="md" onClick={() => usePanelStore.getState().openSettings('services', 'agendas')}>
        Brancher un agenda
      </Button>

      {/* L'icône de synchronisation reste rendue dans TOUS les états, y compris
          sous un bandeau qui porte « Réessayer » : c'est le geste permanent de
          la barre d'outils, l'autre est la reprise contextuelle d'un échec. */}
      <Button variant="ghost" size="icon" onClick={handleSync} disabled={syncing} aria-label="Synchroniser l'agenda" title="Synchroniser l'agenda">
        <RefreshCw className={`w-4 h-4 ${syncing ? 'animate-spin' : ''}`} />
      </Button>

      <Button variant="ghost" size="icon" onClick={() => icsInputRef.current?.click()} aria-label="Importer un fichier .ics" title="Importer un fichier .ics">
        <Upload className="w-4 h-4" />
      </Button>
      <input
        ref={(el) => { icsInputRef.current = el; }}
        type="file"
        accept=".ics"
        className="hidden"
        onChange={handleImportICS}
      />

      <Button variant="ghost" size="icon" onClick={handleExportICS} aria-label="Exporter en .ics" title="Exporter en .ics">
        <Download className="w-4 h-4" />
      </Button>

      {/* `ml-auto` : sans lui le groupe reste collé au sélecteur, pas à droite.
          Sous 840 px il prend une ligne entière sous le titre. */}
      <div className="ml-auto flex flex-wrap gap-2 max-[840px]:basis-full">
        <Segments
          label="Vue de l'agenda"
          options={VUES}
          valeur={viewMode}
          /* `Segments` rend un `id: string` : la table le retraduit en mode de
             vue au lieu d'un cast, qui aurait rendu la garde de typage inerte. */
          onChange={(id) => {
            const vue = VUES.find((v) => v.id === id);
            if (vue) choisirVue(vue.id);
          }}
        />
        <BoutonNouveau onClick={handleNewEvent}>Nouveau rendez-vous</BoutonNouveau>
      </div>

      {!standalone && (
        <Button variant="ghost" size="icon" onClick={onClose} aria-label="Fermer l'agenda">
          <X className="w-4 h-4" />
        </Button>
      )}
    </div>
  );

  const reauthBanner = requiertReconnexion ? (
    // Un état dit en deux couleurs se lit comme deux états : tout passe par les
    // jetons d'attention, plus rien par l'ambre d'agent.
    <div className="px-4 py-3 border-b border-border bg-warning-tint flex items-center gap-3">
      <AlertTriangle className="w-4 h-4 text-warning shrink-0" />
      <p className="text-sm text-warning flex-1">
        {microsoft
          ? reconnexionMicrosoft?.message || 'Connexion Microsoft expirée. Reconnecte-toi pour synchroniser le calendrier.'
          : 'Connexion Google expirée. Reconnecte-toi pour synchroniser le calendrier.'}
      </p>
      <Button
        variant="ghost"
        size="md"
        onClick={handleReauthorize}
        disabled={reauthing}
        className="shrink-0"
      >
        {reauthing ? (
          <>
            <Spinner taille="ligne" className="mr-2" />
            En attente...
          </>
        ) : (
          <>
            <ExternalLink className="w-3 h-3 mr-2" />
            Reconnecter
          </>
        )}
      </Button>
    </div>
  ) : null;

  // Les deux états ne s'excluent pas tout seuls : `loadCalendars` peut laisser
  // une erreur d'agendas (403) et relever `calendarsReady`, pendant que
  // `loadEvents` pose `staleWarning` sans effacer cette erreur. Quand les deux
  // coexistent, un SEUL bandeau les dit tous les deux : ni deux « Réessayer »,
  // ni une péremption tue parce qu'une erreur est plus grave.
  const horodatageDeSync = lastSyncAt
    ? ` (synchronisées le ${new Date(lastSyncAt).toLocaleString('fr-FR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })})`
    : '';
  const erreurTotale = error && (!requiertReconnexion || (microsoft && error !== reconnexionMicrosoft?.message))
    ? error : null;
  const copieDiagnostic = microsoft && erreurTotale
    ? <CopierDiagnosticMicrosoft key={erreurTotale} message={erreurTotale} /> : null;
  const reprise = (variante: 'ghost' | 'secondary') => (
    <div className="flex flex-wrap gap-2">
      <Button variant={variante} size="md" onClick={handleSync} disabled={syncing}>
        Réessayer
      </Button>
      {copieDiagnostic}
    </div>
  );

  let bandeau: React.ReactNode = null;
  if (staleWarning) {
    const motif = estConseilCalDAV(erreurTotale ?? staleWarning)
      ? 'Synchronisation CalDAV impossible. Vérifie la connexion dans « Brancher un agenda ».'
      : erreurTotale;
    bandeau = (
      <div className="px-4 pt-3">
        <Alerte
          data-testid="calendar-stale-warning"
          titre={motif ?? "L'agenda est affiché tel qu'il était."}
          icone={<AlertTriangle className="w-[18px] h-[18px]" />}
          action={reprise(erreurTotale ? 'secondary' : 'ghost')}
        >
          {motif
            ? `Données conservées${horodatageDeSync}.`
            : `Dernier rafraîchissement échoué : données conservées${horodatageDeSync}.`}
        </Alerte>
      </div>
    );
  } else if (erreurTotale) {
    bandeau = (
      <div className="px-4 pt-3">
        <Alerte
          icone={<AlertCircle className="w-[18px] h-[18px]" />}
          action={reprise('secondary')}
        >
          {erreurTotale}
        </Alerte>
      </div>
    );
  }

  // Le pied ne se rend QUE sur la grille, et seulement s'il existe un agenda
  // courant : sur une liste vide (premier lancement, BUG-143), annoncer
  // « aucun agenda en ligne branché » nommerait une absence là où il n'y a
  // aucun agenda du tout.
  const aucunAgendaEnLigne =
    calendars.length > 0 && !calendars.some((cal) => cal.provider !== 'local');
  const piedDeGrille = agendaCourant ? (
    <p className="shrink-0 text-xs font-medium text-text-muted">
      {agendaCourant.provider === 'local'
        ? `Agenda local « ${agendaCourant.summary} »`
        : agendaCourant.summary}
      {aucunAgendaEnLigne ? ' · aucun agenda en ligne branché' : ''}
    </p>
  ) : null;

  const calendarContent = (
    <>
      {bandeau}

      {/* Content */}
      <div className={standalone ? 'flex-1 overflow-hidden min-h-[320px]' : 'flex-1 overflow-hidden'}>
        {/* B-988 : un chargement ne démonte jamais un formulaire ouvert. */}
        {loading && !isEventFormOpen ? (
          <div className="h-full p-4 space-y-2">
            {[0, 1, 2].map((rangee) => (
              <div key={rangee} className="flex items-center gap-2">
                <Squelette classeBarre="h-8 rounded-sm" largeur="w-8" />
                {/* `flex-1` porteur : la racine de `Squelette` n'a pas de
                    largeur propre, et un `w-[60%]` contre une largeur de
                    contenu se résout à zéro pixel. */}
                <Squelette className="flex-1" classeBarre="h-8 rounded-sm" largeur="w-[60%]" />
              </div>
            ))}
            <p role="status" className="text-sm text-text-muted">Chargement de l'agenda…</p>
          </div>
        ) : isEventFormOpen ? (
          <EventForm />
        ) : currentEventId ? (
          <EventDetail />
        ) : (
          // Conteneur PROPRE à la branche « grille » : le formulaire, la fiche
          // et le chargement gardent leurs paddings et n'en héritent pas un second.
          <div className="h-full flex flex-col gap-2 p-4">
            {calque.chargement && <p role="status" className="text-xs text-text-muted">Chargement des échéances et relances…</p>}
            {calque.erreur && (
              <div role="status" className="flex flex-wrap items-center gap-2 text-sm text-text-muted">
                <span>Échéances et relances indisponibles.</span>
                <Button variant="secondary" size="sm" onClick={calque.relire}>Réessayer les échéances et relances</Button>
              </div>
            )}
            <CalendarView echeances={calque.echeances} onOuvrirOrigine={onOuvrirOrigine} />
            {piedDeGrille}
          </div>
        )}
      </div>
    </>
  );

  // Mode standalone : pleine page
  if (standalone) {
    // flex-1 min-h-0, pas h-full : la back-bar « Chat » du conteneur de vue
    // ferait déborder le panneau de sa hauteur (cf. bug EmailPanel 11/06).
    return (
      <div data-testid="calendar-panel" className="flex-1 min-h-0 flex flex-col bg-bg overflow-y-auto">
        {calendarHeader}
        {reauthBanner}
        {calendarContent}
      </div>
    );
  }

  // Mode modal
  return (
    <AnimatePresence>
      <div data-testid="calendar-panel" className={`fixed inset-0 ${Z_LAYER.MODAL} flex items-center justify-center`}>
        {/* Backdrop */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="absolute inset-0 bg-bg/80 backdrop-blur-md"
          onClick={onClose}
        />

        {/* Panel */}
        <motion.div
          ref={dialogRef}
          role="dialog"
          aria-modal="true"
          aria-label="Agenda"
          initial={{ opacity: 0, scale: 0.95 }}
          animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0, scale: 0.95 }}
          className="relative w-full h-full max-w-7xl max-h-[90vh] mx-4 bg-surface/95 backdrop-blur-xl border border-border/50 rounded-md shadow-2xl overflow-hidden flex flex-col"
          onClick={(e) => e.stopPropagation()}
        >
          {calendarHeader}
          {reauthBanner}
          {calendarContent}
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
