import { useState } from 'react';
import { motion } from 'framer-motion';
import {
  BarChart3,
  Target,
  Flame,
  Wrench,
  Rocket,
  ChevronDown,
  ChevronUp,
  type LucideIcon,
} from '../../lib/icones';
import { cn } from '../../lib/utils';
import type { AdvisorRole } from '../../services/api';
import { Spinner } from '../ui/Spinner';
import { CompactMarkdown } from '../ui/CompactMarkdown';

// Icons for each advisor role
const ADVISOR_ICONS: Record<AdvisorRole, LucideIcon> = {
  analyst: BarChart3,
  strategist: Target,
  devil: Flame,
  pragmatic: Wrench,
  visionary: Rocket,
};

/** Teinte d'une couleur exprimée en variable CSS : `pourcent` % de la couleur sur transparent. */
function teinte(couleur: string, pourcent: number): string {
  return `color-mix(in srgb, ${couleur} ${pourcent}%, transparent)`;
}

interface AdvisorCardProps {
  role: AdvisorRole;
  name: string;
  emoji?: string; // Deprecated, using icons now
  color: string;
  content: string;
  provider?: string;
  isLoading?: boolean;
  isComplete?: boolean;
  isWaiting?: boolean;
}

// Provider display names and colors
const PROVIDER_INFO: Record<string, { label: string; color: string }> = {
  anthropic: { label: 'CLAUDE', color: '#D97757' },
  openai: { label: 'GPT', color: '#10A37F' },
  gemini: { label: 'GEMINI', color: '#4285F4' },
  mistral: { label: 'MISTRAL', color: '#FF7000' },
  grok: { label: 'GROK', color: '#1DA1F2' },
  ollama: { label: 'OLLAMA', color: '#8B5CF6' },
};

function getProviderInfo(provider?: string): { label: string; color: string } | null {
  if (!provider) return null;
  // Support "ollama:model-name" format
  if (provider.startsWith('ollama:')) {
    const model = provider.slice(7);
    return { label: model.toUpperCase(), color: '#8B5CF6' };
  }
  return PROVIDER_INFO[provider] || null;
}

export function AdvisorCard({
  role,
  name,
  emoji: _emoji, // Deprecated
  color,
  content,
  provider,
  isLoading,
  isComplete,
  isWaiting,
}: AdvisorCardProps) {
  void _emoji; // Unused, keeping for backwards compatibility

  const [expanded, setExpanded] = useState(false);
  const Icon = ADVISOR_ICONS[role];
  const providerInfo = getProviderInfo(provider);
  const isLongContent = isComplete && !isLoading && content.length > 300;
  const displayContent = isLongContent && !expanded ? content.slice(0, 300) + '...' : content;

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      // 0,7 et non 0,4 : à 0,4 le texte de la carte tombait à 1,8:1.
      animate={{ opacity: isWaiting ? 0.7 : 1, y: 0 }}
      className={cn(
        'relative rounded-md border p-4 transition-all duration-300',
        'bg-surface-elevated/80 backdrop-blur-sm',
        isComplete ? 'border-border' : 'border-border/50',
      )}
      // B-793 : `color` est une variable CSS (var(--color-agent-*)) ; une opacité se
      // dérive par color-mix, jamais par un suffixe hexadécimal.
      style={{
        borderColor: isLoading ? color : isComplete ? color : undefined,
        boxShadow: isLoading
          ? `0 0 24px ${teinte(color, 19)}, inset 0 0 12px ${teinte(color, 3)}`
          : isComplete
            ? `0 0 20px ${teinte(color, 12)}`
            : undefined,
      }}
    >
      {/* Header */}
      <div className="flex items-center gap-3 mb-3">
        <div
          className={cn(
            'w-14 h-14 rounded-full flex items-center justify-center transition-all',
            isLoading && 'animate-pulse',
          )}
          style={{
            backgroundColor: `${teinte(color, 8)}`,
            outline: `2px solid ${isLoading ? color : `${teinte(color, 25)}`}`,
            outlineOffset: '2px',
            boxShadow: isLoading ? `0 0 16px ${teinte(color, 25)}` : undefined,
          }}
        >
          <Icon className="w-6 h-6" style={{ color }} />
        </div>
        <div className="flex-1">
          <h4 className="font-semibold text-text" style={{ color }}>
            {name}
          </h4>
        </div>
        {providerInfo && (
          <span
            className="text-xs px-1.5 py-0.5 rounded-sm font-medium uppercase tracking-wide"
            style={{
              backgroundColor: `${providerInfo.color}20`,
              // La couleur de marque pure donne 2,4:1 à 3,6:1 sur sa propre
              // teinte. Mêlée à 55 % avec l'encre du thème, elle garde sa
              // teinte et passe AA dans les deux modes (pire cas 5,47:1).
              color: `color-mix(in srgb, ${providerInfo.color} 55%, var(--color-text))`,
            }}
          >
            {providerInfo.label}
          </span>
        )}
        {isLoading && (
          <Spinner taille="bouton" className="text-text-muted" />
        )}
      </div>

      {/* Content */}
      <div className="text-sm text-text-muted leading-relaxed">
        {displayContent ? (
          isLoading
            ? <span className="whitespace-pre-wrap">{displayContent}</span>
            : <CompactMarkdown>{displayContent}</CompactMarkdown>
        ) : (
          <span className="italic text-text">En attente de réponse...</span>
        )}
        {isLoading && content && (
          <span className="inline-block w-2 h-4 ml-1 bg-text-muted/50 animate-pulse" />
        )}
      </div>

      {/* Expand/Collapse toggle */}
      {isLongContent && (
        <button
          onClick={() => setExpanded(!expanded)}
          className="flex items-center gap-1 mt-2 text-sm font-medium transition-colors"
          style={{ color }}
        >
          {expanded ? (
            <>
              <ChevronUp className="w-3.5 h-3.5" />
              Réduire
            </>
          ) : (
            <>
              <ChevronDown className="w-3.5 h-3.5" />
              Voir plus
            </>
          )}
        </button>
      )}
    </motion.div>
  );
}
