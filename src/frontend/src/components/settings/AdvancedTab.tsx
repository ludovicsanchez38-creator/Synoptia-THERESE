// Onglet Avancé - Paramètres THÉRÈSE
// Regroupe : Stockage, Accessibilité, Performance, Limites, CRM Sync

import { useId, useRef, useState } from 'react';
import { Database, FolderOpen, Check, ChevronDown } from '../../lib/icones';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { PerformanceTab } from './PerformanceTab';
import { LimitsTab } from './LimitsTab';
import { CRMSyncPanel } from './CRMSyncPanel';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import * as api from '../../services/api';

export interface AdvancedTabProps {
  stats: api.Stats | null;
  workingDir: string | null;
  avertissementFacturation?: string | null;
  onSelectWorkingDir: () => void;
  onRefreshStats?: () => void;
}

// Section dépliable
function CollapsibleSection({
  title,
  defaultOpen = false,
  children,
}: {
  title: string;
  defaultOpen?: boolean;
  children: React.ReactNode;
}) {
  const [isOpen, setIsOpen] = useState(defaultOpen);
  const panelId = useId();

  return (
    <div className="border border-border/30 rounded-md overflow-hidden">
      <button
        onClick={() => setIsOpen(!isOpen)}
        aria-expanded={isOpen}
        aria-controls={panelId}
        className="w-full flex items-center justify-between px-4 py-3 bg-surface-elevated/30 hover:bg-surface-elevated/50 transition-colors text-left"
      >
        <span className="text-sm font-medium text-text">{title}</span>
        <ChevronDown className={`w-4 h-4 text-text-muted transition-transform ${isOpen ? 'rotate-180' : ''}`} />
      </button>
      {/* B-357 : le panneau reste monté et masqué, pour que aria-controls
          désigne toujours un élément présent. */}
      <div id={panelId} hidden={!isOpen} className="px-4 py-4 border-t border-border/20">
        {children}
      </div>
    </div>
  );
}

export function AdvancedTab({
  stats,
  workingDir,
  avertissementFacturation,
  onSelectWorkingDir,
  onRefreshStats,
}: AdvancedTabProps) {
  const porteeDuDossier = useId();
  const reglageDossier = useRef<HTMLDivElement>(null);
  return (
    <div className="space-y-3">
      {/* Comportement au lancement (US-005) */}
      <CollapsibleSection title="Comportement au lancement">
        <StartupBehavior />
      </CollapsibleSection>

      {/* Stockage */}
      <CollapsibleSection title="Stockage des données" defaultOpen>
        <div className="space-y-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-sm bg-accent-tint border-[1.5px] border-[var(--btn-ink)] flex items-center justify-center">
              <Database className="w-5 h-5 text-accent" />
            </div>
            <div>
              <p className="text-xs text-text-muted">
                Tes données sont stockées localement sur ta machine
              </p>
            </div>
          </div>

          {/* Dossier de travail */}
          <div ref={reglageDossier} className="scroll-mb-2 space-y-2">
            <div className="flex items-center justify-between">
              <label className="text-sm text-text-muted">Dossier de travail</label>
              <Button
                variant="ghost"
                size="sm"
                aria-describedby={porteeDuDossier}
                onFocus={(event) => {
                  // Au clavier, montrer la portée du choix avant d’ouvrir le sélecteur.
                  // Ne pas déplacer le bouton sous le pointeur pendant un clic.
                  if (event.currentTarget.matches(':focus-visible')) {
                    reglageDossier.current?.scrollIntoView?.({ block: 'nearest' });
                  }
                }}
                onClick={onSelectWorkingDir}
              >
                <FolderOpen className="w-4 h-4 mr-2" />
                Parcourir
              </Button>
            </div>
            <div className="p-3 bg-background/40 rounded-md border border-border/30">
              <p className="text-xs text-text font-mono truncate">
                {workingDir || 'Non configuré'}
              </p>
            </div>
            <p id={porteeDuDossier} className="text-sm text-text-muted">
              L’explorateur s’ouvre sur ce dossier. Si tu as installé le connecteur Fichiers
              (Filesystem) du catalogue, ce dossier remplace le précédent dans ses réglages.
              Si le connecteur était actif, THÉRÈSE tente de le relancer.
            </p>
            {avertissementFacturation && <Alerte ton="attention">{avertissementFacturation}</Alerte>}
          </div>

          {stats && (
            <>
              <div className="grid grid-cols-4 gap-2">
                <StatCard label="Conversations" value={stats.entities.conversations} />
                <StatCard label="Messages" value={stats.entities.messages} />
                <StatCard label="Contacts" value={stats.entities.contacts} />
                <StatCard label="Projets" value={stats.entities.projects} />
              </div>
              <div className="flex items-center gap-2 px-3 py-2 bg-[var(--color-success-tint)] border border-success/40 rounded-md">
                <Check className="w-4 h-4 text-success" />
                <span className="text-sm text-success">Stockées sur cette machine</span>
              </div>
            </>
          )}
        </div>
      </CollapsibleSection>

      {/* Performance */}
      <CollapsibleSection title="Performance">
        <PerformanceTab />
      </CollapsibleSection>

      {/* Limites & Consommation */}
      <CollapsibleSection title="Limites & Consommation">
        <LimitsTab />
      </CollapsibleSection>

      {/* CRM Google Sheets */}
      <CollapsibleSection title="Synchronisation CRM">
        <CRMSyncPanel onSyncComplete={onRefreshStats} />
      </CollapsibleSection>
    </div>
  );
}

function StartupBehavior() {
  const skipDashboard = usePersonalisationStore((state) => state.skipDashboard ?? false);
  const setSkipDashboard = usePersonalisationStore((state) => state.setSkipDashboard);
  // B-230 : le libellé visible EST le nom accessible. Un `aria-label` recopié
  // à la main diverge du texte affiché à la première retouche (cf B-233).
  const libelleId = useId();

  const handleToggle = () => {
    setSkipDashboard(!skipDashboard);
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div>
          <p id={libelleId} className="text-sm text-text">Ouvrir sur le chat directement</p>
          <p className="text-xs text-text-muted mt-0.5">
            Ne pas afficher l'Accueil au lancement (aller directement au chat)
          </p>
        </div>
        <button
          onClick={handleToggle}
          className={`relative w-11 h-6 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background ${
            skipDashboard ? 'bg-accent' : 'bg-border'
          }`}
          role="switch"
          aria-checked={skipDashboard}
          aria-labelledby={libelleId}
        >
          <span
            className={`inline-block h-4 w-4 transform rounded-full bg-ink-on-fill transition-transform ${
              skipDashboard ? 'translate-x-6' : 'translate-x-1'
            }`}
          />
        </button>
      </div>
    </div>
  );
}

function StatCard({ label, value }: { label: string; value: number }) {
  return (
    <div className="p-2 bg-background/40 rounded-md border border-border/30 text-center">
      <p className="text-lg font-bold text-text">{value.toLocaleString('fr-FR')}</p>
      <p className="text-xs text-text-muted">{label}</p>
    </div>
  );
}
