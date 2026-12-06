/**
 * THÉRÈSE v2 - Advisor Arc Layout
 *
 * Affiche les 5 conseillers en arc de cercle.
 * En mode souverain, affiche un mini-select modèle Ollama sur chaque carte.
 * Responsive : fallback grille 3+2 sur petits écrans.
 */

import { useEffect } from 'react';
import { motion } from 'framer-motion';
import {
  BarChart3,
  Target,
  Flame,
  Wrench,
  Rocket,
  type LucideIcon,
} from '../../lib/icones';
import { cn } from '../../lib/utils';
import type { AdvisorRole } from '../../services/api';
import type { BoardMode } from './ModeSelector';
// Harmonisation 17/07 : mêmes portraits que la nouvelle interface
// (BoardConversationCard) - un seul visage par conseiller dans toute l'app.
import { CharacterPortrait } from '../prototype/DecisionMissionPrototype';

const ADVISOR_PORTRAITS: Record<AdvisorRole, number> = {
  analyst: 1, strategist: 2, devil: 3, pragmatic: 4, visionary: 5,
};

const ADVISOR_ICONS: Record<AdvisorRole, LucideIcon> = {
  analyst: BarChart3,
  strategist: Target,
  devil: Flame,
  pragmatic: Wrench,
  visionary: Rocket,
};

// Couleurs prises aux jetons depuis le 30/08/2026 : posées en style inline,
// elles échappaient à toute règle de test sur les className. Le balayage de
// l'application lancée les a trouvées à 1,81:1 sur fond blanc.
const ADVISOR_META: Record<AdvisorRole, { name: string; color: string; personality: string }> = {
  analyst: { name: "L'Analyste", color: 'var(--color-agent-cyan)', personality: 'Données & Chiffres' },
  strategist: { name: 'Le Stratège', color: 'var(--color-agent-purple)', personality: 'Vision long terme' },
  devil: { name: "L'Avocat du Diable", color: 'var(--color-error)', personality: 'Contre-arguments' },
  pragmatic: { name: 'Le Pragmatique', color: 'var(--color-agent-amber)', personality: 'Faisabilité' },
  visionary: { name: 'Le Visionnaire', color: 'var(--color-agent-magenta)', personality: 'Innovation' },
};

const ROLES: AdvisorRole[] = ['analyst', 'strategist', 'devil', 'pragmatic', 'visionary'];
const ARC_ANGLES = [-50, -25, 0, 25, 50]; // Degrees for 5 cards

export interface OllamaModelInfo {
  name: string;
  size: number; // bytes
  paramSize?: string; // e.g. "7B", "14B"
}

function formatSize(bytes: number): string {
  if (bytes === 0) return '';
  const gb = bytes / 1_073_741_824;
  return gb >= 1 ? `${gb.toFixed(1)} Go` : `${(bytes / 1_048_576).toFixed(0)} Mo`;
}

function sizeColor(bytes: number): string {
  const gb = bytes / 1_073_741_824;
  if (gb < 4) return 'text-agent-green';
  if (gb < 8) return 'text-warning';
  return 'text-error';
}

interface AdvisorArcLayoutProps {
  mode: BoardMode;
  ollamaModels: OllamaModelInfo[];
  selectedModels: Record<string, string>;
  onModelChange: (role: string, model: string) => void;
}

export function AdvisorArcLayout({
  mode,
  ollamaModels,
  selectedModels,
  onModelChange,
}: AdvisorArcLayoutProps) {
  const defaultModel = ollamaModels[0]?.name || 'mistral-nemo';

  // B-110 : le sélecteur AFFICHAIT ce défaut sans que personne ne le déclare.
  // `selectedModels` restait vide tant qu'aucun menu n'était touché, le Board
  // envoyait alors `ollama_models: {}`, et le serveur retombait sur son propre
  // calcul (préférence LLM puis modèle détecté) : l'écran annonçait un modèle,
  // un autre répondait. On déclare donc ce qui est affiché.
  useEffect(() => {
    if (mode !== 'sovereign' || ollamaModels.length === 0) return;
    for (const role of ROLES) {
      if (!selectedModels[role]) onModelChange(role, defaultModel);
    }
  }, [mode, ollamaModels, selectedModels, onModelChange, defaultModel]);

  return (
    <div className="relative py-4">
      {/* Hardware recommendation (sovereign mode) */}
      {mode === 'sovereign' && ollamaModels.length > 0 && (
        <motion.div
          initial={{ opacity: 0, height: 0 }}
          animate={{ opacity: 1, height: 'auto' }}
          className="mb-4 px-4 py-2.5 rounded-md bg-surface-elevated/60 border border-border/40 text-center space-y-1"
        >
          <p className="text-xs text-text-muted">
            <span className="text-agent-green">&#9679;</span> &lt; 4 Go (8 Go RAM)
            {' '}<span className="text-warning ml-2">&#9679;</span> 4-8 Go (16 Go RAM)
            {' '}<span className="text-error ml-2">&#9679;</span> &gt; 8 Go (32 Go+ RAM)
          </p>
          <p className="text-xs text-text-muted">
            Choisis des modèles adaptés à ta machine pour éviter les ralentissements
          </p>
        </motion.div>
      )}

      {/* Arc layout for md+ screens */}
      {/* Hauteur au contenu : les 260 px réservés dataient du grand fond
          illustré - sans lui, c'était du vide (remarque Ludo 17/07) */}
      <div className="relative hidden justify-center gap-3 pb-10 pt-2 md:flex">
        {/* Halo atmosphérique neutre (les anciens visages androïdes en
            filigrane sont partis avec le strip - remarque Ludo 17/07) */}
        <div
          className="pointer-events-none absolute inset-0 overflow-hidden rounded-md"
          style={{
            background:
              'radial-gradient(ellipse 70% 90% at center 40%, var(--color-accent-tint) 0%, transparent 75%)',
          }}
        />

        {ROLES.map((role, i) => {
          const meta = ADVISOR_META[role];
          const Icon = ADVISOR_ICONS[role];
          const angle = ARC_ANGLES[i];
          const yOffset = Math.abs(angle) * 0.6; // Parabolic curve

          return (
            <motion.div
              key={role}
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: i * 0.08 }}
              className="w-36 flex flex-col items-center relative z-10"
              style={{
                transform: `translateY(${yOffset}px) rotate(${angle * 0.1}deg)`,
              }}
            >
              {/* Portrait partagé avec la nouvelle interface, anneau couleur conservé */}
              <div
                className="w-16 h-16 rounded-md mb-2 relative overflow-hidden"
                style={{
                  boxShadow: `0 0 16px color-mix(in srgb, ${meta.color} 19%, transparent)`,
                  outline: `2px solid color-mix(in srgb, ${meta.color} 31%, transparent)`,
                  outlineOffset: '2px',
                }}
              >
                <CharacterPortrait index={ADVISOR_PORTRAITS[role]} className="h-full w-full" />
                <div
                  className="absolute bottom-0 right-0 flex h-5 w-5 items-center justify-center rounded-tl-sm"
                  style={{ backgroundColor: meta.color }}
                >
                  <Icon className="h-3 w-3 text-ink-on-fill" />
                </div>
              </div>

              {/* Name */}
              <span
                className="text-xs font-semibold text-center leading-tight"
                style={{ color: meta.color }}
              >
                {meta.name}
              </span>
              <span className="text-xs text-text-muted text-center">
                {meta.personality}
              </span>

              {/* Ollama model selector (sovereign mode) */}
              {mode === 'sovereign' && ollamaModels.length > 0 && (
                <select aria-label={`Modèle du conseiller : ${meta.name}`}
                  title={selectedModels[role] || defaultModel}
                  value={selectedModels[role] || defaultModel}
                  onChange={(e) => onModelChange(role, e.target.value)}
                  className="mt-1.5 w-full text-sm px-1.5 py-1 bg-surface border border-border/50 rounded-sm text-text-muted focus:outline-none focus:ring-1 focus:ring-accent-magenta/50"
                >
                  {ollamaModels.map((m) => (
                    <option key={m.name} value={m.name} className={sizeColor(m.size)}>
                      {m.name} {m.size > 0 ? `(${formatSize(m.size)})` : ''}
                    </option>
                  ))}
                </select>
              )}
            </motion.div>
          );
        })}
      </div>

      {/* Grid fallback for small screens */}
      <div className="md:hidden grid grid-cols-3 gap-3">
        {ROLES.map((role, i) => {
          const meta = ADVISOR_META[role];
          const Icon = ADVISOR_ICONS[role];

          return (
            <motion.div
              key={role}
              initial={{ opacity: 0, scale: 0.9 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ delay: i * 0.06 }}
              className={cn(
                'flex flex-col items-center p-2 rounded-md bg-surface-elevated/50 border border-border/30',
                i >= 3 && 'col-span-1',
              )}
            >
              <div
                className="relative mb-1 h-10 w-10 overflow-hidden rounded-md"
                style={{ outline: `2px solid color-mix(in srgb, ${meta.color} 31%, transparent)` }}
              >
                <CharacterPortrait index={ADVISOR_PORTRAITS[role]} className="h-full w-full" />
                <div
                  className="absolute bottom-0 right-0 flex h-4 w-4 items-center justify-center rounded-tl-sm"
                  style={{ backgroundColor: meta.color }}
                >
                  <Icon className="h-2.5 w-2.5 text-ink-on-fill" />
                </div>
              </div>
              <span className="text-xs font-medium text-center" style={{ color: meta.color }}>
                {meta.name}
              </span>

              {mode === 'sovereign' && ollamaModels.length > 0 && (
                <select aria-label={`Modèle du conseiller : ${meta.name}`}
                  title={selectedModels[role] || defaultModel}
                  value={selectedModels[role] || defaultModel}
                  onChange={(e) => onModelChange(role, e.target.value)}
                  className="mt-1 w-full text-sm px-1 py-0.5 bg-surface border border-border/50 rounded-sm text-text-muted"
                >
                  {ollamaModels.map((m) => (
                    <option key={m.name} value={m.name}>
                      {m.name} {m.size > 0 ? `(${formatSize(m.size)})` : ''}
                    </option>
                  ))}
                </select>
              )}
            </motion.div>
          );
        })}
      </div>
    </div>
  );
}
