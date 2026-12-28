/**
 * THÉRÈSE v2 - Email Panel
 *
 * Main email panel component (modal/sidebar).
 * Phase 1 Frontend - Email
 */

import { useDemandeDeConnexionEmail, type ConnexionEmail } from '../../lib/demandeDeConnexionEmail';
import { citerPourReponse, destinatairesDeReponse, objetDeReponse } from '../../lib/reponseCourriel';
import { useEffect, useLayoutEffect, useState, useRef } from 'react';
import { motion } from 'framer-motion';
import {
  Mail,
  X,
  Inbox,
  Send,
  Archive,
  Trash2,
  Star,
  RefreshCw,
  UserPlus,
  ChevronDown,
  AlertTriangle,
  ShieldAlert,
  ExternalLink,
  LogOut,
  FileText,
  PenLine,
} from '../../lib/icones';
import { open } from '@tauri-apps/plugin-shell';
import { useEmailStore } from '../../stores/emailStore';
import { Button } from '../ui/Button';
import { BoutonNouveau } from '../ui/BoutonNouveau';
import { useDansLeVolet } from '../../lib/dansLeVolet';
import { EmailList } from './EmailList';
import { EmailDetail } from './EmailDetail';
import { EmailCompose } from './EmailCompose';
import { ConfirmationDeconnexion } from './ConfirmationDeconnexion';
import { EmailSetupWizard } from './wizard';
import { SignatureEditorModal } from './SignatureEditorModal';
import { TriMultiBoitesDialog } from './TriMultiBoitesDialog';
import { EnAttenteDialog } from './EnAttenteDialog';
import { RecuDuDernierEnvoi } from './RecuDuDernierEnvoi';
import type { BrouillonRelance } from '../../services/api/courrierEnAttente';
import { useDemoStore } from '../../stores/demoStore';
import * as api from '../../services/api';
import { ApiError } from '../../services/api/core';
import { Z_LAYER } from '../../styles/z-layers';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { demanderLaRedaction } from '../../lib/redactionDuMail';
import { Spinner } from '../ui/Spinner';
import { Alerte } from '../ui/Alerte';
import { EtatVide } from '../ui/EtatVide';
import { Select } from '../ui/Select';

interface EmailPanelProps {
  standalone?: boolean;
}

/** Le nom du bouton qui a demandé la connexion (accueil, Connecteurs, Paramètres). */
const TITRE_PAR_DEMANDE: Record<ConnexionEmail, string> = {
  choix: 'Brancher mes mails',
  gmail: 'Connecter Gmail',
  microsoft: 'Connecter Outlook',
};

export function EmailPanel({ standalone = false }: EmailPanelProps) {
  const dansLeVolet = useDansLeVolet();
  const {
    isEmailPanelOpen,
    enAttenteDemandee,
    toggleEmailPanel,
    accounts,
    currentAccountId,
    setAccounts,
    setCurrentAccount,
    isComposing,
    setIsComposing,
    startComposing,
    currentMessageId,
    setCurrentMessage,
    labels,
    setLabels,
    currentLabelId,
    setCurrentLabel,
    needsReauth,
    setNeedsReauth,
    triggerRefresh,
    dernierEnvoi,
    suiviDemande,
  } = useEmailStore();

  // Cache-first : si le store a déjà des données (localStorage), pas de spinner
  const hasCachedAccounts = accounts.length > 0 && !!currentAccountId;
  // B-784 : la sonde de réautorisation lit le compte COURANT à chaque tick, pas
  // celui capturé au démarrage (l'utilisateur peut changer de compte pendant les 5 min).
  const compteCourantRef = useRef(currentAccountId);
  compteCourantRef.current = currentAccountId;
  const lectureComptesRef = useRef<symbol | null>(null);
  const lectureDossiersRef = useRef<symbol | null>(null);
  const [loading, setLoading] = useState(!hasCachedAccounts);
  const [error, setError] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [showAddAccount, setShowAddAccount] = useState(false);
  const [fournisseurInitial, setFournisseurInitial] = useState<Exclude<ConnexionEmail, 'choix'>>();
  // Détail de la carte des personas (05/12) : l'assistant prend le nom du
  // bouton qui l'ouvre.
  const [titreDeLAssistant, setTitreDeLAssistant] = useState('Brancher mes mails');
  const [aDeconnecter, setADeconnecter] = useState<api.EmailAccount | null>(null);
  const [showAccountMenu, setShowAccountMenu] = useState(false);
  const [showSignatureEditor, setShowSignatureEditor] = useState(false);
  const [triMultiBoitesOuvert, setTriMultiBoitesOuvert] = useState(false);
  const [enAttenteOuvert, setEnAttenteOuvert] = useState(false);
  const demonstration = useDemoStore((etat) => etat.enabled);
  const [reauthing, setReauthing] = useState(false);
  // Contrôle l'affichage du wizard indépendamment de isConnected.
  // Mis à false quand l'utilisateur clique la croix du wizard.
  // B-1436 : dans l'écran intégré, l'assistant ne s'ouvre plus d'office par-
  // dessus la vue (son voile cachait « Retour ») ; seulement sur demande
  // (« Brancher mes mails »). Le panneau modal classique garde l'ouverture.
  // B-1482 : l'assistant remplace l'état vide ; à sa fermeture, le bouton
  // « Configurer un compte » est remonté neuf et le focus tombait sur la page.
  const boutonConfigurerRef = useRef<HTMLButtonElement>(null);
  const rendreLeFocusAuBoutonRef = useRef(false);
  const [showSetupWizard, setShowSetupWizard] = useState(!standalone);
  const demandeConnexion = useDemandeDeConnexionEmail((etat) => etat.demande);
  useEffect(() => {
    if (!standalone || !demandeConnexion) return;
    useDemandeDeConnexionEmail.setState({ demande: null });
    setFournisseurInitial(demandeConnexion === 'choix' ? undefined : demandeConnexion);
    setTitreDeLAssistant(TITRE_PAR_DEMANDE[demandeConnexion]);
    setShowAddAccount(true);
  }, [standalone, demandeConnexion]);
  useEffect(() => {
    if (showSetupWizard || !rendreLeFocusAuBoutonRef.current) return;
    rendreLeFocusAuBoutonRef.current = false;
    boutonConfigurerRef.current?.focus();
  }, [showSetupWizard, accounts.length]);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const boutonMessageRef = useRef<HTMLButtonElement>(null);
  const boutonRetourRef = useRef<HTMLButtonElement>(null);
  const rechercheRef = useRef<HTMLInputElement>(null);
  const retourDemandeRef = useRef(false);
  const compositionPrecedente = useRef(isComposing);
  // Q1 de la carte des personas (Ludo, 05/12 à 19h10) : dans le volet de la
  // coque, la composition vit dans l'onglet Rédaction. La Boîte la demande
  // (Nouveau message, Répondre, Transférer, relance) et reste la Boîte.
  const redactionDansLesOnglets = dansLeVolet && standalone;
  const compositionRefusee = useEmailStore((etat) => etat.compositionRefusee);
  const demandeDeRedaction = useRef({ isComposing, compositionRefusee });
  useEffect(() => {
    const avant = demandeDeRedaction.current;
    demandeDeRedaction.current = { isComposing, compositionRefusee };
    if (!redactionDansLesOnglets) return;
    if ((isComposing && !avant.isComposing) || compositionRefusee !== avant.compositionRefusee) demanderLaRedaction();
  }, [isComposing, compositionRefusee, redactionDansLesOnglets]);
  const lectureCourante = Boolean(currentAccountId && currentMessageId);

  useEffect(() => {
    if (!enAttenteDemandee || (!standalone && !isEmailPanelOpen) || isComposing || loading) return;
    useEmailStore.setState({ enAttenteDemandee: false });
    if (accounts.length && !demonstration) setEnAttenteOuvert(true);
  }, [enAttenteDemandee, standalone, isEmailPanelOpen, isComposing, loading, accounts.length, demonstration]);

  useLayoutEffect(() => {
    const boutonMessage = boutonMessageRef.current;
    if (lectureCourante) {
      // En disposition compacte, le bouton d’origine vient d’être masqué.
      if (boutonMessage?.isConnected && !boutonMessage.getClientRects().length) {
        boutonRetourRef.current?.focus();
      }
    } else if (retourDemandeRef.current) {
      retourDemandeRef.current = false;
      if (boutonMessage?.isConnected) {
        boutonMessage.focus();
      } else {
        rechercheRef.current?.focus();
      }
    }
  }, [lectureCourante]);


  useLayoutEffect(() => {
    const compositionFermee = compositionPrecedente.current && !isComposing;
    compositionPrecedente.current = isComposing;
    if (!compositionFermee || document.activeElement !== document.body) return;
    const destination = lectureCourante ? boutonRetourRef.current : rechercheRef.current;
    destination?.focus();
  }, [isComposing, lectureCourante]);

  function ouvrirMessage(messageId: string, bouton: HTMLButtonElement) {
    boutonMessageRef.current = bouton;
    setCurrentMessage(messageId);
  }

  function revenirALaListe() {
    retourDemandeRef.current = true;
    setCurrentMessage(null);
  }

  // Q2 des personas (Ludo, 05/12 à 19h10) : dans un message ouvert, Échap
  // revient d'abord à la liste (le focus retourne au message), puis ferme le
  // volet au second appui. Le geste décline quand le focus est ailleurs : dans
  // une fenêtre posée par-dessus (palette, fiche des raccourcis, brouillon) ou
  // hors du Mail ; la cascade de la coque reprend alors la main.
  useEffect(() => {
    if (!lectureCourante || isComposing) return;
    return pushEscapeHandler(() => {
      const actif = document.activeElement;
      const dansLeMail = !actif || actif === document.body
        || (actif.closest('[data-testid="email-panel"], [data-testid="volet-de-vue"]') !== null && actif.closest('[role="dialog"], [role="alertdialog"]') === null);
      if (!dansLeMail) return false;
      retourDemandeRef.current = true;
      setCurrentMessage(null);
    });
  }, [lectureCourante, isComposing, setCurrentMessage]);


  // Load accounts on mount/open (standalone ou modal)
  useEffect(() => {
    if (standalone || isEmailPanelOpen) {
      loadAccounts();
      // Forcer le rechargement des messages à chaque ouverture du panel
      triggerRefresh();
    }
  }, [standalone, isEmailPanelOpen]);

  async function loadAccounts() {
    const lecture = Symbol();
    lectureComptesRef.current = lecture;
    // Si on a des données en cache, ne pas bloquer l'affichage
    if (!hasCachedAccounts) {
      setLoading(true);
    }
    setError(null);

    // Tenter de rafraîchir les comptes depuis l'API
    try {
      const status = await api.getEmailAuthStatus();
      if (lectureComptesRef.current !== lecture) return;
      setAccounts(status.accounts);
      const compte = compteCourantRef.current;
      if (compte && status.accounts.some((a) => a.id === compte)) {
        await loadLabels(compte);
      } else if (status.accounts.length > 0) {
        const premierCompte = status.accounts[0].id;
        compteCourantRef.current = premierCompte;
        setCurrentAccount(premierCompte);
        await loadLabels(premierCompte);
      }
    } catch (err) {
      if (lectureComptesRef.current !== lecture) return;
      console.error('Failed to load accounts from API:', err);

      // Fallback : utiliser les comptes déjà dans le store (cache localStorage)
      if (accounts.length > 0 && currentAccountId) {
        console.log('Using cached accounts and labels');
        // Labels et messages sont aussi en cache via le store persist
      } else {
        setError('Impossible de charger les comptes email');
      }
    } finally {
      if (lectureComptesRef.current === lecture) setLoading(false);
    }
  }

  function lectureEstCourante(accountId: string, lecture: symbol | null): boolean {
    return lecture === lectureDossiersRef.current && accountId === compteCourantRef.current;
  }

  // Une lecture peut encore arriver après un aller-retour entre deux boîtes.
  async function loadLabels(accountId: string): Promise<boolean> {
    const lecture = Symbol();
    lectureDossiersRef.current = lecture;
    try {
      const labelsData = await api.listEmailLabels(accountId);
      if (!lectureEstCourante(accountId, lecture)) return false;
      setLabels(labelsData);
      setNeedsReauth(false);
      return true;
    } catch (err: any) {
      if (!lectureEstCourante(accountId, lecture)) return false;
      console.error('Failed to load labels:', err);
      // Détecter si c'est un problème de token expiré
      if ((err instanceof ApiError && err.status === 401) || err?.message?.includes('401') || err?.message?.includes('token') || err?.message?.includes('expired')) {
        setNeedsReauth(true);
      }
      return false;
    }
  }

  async function handleSync() {
    if (!currentAccountId) {
      setError('Aucun compte email configuré. Ajoute un compte dans les paramètres.');
      return;
    }
    setSyncing(true);
    try {
      const chargement = loadLabels(currentAccountId);
      const lecture = lectureDossiersRef.current;
      const ok = await chargement;
      if (!lectureEstCourante(currentAccountId, lecture)) return;
      if (!ok) {
        setError('Impossible de rafraîchir les dossiers. Vérifie la connexion du compte.');
        return;
      }
      triggerRefresh();
    } catch (err) {
      console.error('Failed to sync:', err);
      setError('Échec de la synchronisation');
    } finally {
      setSyncing(false);
    }
  }

  function handleCompose() {
    setIsComposing(true);
  }

  function handleAddAccountComplete() {
    setShowAddAccount(false);
    setFournisseurInitial(undefined);
    setShowSetupWizard(true);
    // 0.93 : la boîte se branche souvent au moment d'écrire. On revient à ce
    // mail, sans laisser la personne chercher l'onglet Rédaction.
    const reprendre = redactionDansLesOnglets && useEmailStore.getState().isComposing;
    void loadAccounts().then(() => { if (reprendre) demanderLaRedaction(); });
  }

  function switchAccount(accountId: string) {
    compteCourantRef.current = accountId;
    setCurrentAccount(accountId);
    setError(null);
    setShowAccountMenu(false);
    loadLabels(accountId);
  }

  function apresDeconnexion(id: string) {
    // Une réponse commencée avant le clic peut encore citer ce compte.
    lectureComptesRef.current = null;
    setLoading(false);
    setADeconnecter(null);
    setShowAccountMenu(false);
    const restantes = accounts.filter(c => c.id !== id);
    setAccounts(restantes);
    if (!restantes.length) {
      rendreLeFocusAuBoutonRef.current = true;
      setShowAddAccount(false);
      setShowSetupWizard(false);
    }
    if (compteCourantRef.current === id) {
      if (restantes.length) switchAccount(restantes[0].id);
      else {
        compteCourantRef.current = null;
        setCurrentAccount(null);
      }
    }
  }

  async function handleReauthorize() {
    if (!currentAccountId || reauthing) return;
    if (accounts.find((compte) => compte.id === currentAccountId)?.provider === 'microsoft') {
      setFournisseurInitial('microsoft');
      setTitreDeLAssistant('Reconnecter');
      setShowAddAccount(true);
      return;
    }
    setReauthing(true);

    try {
      const flow = await api.reauthorizeEmail(currentAccountId);

      // Ouvrir le navigateur
      try {
        await open(flow.auth_url);
      } catch {
        window.open(flow.auth_url, '_blank');
      }

      // Poller le status pour détecter quand le token est renouvelé
      let attempts = 0;
      const maxAttempts = 100; // ~5 min à 3s d'intervalle
      pollRef.current = setInterval(async () => {
        attempts++;
        if (attempts > maxAttempts) {
          if (pollRef.current) clearInterval(pollRef.current);
          setReauthing(false);
          return;
        }
        try {
          // Tester si les labels se chargent (= token valide)
          const compte = compteCourantRef.current;
          if (!compte) return;
          await api.listEmailLabels(compte);
          if (compte !== compteCourantRef.current) return;
          if (pollRef.current) clearInterval(pollRef.current);
          setNeedsReauth(false);
          setReauthing(false);
          // Recharger les données
          loadAccounts();
        } catch {
          // Pas encore réautorisé
        }
      }, 3000);
    } catch (err) {
      console.error('Reauthorize failed:', err);
      setReauthing(false);
    }
  }

  // Cleanup polling on unmount
  useEffect(() => {
    return () => {
      lectureDossiersRef.current = null;
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, []);

  // En mode standalone, le panel est toujours visible
  if (!standalone && !isEmailPanelOpen) return null;

  const currentAccount = accounts.find((a) => a.id === currentAccountId);
  const isConnected = accounts.length > 0;
  const questionDeconnexion = aDeconnecter && !demonstration && accounts.some(c => c.id === aDeconnecter.id && c.email === aDeconnecter.email)
    ? <ConfirmationDeconnexion compte={aDeconnecter} annuler={() => setADeconnecter(null)} terminer={() => apresDeconnexion(aDeconnecter.id)} />
    : null;
  const sansCompte = (
    <EtatVide className="flex-1 self-center" titre="Aucun compte email configuré" action={
      <Button ref={boutonConfigurerRef} variant="primary" size="sm" onClick={() => {
        rendreLeFocusAuBoutonRef.current = true;
        setTitreDeLAssistant('Configurer un compte');
        setShowSetupWizard(true);
      }}>Configurer un compte</Button>
    }>Connecte un compte Gmail, Microsoft ou IMAP/SMTP pour commencer.</EtatVide>
  );
  const boutonTri = accounts.length > 1 && !isComposing && (
    <Button variant="ghost" size="sm" onClick={() => setTriMultiBoitesOuvert(true)}>Suggestions de tri</Button>
  );
  const boutonEnAttente = !isComposing && !demonstration && (
    <Button variant="ghost" size="sm" onClick={() => setEnAttenteOuvert(true)}>En attente</Button>
  );
  function ouvrirBrouillonRelance(brouillon: BrouillonRelance): boolean {
    const courant = useEmailStore.getState();
    if (courant.isComposing || courant.draftSubject || courant.draftBody || courant.draftRecipients.length
        || !courant.accounts.some((compte) => compte.id === brouillon.account_id)) return false;
    switchAccount(brouillon.account_id);
    startComposing(brouillon.to_emails, brouillon.subject, brouillon.body_plain ?? brouillon.body_html ?? '');
    useEmailStore.setState({
      editingDraftId: brouillon.id, draftCc: brouillon.cc_emails, draftBcc: brouillon.bcc_emails,
      draftIsHtml: !brouillon.body_plain && Boolean(brouillon.body_html),
    });
    setEnAttenteOuvert(false);
    return true;
  }
  const dialogueEnAttente = enAttenteOuvert && isConnected && !isComposing && !demonstration && (
    <EnAttenteDialog suiviDemande={suiviDemande} onOuvrirBrouillon={ouvrirBrouillonRelance}
      onClose={() => { setEnAttenteOuvert(false); useEmailStore.setState({ suiviDemande: null }); }} />
  );
  const dialogueTri = triMultiBoitesOuvert && accounts.length > 1 && !isComposing && (
    <TriMultiBoitesDialog comptes={accounts} onClose={() => setTriMultiBoitesOuvert(false)}
      onOuvrir={(compteId, message) => {
        setCurrentAccount(compteId);
        startComposing(
          destinatairesDeReponse(message), objetDeReponse(message.subject),
          citerPourReponse(message), message.reply_to_emails ?? [], undefined, compteId, message.id,
        );
        setTriMultiBoitesOuvert(false);
      }} />
  );

  // Éditeur de signature (rendu via portail, partagé par les 2 modes de rendu)
  const signatureModal =
    showSignatureEditor && currentAccountId ? (
      <SignatureEditorModal
        accountId={currentAccountId}
        accountEmail={currentAccount?.email}
        onClose={() => setShowSignatureEditor(false)}
      />
    ) : null;

  // System labels
  const systemLabels = [
    { id: 'INBOX', name: 'Boîte de réception', icon: Inbox },
    { id: 'SENT', name: 'Envoyés', icon: Send },
    { id: 'DRAFT', name: 'Brouillons', icon: FileText },
    { id: 'STARRED', name: 'Favoris', icon: Star },
    { id: 'TRASH', name: 'Corbeille', icon: Trash2 },
  ];

  const compteImap = currentAccount?.provider === 'imap';
  const compteMicrosoft = currentAccount?.provider === 'microsoft';
  const afficherReconnexion = needsReauth && (currentAccount?.provider === 'gmail' || compteMicrosoft);
  if ((compteImap || compteMicrosoft) && labels.some((label) => label.systemLabels?.includes('SPAM'))) {
    systemLabels.push({ id: 'SPAM', name: 'Indésirables', icon: ShieldAlert });
  }

  const idDossierPersonnel = (id: string) => compteImap ? `imap:${id}` : id;

  const dossiersPersonnels = labels.filter((label) => label.type === 'user');
  const rubriques = [
    { value: '', label: 'Affichage par défaut' },
    ...systemLabels.map(({ id, name }) => ({ value: id, label: name })),
    ...dossiersPersonnels.map(({ id, name }) => ({ value: idDossierPersonnel(id), label: name })),
  ];

  const contenuBoite = (
    <div className="flex min-h-0 min-w-0 flex-1">
      {/* Les colonnes de 16 et 24 rem laissent au lecteur au moins 20 rem. */}
      <div className={`flex min-h-0 min-w-0 flex-1 flex-col @min-[60rem]:flex-none @min-[60rem]:flex-row ${lectureCourante ? '@max-[60rem]:hidden' : ''}`}>
        <div className="shrink-0 border-b border-border/30 p-3 @min-[60rem]:hidden">
          <Select
            aria-label="Rubrique"
            value={currentLabelId ?? ''}
            options={rubriques}
            onChange={(event) => setCurrentLabel(event.currentTarget.value || null)}
          />
        </div>
        <div className="hidden w-64 shrink-0 flex-col border-r border-border/30 @min-[60rem]:flex">
          <div className="flex-1 overflow-y-auto p-4 space-y-1">
            {systemLabels.map((label) => {
              const LabelIcon = label.icon;
              const isActive = currentLabelId === label.id;
              return (
                <button
                  key={label.id}
                  onClick={() => setCurrentLabel(label.id)}
                  className={`flex min-h-9 w-full items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    isActive
                      ? 'bg-accent-tint text-accent-cyan-ink'
                      : 'text-text-muted hover:bg-surface-2'
                  }`}
                >
                  <LabelIcon className="w-4 h-4 shrink-0" />
                  <span className="text-sm flex-1 text-left">{label.name}</span>
                </button>
              );
            })}

            {dossiersPersonnels.length > 0 && (
              <>
                <div className="h-px bg-border/30 my-3" />
                {dossiersPersonnels.map((label) => {
                  const dossier = idDossierPersonnel(label.id);
                  const isActive = currentLabelId === dossier;
                  return (
                    <button
                      key={label.id}
                      onClick={() => setCurrentLabel(dossier)}
                      className={`flex min-h-9 w-full items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                        isActive
                          ? 'bg-accent-tint text-accent-cyan-ink'
                          : 'text-text-muted hover:bg-surface-2'
                      }`}
                    >
                      <Archive className="w-4 h-4 shrink-0" />
                      <span className="min-w-0 flex-1 break-words text-left text-sm">{label.name}</span>
                    </button>
                  );
                })}
              </>
            )}
          </div>
        </div>
        {currentAccountId && (
          <EmailList accountId={currentAccountId} onOuvrirMessage={ouvrirMessage} rechercheRef={rechercheRef} />
        )}
      </div>
      {currentMessageId && currentAccountId ? (
        <EmailDetail
          accountId={currentAccountId}
          messageId={currentMessageId}
          boutonRetourRef={boutonRetourRef}
          onRetourListe={revenirALaListe}
        />
      ) : (
        <EtatVide className="hidden min-w-0 flex-1 self-center @min-[60rem]:block" titre="Sélectionne un message">
          Son contenu s’affiche ici. Les rubriques à gauche filtrent les messages.
        </EtatVide>
      )}
    </div>
  );

  // Mode standalone : pleine page sans modal.
  // flex-1 min-h-0 (PAS h-full) : le conteneur de vue contient aussi la
  // back-bar « Chat » ; h-full = 100 % du conteneur => le panneau débordait de
  // la hauteur de la back-bar et la barre d'actions du mail était rognée en
  // bas (« Générer une réponse » invisible, prouvé par repro 11/06/2026).
  if (standalone) {
    return (
      <div data-testid="email-panel" className="flex-1 min-h-0 flex flex-col bg-bg [@media(max-height:480px)]:overflow-y-auto">
        {/* Header ; dans le volet (0.90, lot 4), l'en-tête du volet porte déjà
            « Mail » : la vue garde le compte et ses commandes, sans titre. */}
        <div className={`flex flex-wrap items-center justify-between gap-3 border-b border-border ${dansLeVolet ? 'px-4 py-2' : 'px-6 py-4'}`}>
          <div className="flex items-center gap-3">
            {!dansLeVolet && (
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-accent-tint">
                <Mail className="w-5 h-5 text-accent" />
              </div>
            )}
            <div>
              {/* B-241 : la coque `PrototypeUnifiedViewCanvas` pose déjà le titre de
                  la vue, et en fait le nom accessible de la région. Ce libellé reste
                  visible mais n'est plus un titre : deux titres de même texte, c'est
                  un plan de page qui ment. */}
              {!dansLeVolet && <p className="text-lg font-semibold text-text">Mail</p>}
              {/* Sélecteur de compte */}
              {accounts.length > 1 ? (
                <div className="relative">
                  <button
                    onClick={() => setShowAccountMenu(!showAccountMenu)}
                    className="flex items-center gap-1 text-sm text-text-muted hover:text-accent-cyan-ink transition-colors"
                  >
                    {currentAccount?.email || 'Sélectionner'}
                    <ChevronDown className="w-3 h-3" />
                  </button>
                  {showAccountMenu && (
                    <div className={`absolute top-full left-0 mt-1 bg-surface border border-border/50 rounded-md shadow-xl py-1 ${Z_LAYER.DROPDOWN} min-w-[250px]`}>
                      {accounts.map((acc) => (
                        <div key={acc.id} className="flex items-center">
                          <button
                            onClick={() => switchAccount(acc.id)}
                            className={`flex-1 text-left px-3 py-2 text-sm hover:bg-border/20 transition-colors ${
                              acc.id === currentAccountId ? 'text-accent-cyan-ink bg-accent-tint' : 'text-text-muted'
                            }`}
                          >
                            {acc.email}
                          </button>
                          <button
                            disabled={demonstration} onClick={() => setADeconnecter(acc)}
                            className="min-h-9 min-w-9 px-2 py-2 text-sm text-text-muted transition-colors hover:bg-[var(--color-error-tint)] hover:text-error focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            title="Déconnecter ce compte"
                          >
                            <LogOut className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                      <div className="h-px bg-border/30 my-1" />
                      <button
                        onClick={() => { setShowAccountMenu(false); setTitreDeLAssistant('Ajouter un compte'); setShowAddAccount(true); }}
                        className="w-full text-left px-3 py-2 text-sm text-text-muted hover:bg-border/20 transition-colors flex items-center gap-2"
                      >
                        <UserPlus className="w-3.5 h-3.5" />
                        Ajouter un compte
                      </button>
                    </div>
                  )}
                </div>
              ) : currentAccount ? (
                <div className="flex items-center gap-2">
                  <p className="text-xs text-text-muted">{currentAccount.email}</p>
                  <button
                    disabled={demonstration} onClick={() => setADeconnecter(currentAccount)}
                    className="inline-flex min-h-9 min-w-9 items-center justify-center rounded-sm text-sm text-text-muted transition-colors hover:bg-[var(--color-error-tint)] hover:text-error focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    title="Déconnecter ce compte"
                  >
                    <LogOut className="w-3 h-3" />
                  </button>
                </div>
              ) : null}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 max-[840px]:basis-full">
            {isConnected && (
              <>
                <BoutonNouveau onClick={handleCompose}>Nouveau message</BoutonNouveau>
                <Button variant="ghost" size="sm" onClick={() => { setTitreDeLAssistant('Ajouter un compte'); setShowAddAccount(true); }} title="Ajouter un compte">
                  <UserPlus className="w-4 h-4" />
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowSignatureEditor(true)}
                  title="Signature email"
                  disabled={!currentAccountId}
                >
                  <PenLine className="w-4 h-4" />
                </Button>
                <Button variant="ghost" size="sm" onClick={handleSync} disabled={syncing} title="Rafraîchir les messages">
                  <RefreshCw className={`w-4 h-4 ${syncing ? 'animate-spin text-accent-cyan-ink' : ''}`} />
                  {syncing && <span className="ml-1 text-sm text-accent-cyan-ink">Sync...</span>}
                </Button>
                {boutonTri}
                {boutonEnAttente}
              </>
            )}
          </div>
        </div>

        {/* Bannière réautorisation */}
        {afficherReconnexion && (
          <Alerte
            ton="attention"
            className="rounded-sm border-x-0 border-t-0"
            icone={<AlertTriangle className="h-4 w-4 text-warning" />}
            action={<Button
              variant="ghost"
              size="sm"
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
            </Button>}
          >{compteMicrosoft
            ? 'Reconnecte ton compte Microsoft pour accéder à ton courrier.'
            : 'Connexion Gmail expirée. Reconnecte-toi pour continuer.'}</Alerte>
        )}

        {/* Content */}
        {/* En fenêtre basse, laisser défiler le compte avec la liste pour
            que la ligne qui reçoit le focus puisse apparaître en entier. */}
        <div className={`@container flex min-h-0 flex-1 overflow-hidden ${isConnected && !lectureCourante && !isComposing && !showAddAccount ? '[@media(max-height:480px)]:min-h-72' : ''}`}>
          {loading ? (
            <div className="flex-1 flex items-center justify-center">
              <Spinner taille="zone" className="text-accent-cyan-ink" />
            </div>
          ) : error ? (
            <div className="flex flex-1 items-center justify-center p-4"><Alerte action={<Button variant="secondary" size="sm" onClick={loadAccounts}>Réessayer</Button>}>{error}</Alerte></div>
          ) : (!isConnected && showSetupWizard) || showAddAccount ? (
            <div className="flex-1">
              <EmailSetupWizard
                key={fournisseurInitial}
                fournisseurInitial={fournisseurInitial}
                titre={titreDeLAssistant}
                onComplete={handleAddAccountComplete}
                onCancel={() => {
                  setShowAddAccount(false);
                  setFournisseurInitial(undefined);
                  setShowSetupWizard(false);
                }}
              />
            </div>
          ) : !isConnected ? (
            sansCompte
          ) : isComposing && !redactionDansLesOnglets ? (
            <EmailCompose />
          ) : (
            <div className="flex min-h-0 min-w-0 flex-1 flex-col">
              {isComposing && (
                <div className="mx-4 mt-3 flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface px-3 py-2 text-sm text-text">
                  <p role="status">Une rédaction est en cours dans l’onglet Rédaction.</p>
                  <Button variant="secondary" size="sm" onClick={demanderLaRedaction}>Reprendre la rédaction</Button>
                </div>
              )}
              {dernierEnvoi && <RecuDuDernierEnvoi key={dernierEnvoi.cle} envoi={dernierEnvoi} />}
              {contenuBoite}
            </div>
          )}
        </div>
        {questionDeconnexion}
        {signatureModal}
        {dialogueTri}
        {dialogueEnAttente}
      </div>
    );
  }

  // Mode modal (comportement original)
  return (
    <div data-testid="email-panel" className={`fixed inset-0 ${Z_LAYER.MODAL} flex items-center justify-center p-4`}>
      {/* Backdrop */}
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={toggleEmailPanel}
      />

      {/* Panel */}
      <motion.div
        role="dialog"
        aria-modal="true"
        aria-label="Mail"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="relative bg-surface border border-border rounded-md shadow-2xl w-full max-w-7xl h-[90vh] flex flex-col overflow-hidden"
      >
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-full bg-accent-tint">
              <Mail className="w-5 h-5 text-accent" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-text">Mail</h2>
              {/* Sélecteur de compte */}
              {accounts.length > 1 ? (
                <div className="relative">
                  <button
                    onClick={() => setShowAccountMenu(!showAccountMenu)}
                    className="flex items-center gap-1 text-sm text-text-muted hover:text-accent-cyan-ink transition-colors"
                  >
                    {currentAccount?.email || 'Sélectionner'}
                    <ChevronDown className="w-3 h-3" />
                  </button>
                  {showAccountMenu && (
                    <div className={`absolute top-full left-0 mt-1 bg-surface border border-border/50 rounded-md shadow-xl py-1 ${Z_LAYER.DROPDOWN} min-w-[250px]`}>
                      {accounts.map((acc) => (
                        <div key={acc.id} className="flex items-center">
                          <button
                            onClick={() => switchAccount(acc.id)}
                            className={`flex-1 text-left px-3 py-2 text-sm hover:bg-border/20 transition-colors ${
                              acc.id === currentAccountId ? 'text-accent-cyan-ink bg-accent-tint' : 'text-text-muted'
                            }`}
                          >
                            {acc.email}
                          </button>
                          <button
                            disabled={demonstration} onClick={() => setADeconnecter(acc)}
                            className="min-h-9 min-w-9 px-2 py-2 text-sm text-text-muted transition-colors hover:bg-[var(--color-error-tint)] hover:text-error focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            title="Déconnecter ce compte"
                          >
                            <LogOut className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                      <div className="h-px bg-border/30 my-1" />
                      <button
                        onClick={() => { setShowAccountMenu(false); setTitreDeLAssistant('Ajouter un compte'); setShowAddAccount(true); }}
                        className="w-full text-left px-3 py-2 text-sm text-text-muted hover:bg-border/20 transition-colors flex items-center gap-2"
                      >
                        <UserPlus className="w-3.5 h-3.5" />
                        Ajouter un compte
                      </button>
                    </div>
                  )}
                </div>
              ) : currentAccount ? (
                <div className="flex items-center gap-2">
                  <p className="text-xs text-text-muted">{currentAccount.email}</p>
                  <button
                    disabled={demonstration} onClick={() => setADeconnecter(currentAccount)}
                    className="inline-flex min-h-9 min-w-9 items-center justify-center rounded-sm text-sm text-text-muted transition-colors hover:bg-[var(--color-error-tint)] hover:text-error focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    title="Déconnecter ce compte"
                  >
                    <LogOut className="w-3 h-3" />
                  </button>
                </div>
              ) : null}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 max-[840px]:basis-full">
            {isConnected && (
              <>
                <BoutonNouveau onClick={handleCompose}>Nouveau message</BoutonNouveau>
                <Button variant="ghost" size="sm" onClick={() => { setTitreDeLAssistant('Ajouter un compte'); setShowAddAccount(true); }} title="Ajouter un compte">
                  <UserPlus className="w-4 h-4" />
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowSignatureEditor(true)}
                  title="Signature email"
                  disabled={!currentAccountId}
                >
                  <PenLine className="w-4 h-4" />
                </Button>
                <Button variant="ghost" size="sm" onClick={handleSync} disabled={syncing} title="Rafraîchir les messages">
                  <RefreshCw className={`w-4 h-4 ${syncing ? 'animate-spin text-accent-cyan-ink' : ''}`} />
                  {syncing && <span className="ml-1 text-sm text-accent-cyan-ink">Sync...</span>}
                </Button>
                {boutonTri}
                {boutonEnAttente}
              </>
            )}
            <Button
              variant="ghost"
              size="icon"
              onClick={toggleEmailPanel}
              aria-label="Fermer la messagerie"
            >
              <X className="w-5 h-5 text-text-muted" />
            </Button>
          </div>
        </div>

        {/* Bannière réautorisation */}
        {afficherReconnexion && (
          <Alerte
            ton="attention"
            className="rounded-sm border-x-0 border-t-0"
            icone={<AlertTriangle className="h-4 w-4 text-warning" />}
            action={<Button
              variant="ghost"
              size="sm"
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
            </Button>}
          >{compteMicrosoft
            ? 'Reconnecte ton compte Microsoft pour accéder à ton courrier.'
            : 'Connexion Gmail expirée. Reconnecte-toi pour continuer.'}</Alerte>
        )}

        {/* Content */}
        <div className="@container flex min-h-0 flex-1 overflow-hidden">
          {loading ? (
            <div className="flex-1 flex items-center justify-center">
              <Spinner taille="zone" className="text-accent-cyan-ink" />
            </div>
          ) : error ? (
            <div className="flex flex-1 items-center justify-center p-4"><Alerte action={<Button variant="secondary" size="sm" onClick={loadAccounts}>Réessayer</Button>}>{error}</Alerte></div>
          ) : (!isConnected && showSetupWizard) || showAddAccount ? (
            <div className="flex-1">
              <EmailSetupWizard
                key={fournisseurInitial}
                fournisseurInitial={fournisseurInitial}
                titre={titreDeLAssistant}
                onComplete={handleAddAccountComplete}
                onCancel={() => {
                  setShowAddAccount(false);
                  setFournisseurInitial(undefined);
                  setShowSetupWizard(false);
                  if (!showAddAccount) toggleEmailPanel();
                }}
              />
            </div>
          ) : !isConnected ? (
            sansCompte
          ) : isComposing ? (
            <EmailCompose />
          ) : (
            <div className="flex min-h-0 min-w-0 flex-1 flex-col">
              {dernierEnvoi && <RecuDuDernierEnvoi key={dernierEnvoi.cle} envoi={dernierEnvoi} />}
              {contenuBoite}
            </div>
          )}
        </div>
      </motion.div>
      {questionDeconnexion}
      {signatureModal}
      {dialogueTri}
      {dialogueEnAttente}
    </div>
  );
}
