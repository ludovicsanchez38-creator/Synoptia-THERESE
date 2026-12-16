import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import {
  Shield,
  AlertTriangle,
  Cloud,
  Terminal,
  FolderOpen,
  Mic,
  Globe,
  CheckCircle2,
  ExternalLink,
} from '../../lib/icones';
import { cn } from '../../lib/utils';
import { grantCloudConsent, TOOL_READ_DATA_CATEGORY } from '../../lib/consent';
import type { LLMProvider } from '../../services/api';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import { POLITIQUE_SYNTHETIC } from '../../lib/catalogueModeles';
import { TEXTES_ONBOARDING } from './textes';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { Carte } from '../ui/Carte';

export const LIEN_SECURITE = 'https://github.com/ludovicsanchez38-creator/Synoptia-THERESE/blob/main/SECURITY.md';

interface SecurityStepProps {
  destinationCompte?: string;
  provider: LLMProvider | null;
  onNext: () => void;
  onBack: () => void;
}

interface RiskItem {
  icon: React.ElementType;
  title: string;
  description: string;
  severity: 'high' | 'medium' | 'low';
}

// Lot C (0.48) : les textes vivent au registre (textes.ts), les icônes ici.
const ICONES_RISQUES = {
  cloud: Cloud,
  connecteurs: Terminal,
  fichiers: FolderOpen,
  web: Globe,
  voix: Mic,
} as const;

const RISKS: RiskItem[] = TEXTES_ONBOARDING.risques.map((risque) => ({
  icon: ICONES_RISQUES[risque.id],
  title: risque.title,
  description: risque.description,
  severity: risque.severity,
}));



const severityColors = {
  high: 'text-error bg-[var(--color-error-tint)] border-error/40',
  medium: 'text-warning bg-[var(--color-warning-tint)] border-warning/40',
  low: 'text-info bg-[var(--color-info-tint)] border-info/40',
};

const severityLabels = {
  high: 'Risque élevé',
  medium: 'Risque modéré',
  low: 'Risque faible',
};


export function SecurityStep({ provider, destinationCompte, onNext, onBack }: SecurityStepProps) {
  const [acknowledged, setAcknowledged] = useState(false);
  // B-541 : la case suit le fournisseur affiché. Revenir en arrière changer de
  // fournisseur repart d'une case vide, sinon l'accord pouvait être enregistré
  // pour un fournisseur avec une case cochée pour un autre.
  useEffect(() => {
    setAcknowledged(false);
  }, [provider, destinationCompte]);
  const [expanded, setExpanded] = useState<number | null>(null);
  // B-1344 : un risque déplié en bas de liste restait sous le bord ; on
  // l'amène sous les yeux une fois son explication rendue.
  const risquesRef = useRef<(HTMLButtonElement | null)[]>([]);
  useEffect(() => {
    if (expanded === null) return;
    risquesRef.current[expanded]?.scrollIntoView?.({ block: 'nearest' });
  }, [expanded]);
  const cloudEnabled = provider !== null && provider !== 'ollama';
  // #294 : la table partagée couvre tous les fournisseurs (glm, kimi, qwen, minimax compris).
  const providerLabel = provider ? libelleDuFournisseur(provider) : null;

  return (
    <motion.div
      initial={{ opacity: 0, x: 50 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: -50 }}
      className="space-y-6 px-8 py-6"
    >
      {/* Header avec warning */}
      <div className="text-center space-y-3">
        <div className="inline-flex items-center justify-center w-16 h-16 rounded-md bg-[var(--color-warning-tint)] border border-warning/40">
          <Shield className="w-8 h-8 text-warning" />
        </div>
        <h2 className="text-2xl font-bold text-text">Sécurité et confidentialité</h2>
        <p className="text-text-muted max-w-md mx-auto">
          THÉRÈSE est un outil puissant qui se connecte à plusieurs services.
          Comprends les risques avant de continuer.
        </p>
      </div>

      {/* Alert banner */}
      <Alerte
        ton="attention"
        titre="Important"
        icone={<AlertTriangle className="h-5 w-5 text-warning" />}
      >
        THÉRÈSE peut agir pour toi (lancer des commandes, écrire des fichiers) avec les outils que tu actives. Commence avec le minimum de permissions nécessaires.
      </Alerte>

      {/* Risks list. B-1344 : pas de défilement propre, l'assistant défile déjà. */}
      <div className="space-y-2 px-2">
        {RISKS.map((risk, index) => {
          const Icon = risk.icon;
          const isExpanded = expanded === index;

          return (
            <motion.button
              key={index}
              ref={(element) => { risquesRef.current[index] = element; }}
              onClick={() => setExpanded(isExpanded ? null : index)}
              aria-expanded={isExpanded}
              className={cn(
                'min-h-9 w-full rounded-md border p-3 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                'hover:bg-surface-2',
                isExpanded ? 'bg-surface-2' : 'bg-transparent',
                'border-border'
              )}
              initial={false}
              animate={{ height: isExpanded ? 'auto' : 'auto' }}
            >
              <div className="flex items-center gap-3">
                <div className={cn(
                  'w-10 h-10 rounded-md flex items-center justify-center',
                  severityColors[risk.severity]
                )}>
                  <Icon className="w-5 h-5" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-text">{risk.title}</span>
                    <span className={cn(
                      'rounded-sm px-2 py-0.5 text-sm',
                      severityColors[risk.severity]
                    )}>
                      {severityLabels[risk.severity]}
                    </span>
                  </div>
                  {/* B-768 : le détail vit DANS le bouton (pas d'aria-controls
                      vers un élément absent), et un bouton n'abrite pas de <p>. */}
                  {isExpanded && (
                    <motion.span
                      initial={{ opacity: 0, height: 0 }}
                      animate={{ opacity: 1, height: 'auto' }}
                      onAnimationComplete={() => {
                        // La hauteur mesurée au clic était encore nulle.
                        // Ne déplacer que le risque toujours ouvert : une autre
                        // explication a pu être choisie pendant l'animation.
                        const bouton = risquesRef.current[index];
                        if (bouton?.getAttribute('aria-expanded') === 'true') {
                          bouton.scrollIntoView?.({ block: 'nearest' });
                        }
                      }}
                      exit={{ opacity: 0, height: 0 }}
                      className="block text-sm text-text-muted mt-2"
                    >
                      {risk.description}
                    </motion.span>
                  )}
                </div>
              </div>
            </motion.button>
          );
        })}
      </div>

      {/* B-1349 (audit bêta 27/10) : l'ancienne page du site répondait 404 ; la politique de
          sécurité du dépôt public, en français, explique le local d'abord et le chiffrement. */}
      <a
        href={LIEN_SECURITE}
        target="_blank"
        rel="noopener noreferrer"
        className="flex items-center justify-center gap-2 text-sm text-accent-cyan-ink hover:underline transition-colors"
      >
        <span>En savoir plus sur la sécurité</span>
        <ExternalLink className="w-4 h-4" />
      </a>

      {provider === 'synthetic' && (
        <p className="text-sm text-text-muted">
          {POLITIQUE_SYNTHETIC.texte}{' '}
          <a href={POLITIQUE_SYNTHETIC.url} target="_blank" rel="noopener noreferrer" className="underline">
            Politique de confidentialité de Synthetic
          </a>
        </p>
      )}

      {provider === 'anthropic' && (
        <Carte as="section" className="space-y-1 p-4 text-sm">
          <h3 className="font-medium text-text">Exemple avec Claude</h3>
          <p className="text-text-muted">
            Si ton premier message est « Bonjour », avec un profil vierge, sans document joint et sans messagerie connectée,
            THÉRÈSE adresse à Anthropic le mot « Bonjour », ses consignes de fonctionnement, la date et l’heure,
            la description des outils disponibles et les paramètres de la réponse (modèle, longueur maximale et affichage progressif).
            Ce premier envoi précède tout résultat d’outil.
            Si tu as rempli ton profil, il accompagne aussi ton message.
          </p>
        </Carte>
      )}

      {/* Consentement RGPD uniquement lorsqu'un fournisseur cloud est activé. */}
      {cloudEnabled ? <label className="flex items-start gap-3 p-4 rounded-md bg-surface border border-border cursor-pointer hover:bg-surface-elevated transition-colors">
        <input
          type="checkbox"
          id="security-consent"
          aria-labelledby="security-consent-titre"
          aria-describedby="security-consent-details"
          checked={acknowledged}
          onChange={(e) => setAcknowledged(e.target.checked)}
          className="mt-1 w-5 h-5 rounded-sm border-border bg-transparent text-accent-cyan-ink focus:ring-2 focus:ring-ring focus:ring-offset-0"
        />
        <div className="text-sm">
          <p id="security-consent-titre" className="text-text font-medium">
            Je consens au transfert de mes données vers {providerLabel}
          </p>
          <p id="security-consent-details" className="text-text-muted mt-1">
            {provider === 'chatgpt' ? 'Mes messages et le contexte utile sont transmis.' : <>Données transmises : mes messages, le contexte utile et {TOOL_READ_DATA_CATEGORY}.</>} J'accepte que ces données soient envoyées à {providerLabel}{' '}
            pour traitement. Je comprends les risques et m'engage à ne pas partager de données sensibles
            (mots de passe, données clients, informations confidentielles).
          </p>
        </div>
      </label> : (
        <Carte className="flex items-start gap-3 p-4" data-testid="local-security-notice">
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-accent-cyan-ink" />
          <div className="text-sm"><p className="font-medium text-text">Parcours local sans consentement cloud</p><p className="mt-1 text-text-muted">{provider === 'ollama' ? 'Ollama traite les messages sur cette machine.' : 'Aucun fournisseur cloud n’est activé pour le moment.'} Un accord distinct sera demandé au premier usage cloud réel, avec le fournisseur et les données transmis.</p></div>
        </Carte>
      )}

      {/* Navigation. B-1343 : le même pied que les autres étapes (« Retour »
          discret à gauche, l'action à droite, sous un filet). */}
      <div className="flex flex-wrap justify-between gap-3 border-t border-border pt-4">
        <Button
          variant="ghost"
          onClick={onBack}
          data-testid="onboarding-prev-btn"
        >
          Retour
        </Button>
        <Button
          variant="primary"
          onClick={() => {
            if (cloudEnabled && provider) {
              // B-016 : la finalité 'llm' ne couvre pas les documents
              // (consent.ts : « envoyer le contenu d'un document au fournisseur
              // est une finalité DISTINCTE d'une conversation »). Le composeur
              // demande son propre accord sous 'documents' à la première pièce
              // jointe ; l'annoncer ici serait enregistrer un accord que la clé
              // écrite ne porte pas.
              if (provider === 'chatgpt') {
                if (destinationCompte) grantCloudConsent('llm', destinationCompte, ['messages', 'contexte utile']);
              } else {
                grantCloudConsent('llm', provider, ['messages', 'contexte utile', TOOL_READ_DATA_CATEGORY]);
              }
            }
            onNext();
          }}
          disabled={cloudEnabled && !acknowledged}
          data-testid="onboarding-next-btn"
        >
          <CheckCircle2 className="w-5 h-5" />
          <span>J'ai compris, continuer</span>
        </Button>
      </div>
    </motion.div>
  );
}
