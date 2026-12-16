/**
 * THERESE v2 - Onboarding Wizard
 *
 * Full-screen modal wizard for first-time setup.
 */

import { useState, useEffect, useRef, useCallback } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Check, Minus } from '../../lib/icones';
import { doitEffacerLeChoixDeServiceIa, etatDeLEtape } from '../../lib/onboardingEtapes';
import { getCurrentWindow } from '@tauri-apps/api/window';
import { WelcomeStep } from './WelcomeStep';
import { ProfileStep } from './ProfileStep';
import { LLMStep } from './LLMStep';
import { SecurityStep } from './SecurityStep';
import { CompleteStep } from './CompleteStep';
import type { LLMProvider } from '../../services/api';
import { Z_LAYER } from '../../styles/z-layers';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { echapPendantLaMiseEnRoute } from './echapMiseEnRoute';
import { isMacPlatform } from '../../lib/platform';
import * as api from '../../services/api';

interface OnboardingWizardProps {
  isOpen: boolean;
  onComplete: () => void;
}

const STEPS = [
  { id: 'welcome', title: 'Bienvenue' },
  { id: 'profile', title: 'Profil' },
  { id: 'llm', title: 'Service d’IA' },
  { id: 'security', title: 'Sécurité' },
  { id: 'complete', title: 'Terminé' },
];

export function OnboardingWizard({ isOpen, onComplete }: OnboardingWizardProps) {
  const [currentStep, setCurrentStep] = useState(0);
  const [direction, setDirection] = useState(1); // 1 = forward, -1 = backward
  const [destinationCompte, setDestinationCompte] = useState<string>();
  const [configuredProvider, setConfiguredProvider] = useState<LLMProvider | null>(null);
  // B-199 : « Configurer plus tard » est un choix distinct de « rien encore ».
  const [profilConfigure, setProfilConfigure] = useState(false);
  const [llmSkipped, setLlmSkipped] = useState(false);
  /** #162 : « plus tard » choisi, mais l'effacement au serveur a échoué : le fournisseur reste actif. */
  const [serviceIaConserve, setServiceIaConserve] = useState<LLMProvider | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  /** Revue Grok 0.70.0 (P1) : l'achèvement de l'étape IA attend le serveur ; un second appel pendant l'attente est ignoré. */
  const achevementIaEnCoursRef = useRef(false);
  /** B-1342 : le conteneur défilant survit aux étapes ; chacune s'ouvre en haut. */
  const contenuRef = useRef<HTMLDivElement>(null);
  const etapeMonteeRef = useRef<number | null>(null);
  const focaliserTitreEtape = useCallback((contenu: HTMLDivElement | null) => {
    if (!contenu || etapeMonteeRef.current === currentStep) return;
    const premiereEtape = etapeMonteeRef.current === null;
    etapeMonteeRef.current = currentStep;
    // À l’ouverture, le piège de focus présente le dialogue. Ensuite, le
    // titre de la nouvelle étape prend le relais quand son contenu est monté.
    if (premiereEtape) return;
    const titre = contenu.querySelector('h2');
    if (titre) {
      titre.tabIndex = -1;
      titre.setAttribute('aria-describedby', 'onboarding-etape-courante');
      titre.focus({ preventScroll: true });
    }
  }, [currentStep]);

  // Window controls
  const handleMinimize = () => getCurrentWindow().minimize();
  const handleMaximize = () => getCurrentWindow().toggleMaximize();
  const handleClose = () => getCurrentWindow().close();
  // 01/09 : Echap etait branche sur handleClose, donc sur la fermeture de la
  // FENETRE. Le geste reflexe de fermer une boite quittait THERESE au tout
  // premier contact. Il recule desormais d'une etape, et ne fait rien sur la
  // premiere.
  useDialogFocusTrap(dialogRef, {
    active: isOpen,
    onEscape: () => echapPendantLaMiseEnRoute({ etape: currentStep, reculer: goBack }),
    isolateBackground: true,
  });

  // BUG-traffic-lights : afficher les traffic lights uniquement sur macOS
  // (détection centralisée dans lib/platform.ts depuis la revue 0.40)
  const isMac = isMacPlatform();
  // Sur Windows + Linux : tauri.conf.json a decorations:false → pas de barre de titre native
  // On affiche un bouton fermer minimaliste pour que la fenêtre soit fermable
  const isDesktopNonMac = typeof navigator !== 'undefined' && !isMac;

  // Reset on open
  useEffect(() => {
    if (isOpen) {
      setCurrentStep(0);
      setDirection(1);
      setConfiguredProvider(null);
      setProfilConfigure(false);
      setLlmSkipped(false);
      // B-772 : l'avertissement « service d'IA conservé » ne survit pas à une réouverture.
      setServiceIaConserve(null);
    } else {
      etapeMonteeRef.current = null;
    }
  }, [isOpen]);

  function goNext() {
    setDirection(1);
    setCurrentStep((prev) => Math.min(prev + 1, STEPS.length - 1));
  }

  function goBack() {
    setDirection(-1);
    setCurrentStep((prev) => Math.max(prev - 1, 0));
  }

  function terminerProfil(enregistre: boolean) {
    // Revenir puis passer ne supprime pas un profil déjà enregistré.
    if (enregistre) setProfilConfigure(true);
    goNext();
  }

  async function completeLlmStep(provider: LLMProvider | null, destination?: string) {
    if (achevementIaEnCoursRef.current) return;
    achevementIaEnCoursRef.current = true;
    try {
      // B-607 : un fournisseur enregistré au passage précédent est défait si
      // l'on choisit finalement « Configurer plus tard ».
      // #162 : l'échec de cet effacement n'est plus avalé : le récapitulatif dira
      // que le fournisseur reste actif.
      let conserve: LLMProvider | null = null;
      if (doitEffacerLeChoixDeServiceIa(configuredProvider, provider)) {
        try {
          await api.clearLLMConfig();
        } catch {
          conserve = configuredProvider;
        }
      }
      setServiceIaConserve(conserve);
      setConfiguredProvider(provider);
      setDestinationCompte(destination);
      setLlmSkipped(provider === null);
      goNext();
    } finally {
      achevementIaEnCoursRef.current = false;
    }
  }

  function handleComplete() {
    onComplete();
  }

  if (!isOpen) return null;

  const etapesPassees: number[] = [];
  if (!profilConfigure) etapesPassees.push(1);
  if (llmSkipped) etapesPassees.push(2);
  const etats = STEPS.map((_, index) => etatDeLEtape(index, currentStep, etapesPassees));

  return (
    <AnimatePresence>
      {isOpen && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className={`fixed inset-0 ${Z_LAYER.ONBOARDING} flex items-center justify-center p-2 sm:p-4`}
        >
          {/* Backdrop with blur */}
          <motion.div
            data-dialog-backdrop
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="absolute inset-0 bg-bg/95 backdrop-blur-xl"
          />

          {/* Window Title Bar with controls */}
          <div
            data-tauri-drag-region
            data-dialog-allow
            className={`absolute left-0 right-0 top-0 h-12 ${Z_LAYER.ONBOARDING_TOP} flex items-center px-2 sm:px-4`}
          >
            {/* Window controls (macOS style uniquement) */}
            {isMac && (
              <div className="flex items-center" aria-label="Contrôles de la fenêtre">
                <button
                  onClick={handleClose}
                  className="grid h-11 w-11 place-items-center rounded-full"
                  title="Fermer"
                  aria-label="Fermer la fenêtre"
                ><span className="h-3 w-3 rounded-full bg-error-fill" /></button>
                <button
                  onClick={handleMinimize}
                  className="grid h-11 w-11 place-items-center rounded-full"
                  title="Réduire"
                  aria-label="Réduire la fenêtre"
                ><span className="h-3 w-3 rounded-full bg-warning-fill" /></button>
                <button
                  onClick={handleMaximize}
                  className="grid h-11 w-11 place-items-center rounded-full"
                  title="Agrandir"
                  aria-label="Agrandir la fenêtre"
                ><span className="h-3 w-3 rounded-full bg-success-fill" /></button>
              </div>
            )}
            {/* Windows/Linux : decorations:false → pas de barre de titre native.
                Afficher un bouton fermer discret pour que la fenêtre soit fermable. */}
            {isDesktopNonMac && (
              <button
                onClick={handleClose}
                className="ml-auto grid h-11 w-11 place-items-center rounded-sm text-text-muted transition-colors hover:bg-surface-elevated/60 hover:text-text"
                title="Fermer"
                aria-label="Fermer"
              >
                <svg width="12" height="12" viewBox="0 0 12 12" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <path d="M1 1L11 11M11 1L1 11" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/>
                </svg>
              </button>
            )}
          </div>

          {/* Modal Container */}
          <motion.div
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="onboarding-title"
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 20 }}
            transition={{ type: 'spring', stiffness: 300, damping: 30 }}
            data-testid="onboarding-wizard"
            className="relative my-6 flex h-[calc(100dvh-3rem)] max-h-[calc(100vh-3rem)] w-full min-w-0 max-w-2xl flex-col overflow-hidden rounded-md border border-border/50 bg-surface shadow-2xl"
          >
            <h1 id="onboarding-title" tabIndex={-1} data-dialog-autofocus className="sr-only">
              Configuration initiale de Thérèse
            </h1>
            {/* Progress Header */}
            <div className="shrink-0 border-b border-border/30 px-3 py-3 sm:px-8 sm:py-4">
              {/* Step Indicators */}
              <ol className="grid grid-cols-6 items-center" aria-label="Étapes de configuration">
                {STEPS.map((step, index) => (
                  <li key={step.id} className="flex min-w-0 items-center justify-center" aria-current={index === currentStep ? 'step' : undefined}>
                    <span className="sr-only">{step.title}</span>
                    {/* Step Circle */}
                    <div
                      className={`flex h-7 w-7 items-center justify-center rounded-full border-2 sm:h-8 sm:w-8 ${
                        etats[index] === 'faite'
                          ? 'border-accent-fill bg-accent-fill text-accent-ink'
                          : etats[index] === 'passee'
                          ? 'border-border bg-surface-2 text-text-muted'
                          : index === currentStep
                          ? 'border-accent bg-accent-tint text-text'
                          : 'border-border bg-surface-2 text-text-muted'
                      }`}
                      data-etat={etats[index]}
                    >
                      {/* B-612 : une étape passée par « Configurer plus tard » n'est pas faite. */}
                      {etats[index] === 'faite' ? (
                        <Check className="w-4 h-4" />
                      ) : etats[index] === 'passee' ? (
                        <Minus className="w-4 h-4" aria-label="Étape passée" />
                      ) : (
                        <span className="text-xs font-medium">{index + 1}</span>
                      )}
                    </div>

                    {/* Connector Line */}
                    {index < STEPS.length - 1 && (
                      <div className="mx-1 hidden h-0.5 w-12 sm:block">
                        <div className={`h-full transition-colors ${index < currentStep ? 'bg-accent-fill' : 'bg-border'}`} />
                      </div>
                    )}
                  </li>
                ))}
              </ol>

              <div className="mt-1 hidden grid-cols-6 gap-1 text-center text-xs font-medium text-text-muted sm:grid" aria-hidden="true">
                {STEPS.map((step) => <span key={step.id}>{step.title}</span>)}
              </div>
              <p id="onboarding-etape-courante" className="mt-2 text-center text-xs font-semibold text-text">
                Étape {currentStep + 1} sur {STEPS.length}, {STEPS[currentStep].title}
              </p>

              {/* Progress Bar */}
              <div
                className="mt-3 h-1 bg-border/20 rounded-full overflow-hidden"
                role="progressbar"
                aria-label="Progression de la configuration"
                aria-valuemin={1}
                aria-valuemax={STEPS.length}
                aria-valuenow={currentStep + 1}
                aria-valuetext={`Étape ${currentStep + 1} sur ${STEPS.length}, ${STEPS[currentStep].title}`}
              >
                <motion.div
                  initial={{ width: 0 }}
                  animate={{ width: `${((currentStep + 1) / STEPS.length) * 100}%` }}
                  transition={{ duration: 0.3 }}
                  className="h-full bg-accent-cyan"
                />
              </div>
            </div>

            {/* Step Content */}
            <div ref={contenuRef} className="min-h-0 flex-1 overflow-y-auto relative">
              <AnimatePresence
                mode="wait"
                custom={direction}
                onExitComplete={() => {
                  if (contenuRef.current) contenuRef.current.scrollTop = 0;
                }}
              >
                <motion.div
                  key={currentStep}
                  ref={focaliserTitreEtape}
                  custom={direction}
                  initial={{ opacity: 0, x: direction * 50 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: direction * -50 }}
                  transition={{ duration: 0.3 }}
                  className="h-full"
                >
                  {/* B-1343 : l'enveloppe prend la hauteur du dialogue, sinon le
                      pied « épinglé » d'une étape en colonne h-full défilait
                      avec le contenu (« Commencer » sous le bas du dialogue). */}
                  {currentStep === 0 && <div className="h-full" data-testid="onboarding-step-0"><WelcomeStep onNext={goNext} /></div>}
                  {currentStep === 1 && <div className="h-full" data-testid="onboarding-step-1"><ProfileStep onNext={terminerProfil} onBack={goBack} /></div>}
                  {currentStep === 2 && <div className="h-full" data-testid="onboarding-step-2"><LLMStep onNext={completeLlmStep} onBack={goBack} choixPrecedent={configuredProvider} /></div>}
                  {currentStep === 3 && <div className="h-full" data-testid="onboarding-step-3"><SecurityStep provider={configuredProvider} destinationCompte={destinationCompte} onNext={goNext} onBack={goBack} /></div>}
                  {currentStep === 4 && <div className="h-full" data-testid="onboarding-step-4"><CompleteStep onComplete={handleComplete} onBack={goBack} llmSkipped={llmSkipped} serviceIaConserve={serviceIaConserve} /></div>}
                </motion.div>
              </AnimatePresence>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
