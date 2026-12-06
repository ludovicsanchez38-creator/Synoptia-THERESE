/**
 * THÉRÈSE v2 - Email Setup Wizard
 *
 * Wizard guidé pour configurer l'email.
 * Supporte Gmail OAuth, Microsoft 365, Outlook.com et SMTP/IMAP classique.
 */

import { useState, useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { X } from '../../../lib/icones';

import { ChoiceStep } from './ChoiceStep';
import { GuideStep } from './GuideStep';
import { CredentialsStep } from './CredentialsStep';
import { VerifyStep } from './VerifyStep';
import { SmtpConfigStep } from './SmtpConfigStep';
import { MicrosoftStep } from './MicrosoftStep';
import * as api from '../../../services/api';
import { Z_LAYER } from '../../../styles/z-layers';
import { useDialogFocusTrap } from '../../../hooks/useDialogFocusTrap';
import { Button } from '../../ui/Button';

interface EmailSetupWizardProps {
  onComplete: () => void;
  onCancel: () => void;
  fournisseurInitial?: 'gmail' | 'microsoft';
  /** Détail de la carte des personas (05/12) : l'assistant porte le nom du
   *  bouton qui l'a ouvert (« Brancher mes mails », « Connecter Gmail »…),
   *  plus « Configuration Email ». */
  titre?: string;
}

export type EmailProvider = 'gmail' | 'microsoft' | 'smtp';

export interface WizardState {
  provider: EmailProvider | null;
  hasProject: boolean | null;
  clientId: string;
  clientSecret: string;
  useMcpCredentials: boolean;
}

export function EmailSetupWizard({ onComplete, onCancel, fournisseurInitial, titre = 'Brancher mes mails' }: EmailSetupWizardProps) {
  const [step, setStep] = useState<1 | 2 | 3 | 4>(fournisseurInitial ? 2 : 1);
  const [wizardState, setWizardState] = useState<WizardState>({
    provider: fournisseurInitial ?? null,
    hasProject: null,
    clientId: '',
    clientSecret: '',
    useMcpCredentials: false,
  });
  const [mcpCredentials, setMcpCredentials] = useState<api.GoogleCredentials | null>(null);

  // B-093 : le dialogue annonçait `aria-modal="true"` sans rien tenir. Le focus
  // restait dehors à l'ouverture, trois Tab suffisaient à rejoindre un
  // arrière-plan déclaré inerte, et Échap repliait la vue Email entière au lieu
  // de fermer l'assistant (`onCancel` n'était jamais appelé). Le hook est la
  // source unique de ce comportement dans l'application.
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocusTrap(dialogRef, { active: true, onEscape: onCancel });

  // Load MCP credentials on mount
  useEffect(() => {
    loadSetupStatus();
  }, []);

  async function loadSetupStatus() {
    try {
      const status = await api.getEmailSetupStatus();
      if (status.google_credentials) {
        setMcpCredentials(status.google_credentials);
        // Auto-fill credentials from MCP
        setWizardState((prev) => ({
          ...prev,
          clientId: status.google_credentials!.client_id,
          clientSecret: status.google_credentials!.client_secret,
          useMcpCredentials: true,
        }));
      }
    } catch (error) {
      console.error('Failed to load setup status:', error);
    }
  }

  const updateState = (updates: Partial<WizardState>) => {
    setWizardState((prev) => ({ ...prev, ...updates }));
  };

  const nextStep = () => {
    if (step < 4) setStep((step + 1) as typeof step);
  };

  const prevStep = () => {
    if (step > 1) setStep((step - 1) as typeof step);
  };

  // Nombre d'étapes selon le provider
  const totalSteps = wizardState.provider === 'smtp' || wizardState.provider === 'microsoft' ? 2 : 4;
  const currentStep = Math.min(step, totalSteps);
  const progressPercent = wizardState.provider ? (currentStep / totalSteps) * 100 : 0;

  // createPortal : rendu au niveau document.body pour éviter que Framer Motion
  // (transform CSS sur les parents animés) ne crée un containing block CSS
  // qui perturbe le positionnement fixed du wizard et bloque les clics (BUG mail streaming)
  return createPortal(
    <div className={`fixed inset-0 ${Z_LAYER.WIZARD} flex items-center justify-center bg-black/60 backdrop-blur-sm`}>
      <motion.div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label={titre}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="relative w-full max-h-[95dvh] max-w-2xl bg-surface border border-border/50 rounded-md shadow-2xl overflow-y-auto"
      >
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-6 py-4">
          <div>
            <h2 className="text-xl font-semibold text-text">{titre}</h2>
            <p className="text-sm text-text-muted">
              {wizardState.provider
                ? `Étape ${currentStep} sur ${totalSteps}`
                : 'Choix du mode de connexion'}
            </p>
          </div>
          <Button
            variant="ghost"
            size="icon"
            onClick={onCancel}
            aria-label="Fermer"
          >
            <X className="w-5 h-5 text-text-muted" />
          </Button>
        </div>

        {/* Progress bar */}
        <div
          className="h-1 bg-background/60"
          role="progressbar"
          aria-label="Progression de la configuration Email"
          aria-valuemin={0}
          aria-valuemax={totalSteps}
          aria-valuenow={wizardState.provider ? currentStep : 0}
          aria-valuetext={
            wizardState.provider
              ? `Étape ${currentStep} sur ${totalSteps}`
              : 'Choix du mode de connexion'
          }
        >
          <motion.div
            className="h-full bg-accent-fill"
            initial={{ width: '0%' }}
            animate={{ width: `${progressPercent}%` }}
            transition={{ duration: 0.3 }}
          />
        </div>

        {/* Content */}
        <div className="p-6">
          <AnimatePresence mode="wait">
            {step === 1 && (
              <ChoiceStep
                key="choice"
                onSelect={(provider) => {
                  updateState({ provider });
                  if (provider !== 'gmail') {
                    nextStep();
                  } else if (mcpCredentials) {
                    setStep(4); // Skip étapes 2 et 3 pour Gmail avec MCP
                  } else {
                    nextStep();
                  }
                }}
                mcpCredentials={mcpCredentials}
              />
            )}

            {/* SMTP flow : step 2 = formulaire SMTP */}
            {step === 2 && wizardState.provider === 'smtp' && (
              <SmtpConfigStep
                key="smtp-config"
                onBack={() => setStep(1)}
                onSuccess={onComplete}
                onMicrosoft={() => updateState({ provider: 'microsoft' })}
              />
            )}

            {step === 2 && wizardState.provider === 'microsoft' && (
              <MicrosoftStep key="microsoft" onBack={() => setStep(1)} onSuccess={onComplete} />
            )}

            {/* Gmail flow : step 2 = guide */}
            {step === 2 && wizardState.provider === 'gmail' && wizardState.useMcpCredentials && (
              <div key="gmail-identifiants-detectes" className="space-y-3">
                <h3 className="text-lg font-semibold text-text">Connecter Gmail</h3>
                <p className="text-sm text-text-muted">
                  THÉRÈSE a trouvé tes identifiants Google. Tu peux les utiliser pour ouvrir la connexion dans ton navigateur.
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button variant="ghost" onClick={prevStep}>Retour</Button>
                  <Button onClick={() => setStep(4)}>Utiliser les identifiants détectés</Button>
                </div>
              </div>
            )}
            {step === 2 && wizardState.provider === 'gmail' && !wizardState.useMcpCredentials && (
              <GuideStep
                key="guide"
                provider={wizardState.provider}
                onHasProjectChange={(hasProject) => {
                  updateState({ hasProject });
                  nextStep();
                }}
                onBack={prevStep}
              />
            )}

            {/* Gmail flow : step 3 = credentials */}
            {step === 3 && wizardState.provider === 'gmail' && (
              <CredentialsStep
                key="credentials"
                clientId={wizardState.clientId}
                clientSecret={wizardState.clientSecret}
                onChange={(field, value) => {
                  updateState({ [field]: value });
                }}
                // B-329 : avec des identifiants détectés, l'étape 2 (guide)
                // n'a pas de contenu ; le retour saute directement au choix.
                onBack={() => setStep(wizardState.useMcpCredentials ? 1 : 2)}
                onContinue={() => nextStep()}
              />
            )}

            {/* Gmail flow : step 4 = verify */}
            {step === 4 && wizardState.provider === 'gmail' && (
              <VerifyStep
                key="verify"
                clientId={wizardState.clientId}
                clientSecret={wizardState.clientSecret}
                onBack={prevStep}
                onSuccess={onComplete}
              />
            )}
          </AnimatePresence>
        </div>
      </motion.div>
    </div>,
    document.body
  );
}
