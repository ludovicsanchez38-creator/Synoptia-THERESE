import { useId } from 'react';
/**
 * THÉRÈSE v2 - Board Mode Selector
 *
 * Toggle Cloud / Souverain pour le Board de Décision.
 * Mode souverain = Ollama local, séquentiel, pas de recherche web.
 */

import { motion } from 'framer-motion';
import { Cloud, Shield, RefreshCw } from '../../lib/icones';
import { cn } from '../../lib/utils';

export type BoardMode = 'cloud' | 'sovereign';

interface ModeSelectorProps {
  mode: BoardMode;
  onChange: (mode: BoardMode) => void;
  ollamaAvailable: boolean;
  /** B-1215 : pourquoi le mode souverain est grisé, quand ce n'est pas Ollama lui-même. */
  raisonIndisponible?: string;
  onRefreshOllama?: () => void;
}

export function ModeSelector({ mode, onChange, ollamaAvailable, raisonIndisponible, onRefreshOllama }: ModeSelectorProps) {
  const raisonId = useId();
  return (
    <div className="flex flex-wrap items-center gap-2">
      {/* B-1422 : le mode actif s'annonce (aria-pressed), pas seulement par la couleur. */}
      <button
        type="button"
        aria-pressed={mode === 'cloud'}
        onClick={() => onChange('cloud')}
        className={cn(
          'relative flex items-center gap-2 px-4 py-2 rounded-md text-sm font-medium transition-all',
          mode === 'cloud'
            ? 'text-accent-cyan-ink'
            : 'text-text-muted hover:text-text',
        )}
      >
        {/* B-639 / B-640 (Nadia, c4) : l'indicateur partageait un `layoutId`
            entre les deux boutons. Après une bascule de mode, aucune sortie
            d'AnimatePresence au-dessus (changement de vue, fermeture du
            dialogue Décision) ne se terminait plus : le dialogue restait
            monté à opacité 0, cliquable. Un fondu par bouton suffit. */}
        {mode === 'cloud' && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="absolute inset-0 bg-accent-cyan/10 border border-accent-cyan/30 rounded-md"
          />
        )}
        <Cloud className="w-4 h-4 relative z-10" />
        <span className="relative z-10">Cloud</span>
      </button>

      <button
        type="button"
        aria-pressed={mode === 'sovereign'}
        onClick={() => ollamaAvailable && onChange('sovereign')}
        disabled={!ollamaAvailable}
        aria-describedby={!ollamaAvailable ? raisonId : undefined}
        title={ollamaAvailable ? 'Mode souverain - Ollama local' : raisonIndisponible ?? 'Ollama non disponible'}
        className={cn(
          'relative flex items-center gap-2 px-4 py-2 rounded-md text-sm font-medium transition-all',
          !ollamaAvailable && 'opacity-40 cursor-not-allowed',
          mode === 'sovereign'
            ? 'text-accent-magenta-ink'
            : 'text-text-muted hover:text-text',
        )}
      >
        {mode === 'sovereign' && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="absolute inset-0 bg-accent-magenta/10 border border-accent-magenta/30 rounded-md"
          />
        )}
        <Shield className="w-4 h-4 relative z-10" />
        <span className="relative z-10">Souverain</span>
      </button>

      {!ollamaAvailable && <p id={raisonId} className="basis-full text-xs text-text-muted">{raisonIndisponible ?? 'Ollama non disponible'}</p>}
      {!ollamaAvailable && onRefreshOllama && (
        <button
          type="button"
          aria-label="Vérifier Ollama"
          onClick={onRefreshOllama}
          title="Vérifier Ollama"
          className="p-1.5 rounded-md text-text-muted hover:text-accent-cyan-ink hover:bg-accent-tint transition-colors"
        >
          <RefreshCw className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  );
}
