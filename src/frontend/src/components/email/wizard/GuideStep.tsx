/**
 * THÉRÈSE v2 - EmailSetupWizard - Étape 2
 *
 * Guide interactif avec agent conversationnel.
 */

import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Bot, Check, ChevronLeft, ExternalLink, HelpCircle, X } from '../../../lib/icones';
import { Button } from '../../ui/Button';
import * as api from '../../../services/api';
import ReactMarkdown from 'react-markdown';
import { Carte } from '../../ui/Carte';

interface GuideStepProps {
  provider: 'gmail' | 'smtp';
  onHasProjectChange: (hasProject: boolean) => void;
  onBack: () => void;
}

export function GuideStep({ provider, onHasProjectChange, onBack }: GuideStepProps) {
  const [selected, setSelected] = useState<boolean | null>(null);
  const [guideMessage, setGuideMessage] = useState<string>('');
  const [loading, setLoading] = useState(false);
  const blocGuideRef = useRef<HTMLDivElement>(null);

  // B-288 : les deux boutons Oui/Non sont démontés dès le choix, et le focus
  // retombait sur <body> - la tabulation suivante repartait du haut de la
  // page (RULES-DESIGN §9.2, WCAG 2.4.3). Le bloc qui les remplace le
  // recueille, et la tabulation reprend sur Retour puis Continuer.
  useEffect(() => {
    if (selected === null) return;
    const actif = document.activeElement;
    if (actif && actif !== document.body) return;
    blocGuideRef.current?.focus();
  }, [selected]);

  const handleSelect = async (hasProject: boolean) => {
    setSelected(hasProject);
    setLoading(true);

    try {
      const response = await api.generateEmailSetupGuide(provider, hasProject);
      setGuideMessage(response.message);
    } catch (error) {
      console.error('Failed to generate guide:', error);
      setGuideMessage('Erreur lors de la génération du guide. Réessaye.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0, x: 50 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: -50 }}
      className="space-y-6"
    >
      <div className="text-center space-y-2">
        <div className="mx-auto mb-2 flex h-12 w-12 items-center justify-center rounded-full bg-accent-tint">
          <HelpCircle className="w-6 h-6 text-accent-cyan-ink" />
        </div>
        <h3 className="text-lg font-semibold text-text">
          <Bot className="inline w-5 h-5 mr-1 align-text-bottom" aria-hidden="true" />Je vais t'aider à configurer Gmail
        </h3>
        <p className="text-sm text-text-muted">
          As-tu déjà un projet Google Cloud avec des identifiants OAuth ?
        </p>
      </div>

      {/* Choix Oui/Non */}
      {selected === null && (
        <div className="space-y-3">
          <motion.button
            onClick={() => handleSelect(true)}
            className="min-h-9 w-full rounded-md border border-border bg-surface p-4 text-left text-sm transition-colors hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <p className="text-base font-medium text-text"><Check className="inline w-4 h-4 mr-1 align-text-bottom" aria-hidden="true" />Oui, j'ai déjà des identifiants</p>
            <p className="text-sm text-text-muted mt-1">
              Je vais passer directement à la saisie
            </p>
          </motion.button>

          <motion.button
            onClick={() => handleSelect(false)}
            className="min-h-9 w-full rounded-md border border-border bg-surface p-4 text-left text-sm transition-colors hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <p className="text-base font-medium text-text"><X className="inline w-4 h-4 mr-1 align-text-bottom" aria-hidden="true" />Non, guide-moi</p>
            <p className="text-sm text-text-muted mt-1">
              Je vais te montrer comment créer un projet
            </p>
          </motion.button>
        </div>
      )}

      {/* Guide message */}
      {selected !== null && (
        <motion.div
          ref={blocGuideRef}
          tabIndex={-1}
          data-testid="guide-message"
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="space-y-4"
        >
          <Carte as="section" className="p-4">
            {loading ? (
              <p className="text-sm text-text-muted">Génération du guide...</p>
            ) : (
              <div className="prose prose-invert prose-sm max-w-none">
                <ReactMarkdown
                  components={{
                    a: ({ ...props }) => (
                      <a
                        {...props}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-accent-cyan-ink hover:underline inline-flex items-center gap-1"
                      >
                        {props.children}
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    ),
                  }}
                >
                  {guideMessage}
                </ReactMarkdown>
              </div>
            )}
          </Carte>

          <div className="flex flex-wrap gap-3 max-[840px]:items-stretch">
            <Button variant="ghost" size="md" onClick={onBack} className="flex-1">
              <ChevronLeft className="w-4 h-4 mr-2" />
              Retour
            </Button>
            <Button
              variant="primary"
              size="md"
              onClick={() => onHasProjectChange(selected)}
              disabled={loading}
              className="flex-1"
            >
              Continuer
            </Button>
          </div>
        </motion.div>
      )}
    </motion.div>
  );
}
