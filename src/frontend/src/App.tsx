import { useLayoutEffect, useEffect, useState, useCallback, useRef, lazy, Suspense } from 'react';
import { MotionConfig } from 'framer-motion';
import { CommonToolConfirmationLayer } from './components/app/CommonToolConfirmationLayer';
import { PrototypeExternalActionConfirmationProvider } from './components/app/ExternalActionConfirmation';
import { ActionPanel } from './components/actions';
import { Notifications } from './components/ui/Notifications';
import { FournisseurMiseAJour } from './components/ui/FournisseurMiseAJour';
import { UpdateBanner } from './components/ui/UpdateBanner';
import { SidecarStatusBanner } from './components/ui/SidecarStatusBanner';
import { GlobalErrorBoundary } from './components/ui/GlobalErrorBoundary';
import { useHealthCheck } from './hooks/useHealthCheck';
import { useAvisReglagesBot } from './hooks/useAvisReglagesBot';
import { useRappelCourrier } from './hooks/useRappelCourrier';
import { useAlertesDemandees } from './hooks/useAlertesDemandees';
import { useFontSize, useAccessibilityStore } from './stores/accessibilityStore';
import { usePanelStore } from './stores/panelStore';
import { prefersReducedMotion, onReducedMotionChange } from './lib/accessibility';
import * as api from './services/api';
import { AuthentificationNavigateurImpossible } from './services/api/core';
import { useAccessibilityRoot } from './hooks/useAccessibilityRoot';
import { isolateDataProfilePersistence } from './lib/profileStorageIsolation';
import { DemandeReportee, installerVerification } from './lib/demandeInteractive';
import { preversionMistral } from './lib/catalogueModeles';
import { ChoixMistral } from './components/llm/ChoixMistral';
import { RelireAccord } from './components/onboarding/RelireAccord';
import { EcranDeChargement } from './components/EcranDeChargement';

// Lazy-loaded : ecrans non-critiques (UltraJury perf)
const OnboardingWizard = lazy(() => import('./components/onboarding').then(m => ({ default: m.OnboardingWizard })));
const SplashScreen = lazy(() => import('./components/SplashScreen').then(m => ({ default: m.SplashScreen })));
const ConversationCanvasPrototype = lazy(() =>
  import('./components/prototype/ConversationCanvasPrototype').then(m => ({ default: m.ConversationCanvasPrototype }))
);

// Mode production Tauri (sidecar actif) : on attend que le backend soit prêt
const IS_TAURI_PRODUCTION = '__TAURI__' in window && !import.meta.env.DEV;

function Rappels({ actif }: { actif: boolean }) {
  useRappelCourrier(actif);
  useAlertesDemandees(actif);
  useAvisReglagesBot(actif);
  return null;
}

// Phase 1 (revue produit) : plus de fenêtres-panels détachées. Email/Agenda/Tâches/
// Factures/CRM/Mémoire sont des vues/panneaux de la fenêtre principale (content-swap).

function ApplicationBootstrap() {
  // B-805 / B-821 : le filet de démarrage (public/demarrage-filet.js) attend ce
  // drapeau ; posé ici, au montage réel, et non avant createRoot (un App qui
  // lèverait au premier rendu laissait le drapeau vrai et le filet muet).
  useEffect(() => {
    (window as unknown as { __thereseMonte?: boolean }).__thereseMonte = true;
  }, []);

  const [backendReady, setBackendReady] = useState(!IS_TAURI_PRODUCTION);
  const [isReady, setIsReady] = useState(false);
  const [preversion, setPreversion] = useState<string | null>(null);
  const [demande, setDemande] = useState<{ modele: string; independant: boolean; terminer: (choisi?: string) => void } | null>(null);
  useLayoutEffect(() => {
    let actif = true;
    let annuler: (() => void) | undefined;
    const retirer = installerVerification(async (signal, explicite) => {
      // Relire la destination effective, y compris si elle vient de changer.
      const cfg = await api.getLLMConfig({ sansCatalogue: true });
      const principal = preversionMistral(cfg.provider, cfg.model);
      const modele = explicite ?? principal;
      const refus = new DemandeReportee();
      if (!actif || signal?.aborted) throw refus;
      if (!modele || cfg.choix_mistral_fait) return;
      if (annuler) throw refus;
      return new Promise<string>((resolve, reject) => {
        function fermer() { terminer(); }
        function terminer(choisi?: string) {
          signal?.removeEventListener('abort', fermer);
          annuler = undefined;
          if (actif) setDemande(null);
          if (choisi) resolve(choisi);
          else reject(refus);
        }
        annuler = fermer;
        signal?.addEventListener('abort', fermer);
        setDemande({ modele, independant: modele !== principal, terminer });
      });
    });
    return () => {
      actif = false;
      retirer();
      annuler?.();
    };
  }, []);
  const [servicesARevoir, setServicesARevoir] = useState<string[]>([]);
  const [showOnboarding, setShowOnboarding] = useState(false);
  const [checkingOnboarding, setCheckingOnboarding] = useState(true);
  const lienEvitement = useRef<HTMLAnchorElement>(null);
  const focusAccueilApresConfiguration = useRef(false);
  // B-517 : un cloisonnement de profil impossible bloque le démarrage.
  const [erreurDeCloisonnement, setErreurDeCloisonnement] = useState<string | null>(null);
  const [erreurDAuthentification, setErreurDAuthentification] = useState<string | null>(null);

  // Accessibilite : taille de police et contraste eleve
  const fontSize = useFontSize();
  const highContrast = useAccessibilityStore((state) => state.highContrast);
  const theme = useAccessibilityStore((state) => state.theme);
  const setReduceMotion = useAccessibilityStore((state) => state.setReduceMotion);
  // US-013 : MotionConfig global
  const reduceMotion = useAccessibilityStore((state) => state.reduceMotion);
  useAccessibilityRoot(fontSize, reduceMotion);

  // Refonte DA : applique le theme clair/sombre sur <html> pour que tout le
  // document (body, #root, chrome de fenetre) suive les variables de couleur.
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  // Le contraste élevé était posé sur un <div> interne uniquement. Les modales
  // rendues par portail sous document.body sortaient de cet arbre CSS et
  // gardaient la palette du thème courant : configuration d'un compte e-mail,
  // générateur de réponse, éditeur de signature. Il suit <html> comme le thème.
  useEffect(() => {
    if (highContrast) document.documentElement.setAttribute('data-high-contrast', 'true');
    else document.documentElement.removeAttribute('data-high-contrast');
  }, [highContrast]);

  // 0.44 : contrôle de génération du manifeste de capacités. Le bundle
  // frontend et le binaire sidecar embarquent chacun leur exemplaire du même
  // fichier canonique ; s'ils ont été packagés à des moments différents, l'aide
  // et le catalogue mentiraient sur ce que le backend sait faire. Le contrôle
  // signale (console), il ne bloque jamais le démarrage.
  //
  // Gardé par `backendReady` (seconde passe de revue) : lancé au montage, il
  // partait avant que le sidecar ne réponde, l'auth échouait en silence et le
  // 401 devenait « cohérent » — sans jamais recommencer. L'attente du jeton
  // et le réessai borné vivent dans `controlerGenerationAuDemarrage`, testés.
  // Attendre aussi la fin de la vérification du profil. Quand le dossier
  // change, la page sortante se recharge et interromprait cette requête.
  useEffect(() => {
    if (!backendReady || checkingOnboarding) return;
    void (async () => {
      const { controlerGenerationAuDemarrage } = await import('./lib/capacites/generation');
      try {
        await controlerGenerationAuDemarrage();
      } catch (err) {
        // Le refus web est déjà présenté par le parcours principal de démarrage.
        if (!(err instanceof AuthentificationNavigateurImpossible)) throw err;
      }
    })();
  }, [backendReady, checkingOnboarding]);

  // US-012 : Detecter la preference systeme reduced-motion au premier lancement
  // et synchroniser avec le store. Ecoute aussi les changements en temps reel.
  useEffect(() => {
    // Initialiser avec la preference systeme si le store n'a pas ete modifie manuellement
    const stored = localStorage.getItem('therese-accessibility');
    if (!stored) {
      // Premier lancement : utiliser la preference systeme
      setReduceMotion(prefersReducedMotion());
    }

    // Ecouter les changements systeme en temps reel
    const unsubscribe = onReducedMotionChange((reduced) => {
      setReduceMotion(reduced);
    });

    return unsubscribe;
  }, [setReduceMotion]);

  // Health check du backend (seulement quand le backend est confirme pret)
  useHealthCheck(backendReady);

  // Callback quand le SplashScreen détecte le backend prêt
  const handleBackendReady = useCallback(() => {
    setBackendReady(true);
  }, []);

  // SEC-010: Initialize auth token at startup then check onboarding
  // (seulement quand le backend est prêt)
  useEffect(() => {
    if (!backendReady) return;

    // Le mode strict remet l’effet en place au montage. La séquence périmée
    // s’arrête avant de lire les accords pendant un changement de profil.
    let actif = true;

    async function initAndCheckOnboarding() {
      // Retry loop : le backend peut mettre un instant à démarrer
      const maxRetries = 5;
      for (let attempt = 1; actif && attempt <= maxRetries; attempt++) {
        try {
          // Récupérer le token de session
          await api.initializeAuth();
          if (!actif) return;

          // B-311/B-312 : le webview Tauri partage son localStorage entre les
          // lancements, meme quand THERESE_DATA_DIR change. Identifier le
          // profil backend avant de monter l'interface ; si le dossier a
          // change, purger les caches metier puis recharger des stores vierges.
          const stats = await api.getStats();
          if (!actif) return;
          // B-517 : cette exception est déterministe (dossier de données vide ou
          // illisible), un nouvel essai identique ne la résout pas, et démarrer
          // sans cloison mélangerait les données de deux profils. On s'arrête.
          let isolation: ReturnType<typeof isolateDataProfilePersistence>;
          try {
            isolation = isolateDataProfilePersistence(stats.data_dir, {
              reload: () => window.location.reload(),
            });
          } catch (err) {
            console.error('Cloisonnement du profil impossible :', err);
            setErreurDeCloisonnement(
              'Le dossier de données de ce profil n’a pas pu être identifié ou isolé.'
            );
            return;
          }
          if (isolation === 'switched') return;

          // Correctifs 0.83 : une synchronisation des accords en échec ne bloque
          // jamais le démarrage. Le cache local reste tel quel (rien de perdu ni
          // de réactivé), le moteur revérifie l'accord avant chaque envoi, et la
          // reprise est retentée au démarrage suivant. Avant, l'exception faisait
          // échouer la tentative entière, relancée cinq fois, puis la
          // vérification de mise en route était sautée.
          const { synchroniserConsentements } = await import('./lib/consentSync');
          if (!actif) return;
          let anciensAccords: string[] = [];
          try {
            anciensAccords = await synchroniserConsentements();
          } catch (err) {
            if (actif) console.warn('Synchronisation des accords reportée au prochain démarrage :', err);
          }

          if (!actif) return;

          // Vérifier le statut onboarding
          const status = await api.getOnboardingStatus();
          if (!actif) return;
          if (status.completed && !status.accord_messages_4_lu) setServicesARevoir(anciensAccords);
          if (status.completed) setPreversion(status.preversion_mistral ?? null);
          setShowOnboarding(!status.completed);
          setCheckingOnboarding(false);
          return;
        } catch (err) {
          if (!actif) return;
          if (err instanceof AuthentificationNavigateurImpossible) {
            setErreurDAuthentification(err.message);
            return;
          }
          console.warn(`Tentative ${attempt}/${maxRetries} échouée:`, err);
          if (attempt < maxRetries) {
            // Attendre un peu plus à chaque tentative
            await new Promise(resolve => setTimeout(resolve, attempt * 500));
          }
        }
      }

      // Si toutes les tentatives echouent : NE PAS montrer l'onboarding
      // pour eviter d'ecraser une DB existante (BUG perte de donnees v0.6.2)
      if (!actif) return;
      console.error('Impossible de verifier le statut onboarding apres 5 tentatives');
      setShowOnboarding(false);
      setCheckingOnboarding(false);
    }

    void initAndCheckOnboarding();
    return () => {
      actif = false;
    };
  }, [backendReady]);

  useEffect(() => {
    // Ready once onboarding check is complete
    if (!checkingOnboarding) {
      setIsReady(true);
    }
  }, [checkingOnboarding]);

  function handleOnboardingComplete() {
    focusAccueilApresConfiguration.current = true;
    setShowOnboarding(false);
    localStorage.setItem('therese-onboarding-done', 'true');
    // B-214 : le canevas d'accueil est monté À CÔTÉ de l'assistant, pas à sa
    // place. Il ne se remonte donc pas quand l'assistant se ferme, et sa seule
    // porte de rafraîchissement est cet évènement (écouteur du 27/07, F6).
    // Sans lui, l'écran qui suit la configuration saluait « Bonjour. » avec le
    // profil d'avant — vide — jusqu'au prochain rechargement de la fenêtre.
    window.dispatchEvent(new CustomEvent('therese:profile-updated'));
  }

  useEffect(() => {
    if (showOnboarding || !focusAccueilApresConfiguration.current) return;
    focusAccueilApresConfiguration.current = false;
    // Le dialogue des réglages reçoit son propre focus si la personne l'a ouvert.
    if (usePanelStore.getState().showSettings) return;
    document.querySelector<HTMLElement>('#main-content h1')?.focus({ preventScroll: true });
  }, [showOnboarding]);

  // Fallback de chargement pour les composants lazy
  const lazyFallback = <EcranDeChargement />;

  // En production Tauri : SplashScreen pendant le démarrage du sidecar
  if (!backendReady) {
    return (
      <Suspense fallback={lazyFallback}>
        <SplashScreen onReady={handleBackendReady} />
      </Suspense>
    );
  }

  if (erreurDAuthentification) {
    return (
      <div className="h-screen w-screen bg-bg flex items-center justify-center p-8">
        <div role="alert" className="max-w-lg rounded-md border border-error/40 bg-[var(--color-error-tint)] p-6 text-center">
          <h1 className="text-lg font-semibold text-error">Authentification impossible</h1>
          <p className="mt-2 text-sm text-text">{erreurDAuthentification}</p>
          <button type="button" onClick={() => window.location.reload()} className="mt-4 rounded-md border border-error px-3 py-2 text-sm font-semibold text-error">
            Relancer
          </button>
        </div>
      </div>
    );
  }

  if (erreurDeCloisonnement) {
    return (
      <div className="h-screen w-screen bg-bg flex items-center justify-center p-8">
        <div role="alert" className="max-w-lg rounded-md border border-error/40 bg-[var(--color-error-tint)] p-6 text-center">
          <h1 className="text-lg font-semibold text-error">Cloisonnement du profil impossible</h1>
          <p className="mt-2 text-sm text-text">
            THÉRÈSE ne démarre pas sans isoler les données de ce profil : elles pourraient
            se mélanger avec celles d’un autre dossier de travail.
          </p>
          <p className="mt-2 text-xs text-text-muted">{erreurDeCloisonnement}</p>
          <button type="button" onClick={() => window.location.reload()} className="mt-4 rounded-md border border-error px-3 py-2 text-sm font-semibold text-error">
            Relancer
          </button>
        </div>
      </div>
    );
  }

  if (!isReady) {
    return <EcranDeChargement />;
  }

  return (
    <GlobalErrorBoundary>
      {/* US-013 : MotionConfig global - reduceMotion (réglage utilisateur)
          coupe TOUTES les animations framer-motion d'un coup ; 'user' suit
          prefers-reduced-motion système. Complété par le @media CSS. */}
      <MotionConfig reducedMotion={reduceMotion ? 'always' : 'user'}>
      <div
        className="relative h-screen w-screen bg-bg text-text overflow-hidden"
        data-testid="app-main"
        data-theme={theme}
        data-high-contrast={highContrast ? 'true' : undefined}
      >
        {/* Le lien d’évitement précède les actions des bandeaux au clavier. */}
        <a
          ref={lienEvitement}
          href="#main-content"
          className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:p-3 focus:bg-accent-fill focus:text-accent-ink focus:rounded-sm"
        >
          Aller au contenu principal
        </a>
        <UpdateBanner surFermetureAuClavier={() => lienEvitement.current?.focus({ preventScroll: true })} />
        <SidecarStatusBanner />
        <Suspense fallback={<div className="h-screen w-screen bg-bg" />}>
          <PrototypeExternalActionConfirmationProvider>
            <ConversationCanvasPrototype />
            {/* La navigation doit être montée avant que le rappel soit cliquable. */}
            <Rappels actif={!showOnboarding} />
          </PrototypeExternalActionConfirmationProvider>
        </Suspense>

        {/* Le suivi des actions appartient à la coquille commune. Une action
            lancée depuis l’interface unifiée reste donc visible sans bascule. */}
        <ActionPanel />

        {/* Les confirmations sensibles appartiennent à la coquille commune :
            elles restent visibles quelle que soit l'interface active. */}
        <CommonToolConfirmationLayer />
        <Notifications />
        {servicesARevoir.length > 0
          ? <RelireAccord services={servicesARevoir} onFermer={() => setServicesARevoir([])} />
          : preversion ? <ChoixMistral demarrage modele={preversion}
              onFermer={() => setPreversion(null)} onChoix={() => setPreversion(null)} />
          : demande && <ChoixMistral modele={demande.modele} independant={demande.independant}
              onFermer={() => demande.terminer()} onChoix={demande.terminer} />}
        <Suspense fallback={null}>
          <OnboardingWizard
            isOpen={showOnboarding}
            onComplete={handleOnboardingComplete}
          />
        </Suspense>
      </div>
      </MotionConfig>
    </GlobalErrorBoundary>
  );
}

function App() {
  return (
    <FournisseurMiseAJour>
      <ApplicationBootstrap />
    </FournisseurMiseAJour>
  );
}

export default App;
