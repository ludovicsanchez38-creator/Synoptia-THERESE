import { useState, useEffect, useRef, useCallback } from 'react';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import {
  Wrench,
  Plus,
  Play,
  Square,
  RefreshCw,
  Trash2,
  Check,
  AlertCircle,
  ChevronDown,
  ChevronRight,
  Download,
  Server,
  Zap,
  Globe,
  Briefcase,
  BarChart3,
  CreditCard,
  Search,
  Megaphone,
  Settings2,
  MessageCircle,
  Star,
  ExternalLink,
  ShieldAlert,
  Eye,
  EyeOff,
} from '../../lib/icones';
import { motion, AnimatePresence } from 'framer-motion';
import { Button } from '../ui/Button';
import { EnvVarModal } from './EnvVarModal';
import { erreurDesVariables, libelleVariable, variablesAEnvoyer, type VariableSaisie } from './variablesConnecteurs';
import * as api from '../../services/api';
import { Z_LAYER } from '../../styles/z-layers';
import { Spinner } from '../ui/Spinner';
import { replierPourRecherche } from '../../lib/replierPourRecherche';

function correspondAuCatalogue(serveur: api.MCPServer, entree: api.MCPPreset) {
  return serveur.command === entree.command
    && serveur.args.length === entree.args.length
    && entree.args.every((argument, index) => argument === '{WORKING_DIRECTORY}'
      ? Boolean(serveur.args[index])
      : argument === serveur.args[index]);
}

function AccesFichiers({ serveur }: { serveur: api.MCPServer }) {
  const [verification, setVerification] = useState<{ serveur: api.MCPServer; dossier: string } | null>(null);

  useEffect(() => {
    if (serveur.status !== 'running') return;
    const controleur = new AbortController();
    let reprise: ReturnType<typeof setTimeout> | undefined;

    async function verifier() {
      const reponse = await api.lireAccesFichiers(serveur.id, controleur.signal).catch(() => null);
      if (controleur.signal.aborted) return false;
      if (reponse?.etat === 'verifie' && reponse.dossier) {
        setVerification({ serveur, dossier: reponse.dossier });
      }
      return reponse === null || reponse.etat === 'a_verifier';
    }

    // Une coupure brève ne demande pas de rouvrir la fiche. Une seule reprise
    // évite de solliciter sans fin un connecteur dont le dossier reste invérifiable.
    void verifier().then((aReprendre) => {
      if (aReprendre && !controleur.signal.aborted) {
        reprise = setTimeout(() => { void verifier(); }, 3000);
      }
    });
    return () => {
      controleur.abort();
      clearTimeout(reprise);
    };
  }, [serveur]);

  return <p className="text-xs text-text-muted [overflow-wrap:anywhere]">
    {verification?.serveur === serveur
      ? `Dossier autorisé par le connecteur · ${verification.dossier}`
      : serveur.status === 'running' || serveur.status === 'starting'
        ? 'Dossier à vérifier'
        : 'Accès indisponible'}
  </p>;
}

// ============================================================
// PresetCategory - Groupe de presets avec header repliable
// ============================================================

interface PresetCategoryProps {
  category: string;
  label: string;
  icon: React.ReactNode;
  presets: api.MCPPreset[];
  servers: api.MCPServer[];
  serveursLisibles: boolean;
  installationsEnCours: ReadonlySet<string>;
  onInstall: (presetId: string) => void;
  defaultCollapsed?: boolean;
  /** 0.90.2 : commande absente -> le conseil du bandeau « Prérequis manquants ». */
  commandesAbsentes?: Readonly<Record<string, string>>;
}

function PresetCategory({
  category,
  label,
  icon,
  presets,
  servers,
  serveursLisibles,
  installationsEnCours,
  onInstall,
  defaultCollapsed = false,
  commandesAbsentes = {},
}: PresetCategoryProps) {
  const [collapsed, setCollapsed] = useState(defaultCollapsed);
  // B-871 : le repli n'était qu'un état initial ; une recherche saisie après
  // le montage qui ne ramène que des presets avancés laissait un en-tête
  // replié et aucune carte. Un filtre déplie, la fin du filtre replie.
  useEffect(() => {
    setCollapsed(defaultCollapsed);
  }, [defaultCollapsed]);
  const panelId = `mcp-preset-category-${category}`;

  return (
    <div>
      {/* Category header */}
      <button
        onClick={() => setCollapsed(!collapsed)}
        aria-expanded={!collapsed}
        aria-controls={panelId}
        className="flex items-center gap-2 w-full text-left mb-2 group"
      >
        <span className="text-accent-cyan-ink group-hover:underline transition-colors">
          {icon}
        </span>
        <span className="text-xs font-semibold text-text-muted uppercase tracking-wider">
          {label}
        </span>
        <div className="flex-1 h-px bg-border/30" />
        {collapsed ? (
          <ChevronRight className="w-3.5 h-3.5 text-text-muted" />
        ) : (
          <ChevronDown className="w-3.5 h-3.5 text-text-muted" />
        )}
      </button>

      {/* Preset cards */}
      <AnimatePresence initial={false}>
        {!collapsed && (
          <motion.div
            id={panelId}
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2 }}
            className="overflow-hidden"
          >
            <div className="grid grid-cols-2 gap-2">
              {presets.map((preset) => {
                const correspondants = servers.filter((s) => correspondAuCatalogue(s, preset));
                const runningServer = serveursLisibles && correspondants.some((s) => s.status === 'running');
                const isInstalled = correspondants.length > 0;
                const isStarting = serveursLisibles && correspondants.some((s) => s.status === 'starting');
                const statutInstalle = !serveursLisibles
                  ? 'Installé : état à vérifier'
                  : isStarting ? 'Installé : démarrage en cours'
                    : 'Installé mais inactif : à démarrer depuis les connecteurs';
                const isInstalling = installationsEnCours.has(preset.id);
                const actionInstallation = isInstalled ? `${preset.name} est installé`
                  : isInstalling ? `Installation en cours pour ${preset.name}`
                    : `Installer ${preset.name}`;
                // B-1193 : le risque se lit avant le clic qui installe et démarre.
                const risqueSignale = (preset.risk_level === 'high' || preset.risk_level === 'medium') && Boolean(preset.risk_warning);
                const idRisque = `mcp-risque-${preset.id}`;
                // 0.90.2 : sans sa commande (uvx, npx), la carte le dit elle-même ;
                // le message du clic part en haut de Paramètres, hors de la vue.
                const conseilAbsent = !isInstalled ? commandesAbsentes[preset.command] : undefined;
                const idAbsent = `mcp-absent-${preset.id}`;
                const descriptions = [risqueSignale && idRisque, conseilAbsent !== undefined && idAbsent].filter(Boolean).join(' ');

                return (
                  <div
                    key={preset.id}
                    className={`relative p-3 rounded-md border text-left transition-all ${
                      runningServer
                        ? 'bg-[var(--color-success-tint)] border-success/40 cursor-default'
                        : isInstalled
                        ? 'bg-background/60 border-border/50 cursor-default opacity-60'
                        : isInstalling
                        ? 'bg-accent-cyan/10 border-accent-cyan/30 cursor-wait'
                        : 'bg-background/60 border-border/50 hover:border-accent-cyan/50'
                    }`}
                  >
                    <button
                      type="button"
                      aria-label={actionInstallation}
                      aria-describedby={descriptions || undefined}
                      onClick={() => onInstall(preset.id)}
                      disabled={isInstalled}
                      aria-disabled={isInstalling || undefined}
                      data-preset-installation={preset.id}
                      className="absolute inset-0 z-0 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    />
                    <div className="pointer-events-none relative z-10 flex items-center justify-between mb-1">
                      <div className="flex items-center gap-1.5">
                        <span className="text-sm font-medium text-text">{preset.name}</span>
                        {preset.popular && (
                          <Star className="w-3 h-3 text-warning fill-yellow-400" />
                        )}
                        {preset.risk_level === 'high' && (
                          <span className="flex items-center gap-0.5 px-1 py-0.5 rounded-sm text-xs font-medium bg-[var(--color-error-tint)] text-error" title={preset.risk_warning}>
                            <ShieldAlert className="w-2.5 h-2.5" />
                            Élevé
                          </span>
                        )}
                        {preset.risk_level === 'medium' && (
                          <span className="flex items-center gap-0.5 px-1 py-0.5 rounded-sm text-xs font-medium bg-[var(--color-warning-tint)] text-warning" title={preset.risk_warning}>
                            <ShieldAlert className="w-2.5 h-2.5" />
                            Moyen
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1">
                        {preset.url && (
                          <a
                            href={preset.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="pointer-events-auto p-0.5 hover:bg-border/30 rounded-sm transition-colors"
                            title={`Voir ${preset.name}`}
                            aria-label={`Voir le site de ${preset.name}`}
                          >
                            <ExternalLink className="w-3 h-3 text-text-muted hover:text-accent-cyan-ink" />
                          </a>
                        )}
                        {isInstalling && <Spinner taille="bouton" className="text-accent-cyan-ink" />}
                        {!isInstalling && runningServer && <Check className="w-4 h-4 text-success" />}
                        {!isInstalling && isInstalled && !runningServer && (
                          <span role="img" aria-label={statutInstalle} title={statutInstalle}>
                            {isStarting
                              ? <Spinner taille="bouton" aria-hidden="true" />
                              : <AlertCircle aria-hidden="true" className="w-4 h-4 text-warning" />}
                          </span>
                        )}
                      </div>
                    </div>
                    <p className="pointer-events-none relative z-10 text-xs text-text-muted line-clamp-2">{preset.description}</p>
                    {risqueSignale && (
                      <p
                        id={idRisque}
                        className={`pointer-events-none relative z-10 text-xs mt-1 ${preset.risk_level === 'high' ? 'text-error' : 'text-warning'}`}
                      >
                        {preset.risk_warning}
                      </p>
                    )}
                    {conseilAbsent !== undefined && (
                      <p id={idAbsent} className="pointer-events-none relative z-10 text-xs text-warning mt-1">
                        {`Indisponible sur cet ordinateur : ${conseilAbsent}`.trim()}
                      </p>
                    )}
                    {preset.env_required && preset.env_required.length > 0 && (
                      <p className="pointer-events-none relative z-10 text-xs text-warning mt-1">
                        {/* 0.91 : « Adresse de ton Odoo », pas « ODOO_URL ». */}
                        Requiert: {preset.env_required.map(libelleVariable).join(', ')}
                      </p>
                    )}
                    {/* 0.93 : toute la carte est le bouton, et rien ne le montrait. Le bouton porte déjà le nom lu à voix haute. */}
                    {!isInstalled && !isInstalling && conseilAbsent === undefined && (
                      <p aria-hidden="true" className="pointer-events-none relative z-10 mt-2 text-sm font-semibold text-accent-cyan-ink">
                        Installer
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

// ============================================================
// ToolsPanel - Main component
// ============================================================

interface ToolsPanelProps {
  onError: (error: string | null) => void;
  /** 0.91 : ouvrir le catalogue filtré sur ce préréglage (« Odoo, connecteur complet »). */
  presetAOuvrir?: string;
}

export function ToolsPanel({ onError, presetAOuvrir }: ToolsPanelProps) {
  const [loading, setLoading] = useState(true);
  const [servers, setServers] = useState<api.MCPServer[]>([]);
  const [presets, setPresets] = useState<api.MCPPreset[]>([]);
  const [serveursLisibles, setServeursLisibles] = useState(true);
  const [catalogueLisible, setCatalogueLisible] = useState(true);
  const [status, setStatus] = useState<api.MCPStatus | null>(null);
  const [expandedServer, setExpandedServer] = useState<string | null>(null);
  const [showAddServer, setShowAddServer] = useState(false);
  const [showPresets, setShowPresets] = useState(false);
  const [serverToDelete, setServerToDelete] = useState<string | null>(null);
  const [suppressionEnCours, setSuppressionEnCours] = useState(false);
  const suppressionEnvoyee = useRef(false);
  const focusCatalogueApresSuppression = useRef(false);
  const catalogueRef = useRef<HTMLButtonElement>(null);

  const annulerSuppression = useCallback(() => {
    if (!suppressionEnvoyee.current) setServerToDelete(null);
  }, []);
  // B-896 : Échap vaut « Annuler » sur la question de suppression.
  useEffect(() => {
    if (!serverToDelete) return;
    return pushEscapeHandler(annulerSuppression);
  }, [serverToDelete, annulerSuppression]);
  // B-921 : la question se déclarait modale sans y mettre le focus ni le
  // rendre au bouton d'origine. Échap reste à la pile ci-dessus.
  const questionSuppressionRef = useRef<HTMLDivElement>(null);
  useDialogFocusTrap(questionSuppressionRef, { active: Boolean(serverToDelete) });
  useEffect(() => {
    if (!serverToDelete && focusCatalogueApresSuppression.current) {
      focusCatalogueApresSuppression.current = false;
      catalogueRef.current?.focus();
    }
  }, [serverToDelete]);
  const [installationsEnCours, setInstallationsEnCours] = useState<ReadonlySet<string>>(() => new Set());
  const demandesInstallation = useRef(new Set<string>());
  const [presetToConfig, setPresetToConfig] = useState<api.MCPPreset | null>(null);
  // 0.93 : le connecteur en erreur dont on ressaisit les accès ; il cède sa place au nouveau.
  const [serveurACorriger, setServeurACorriger] = useState<string | null>(null);
  const [presetToConfirm, setPresetToConfirm] = useState<api.MCPPreset | null>(null);
  const questionInstallationRef = useRef<HTMLDivElement>(null);
  useDialogFocusTrap(questionInstallationRef, {
    active: Boolean(presetToConfirm),
    onEscape: () => setPresetToConfirm(null),
    isolateBackground: true,
  });
  const [presetFilter, setPresetFilter] = useState('');
  // 0.91 (« Odoo, connecteur complet ») : le catalogue s'ouvre filtré sur le
  // préréglage demandé, une fois par demande ; l'utilisateur garde la main
  // sur le filtre ensuite.
  const presetDejaOuvert = useRef<string | null>(null);
  useEffect(() => {
    if (loading || !presetAOuvrir || presetDejaOuvert.current === presetAOuvrir) return;
    const entree = presets.find((p) => p.id === presetAOuvrir);
    if (!entree) return;
    presetDejaOuvert.current = presetAOuvrir;
    // 0.93 : la fenêtre restait en haut, sur le bouton du Pont. On amène sous les yeux
    // la fiche du connecteur déjà installé, sinon son entrée au catalogue.
    const installe = servers.find((s) => correspondAuCatalogue(s, entree));
    if (installe) {
      setExpandedServer(installe.id);
    } else {
      setShowPresets(true);
      setPresetFilter(entree.name);
    }
    window.setTimeout(() => {
      const cible = document.getElementById(installe ? `mcp-server-details-${installe.id}` : 'mcp-presets-panel');
      cible?.scrollIntoView?.({ block: installe ? 'nearest' : 'start' });
      if (!installe) cible?.querySelector<HTMLElement>('input')?.focus({ preventScroll: true });
    }, 350);
  }, [loading, presetAOuvrir, presets, servers]);
  // BUG-083 : vérification des prérequis système (npx, etc.)
  const [requirementsCheck, setRequirementsCheck] = useState<api.MCPRequirementsCheck | null>(null);
  const commandesAbsentes: Record<string, string> = {};
  if (requirementsCheck && !requirementsCheck.all_satisfied) {
    for (const [commande, etatCommande] of Object.entries(requirementsCheck.commands)) {
      if (!etatCommande.available) {
        commandesAbsentes[commande] = etatCommande.aide || requirementsCheck.help_message
          || `${commande} n'est pas installé.`;
      }
    }
  }

  // New server form
  const [newServer, setNewServer] = useState({
    name: '',
    command: '',
    args: '',
    enabled: true,
  });
  // 0.91 (point 17 quater) : un serveur réglé par variables (Odoo : ODOO_URL,
  // ODOO_API_KEY...) s'ajoute aussi à la main ; le moteur chiffre les valeurs.
  const [variables, setVariables] = useState<(VariableSaisie & { visible: boolean })[]>([]);
  const erreurVariables = erreurDesVariables(variables);
  const [addingServer, setAddingServer] = useState(false);

  const actualisation = useRef<AbortController | null>(null);
  const refreshStatus = useCallback(async (relireCatalogue = false) => {
    actualisation.current?.abort();
    const controleur = new AbortController();
    actualisation.current = controleur;
    const [liste, bilan, catalogue] = await Promise.allSettled([
      api.listMCPServers(controleur.signal),
      api.getMCPStatus(controleur.signal),
      relireCatalogue ? api.listMCPPresets(controleur.signal) : null,
    ]);
    if (controleur.signal.aborted) return;
    actualisation.current = null;
    setServeursLisibles(liste.status === 'fulfilled');
    setStatus(bilan.status === 'fulfilled' ? bilan.value : null);
    if (relireCatalogue) {
      const entrees = catalogue.status === 'fulfilled' ? catalogue.value : null;
      setCatalogueLisible(entrees !== null);
      setPresets(entrees ?? []);
    }
    if (liste.status === 'fulfilled') {
      setServers((precedents) => {
        const parId = new Map(precedents.map((serveur) => [serveur.id, serveur]));
        // Garder les fiches identiques pour préserver leurs vérifications de dossier en cours.
        return liste.value.map((serveur) => {
          const precedent = parId.get(serveur.id);
          return precedent && JSON.stringify(precedent) === JSON.stringify(serveur) ? precedent : serveur;
        });
      });
    }
  }, []);

  const surveiller = !loading && (!serveursLisibles || !catalogueLisible
    || servers.some((s) => s.status === 'starting' || s.status === 'running'));
  useEffect(() => {
    if (!surveiller) return;
    const intervalle = setInterval(() => {
      if (!actualisation.current) void refreshStatus(!catalogueLisible);
    }, 3000);
    return () => clearInterval(intervalle);
  }, [surveiller, catalogueLisible, refreshStatus]);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      await refreshStatus(true);

      // BUG-083 : vérifier les prérequis système en parallèle
      try {
        const reqCheck = await api.checkMCPPresetRequirements();
        setRequirementsCheck(reqCheck);
      } catch {
        // Silencieux si le check échoue (endpoint optionnel)
      }
    } finally {
      setLoading(false);
    }
  }, [refreshStatus]);

  useEffect(() => {
    void loadData();
    return () => actualisation.current?.abort();
  }, [loadData]);

  async function handleStartServer(serverId: string) {
    try {
      const updated = await api.startMCPServer(serverId);
      setServers((prev) => prev.map((s) => (s.id === serverId ? updated : s)));
    } catch (err) {
      onError(`Erreur: ${err instanceof Error ? err.message : 'Impossible de démarrer le serveur'}`);
    } finally {
      // 0.90.2 : en échec, la route répond 500 ; la fiche relit quand même
      // l'état du moteur pour montrer la phrase et le détail à jour.
      await refreshStatus();
    }
  }

  async function handleStopServer(serverId: string) {
    try {
      const updated = await api.stopMCPServer(serverId);
      setServers((prev) => prev.map((s) => (s.id === serverId ? updated : s)));
      await refreshStatus();
    } catch (err) {
      onError(`Erreur: ${err instanceof Error ? err.message : 'Impossible d\'arrêter le serveur'}`);
    }
  }

  async function handleRestartServer(serverId: string) {
    try {
      const updated = await api.restartMCPServer(serverId);
      setServers((prev) => prev.map((s) => (s.id === serverId ? updated : s)));
    } catch (err) {
      onError(`Erreur: ${err instanceof Error ? err.message : 'Impossible de redémarrer le serveur'}`);
    } finally {
      await refreshStatus();
    }
  }

  async function confirmDelete() {
    if (!serverToDelete || suppressionEnvoyee.current) return;
    suppressionEnvoyee.current = true;
    setSuppressionEnCours(true);

    try {
      await api.deleteMCPServer(serverToDelete);
      setServers((precedents) => precedents.filter((serveur) => serveur.id !== serverToDelete));
      setExpandedServer((ouvert) => ouvert === serverToDelete ? null : ouvert);
      setStatus(null);
      focusCatalogueApresSuppression.current = true;
      onError(null);
      void refreshStatus(true);
    } catch (err) {
      const errorMsg = err instanceof Error ? err.message : 'Impossible de supprimer le serveur';
      onError(`Erreur suppression: ${errorMsg}`);
    } finally {
      suppressionEnvoyee.current = false;
      setSuppressionEnCours(false);
      setServerToDelete(null);
    }
  }

  async function handleAddServer() {
    if (!newServer.name.trim() || !newServer.command.trim()) {
      onError('Nom et commande requis');
      return;
    }
    if (erreurVariables) {
      onError(erreurVariables);
      return;
    }

    setAddingServer(true);
    try {
      const created = await api.createMCPServer({
        name: newServer.name,
        command: newServer.command,
        args: newServer.args.split(' ').filter((a) => a.trim()),
        env: variablesAEnvoyer(variables),
        enabled: newServer.enabled,
      });
      setServers((prev) => [...prev, created]);
      setNewServer({ name: '', command: '', args: '', enabled: true });
      setVariables([]);
      setShowAddServer(false);
      await refreshStatus();
    } catch (err) {
      onError(`Erreur: ${err instanceof Error ? err.message : 'Impossible d\'ajouter le serveur'}`);
    } finally {
      setAddingServer(false);
    }
  }

  async function handleInstallPreset(presetId: string) {
    if (demandesInstallation.current.has(presetId)) return;
    const preset = presets.find((p) => p.id === presetId);
    if (!preset) return;

    // Check if already installed (éviter doublons)
    const alreadyInstalled = servers.some((s) => correspondAuCatalogue(s, preset));
    if (alreadyInstalled) {
      onError(`${preset.name} est déjà installé`);
      return;
    }

    // Verifier les prerequis avant installation
    if (requirementsCheck && !requirementsCheck.all_satisfied) {
      const cmdCheck = requirementsCheck.commands[preset.command];
      if (cmdCheck && !cmdCheck.available) {
        // B-1473 : le conseil de CETTE commande (uvx n'est pas Node.js).
        onError(`Impossible d'installer ${preset.name} : la commande '${preset.command}' n'est pas disponible. ${cmdCheck.aide || requirementsCheck.help_message || ''}`.trim());
        return;
      }
    }

    // P-106 : un risque élevé exige un accord avant toute installation,
    // même lorsque le connecteur ne demande aucun paramètre.
    if (preset.risk_level === 'high') {
      setPresetToConfirm(preset);
      return;
    }

    await continueInstallPreset(preset);
  }

  async function continueInstallPreset(preset: api.MCPPreset) {
    // Check for required env vars - ouvrir modal si nécessaire
    if (preset.env_required && preset.env_required.length > 0) {
      setPresetToConfig(preset);
      return;
    }

    // Pas de clés requises, installer directement
    await doInstallPreset(preset.id, {});
  }

  async function handleEnvVarSubmit(envVars: Record<string, string>, variante?: string) {
    if (!presetToConfig) return;
    setPresetToConfig(null);
    if (serveurACorriger) {
      const ancien = serveurACorriger;
      setServeurACorriger(null);
      try {
        await api.deleteMCPServer(ancien);
      } catch (err) {
        onError(`Erreur: ${err instanceof Error ? err.message : 'Impossible de corriger les accès'}`);
        return;
      }
      setServers((prev) => prev.filter((s) => s.id !== ancien));
      onError(null);
    }
    await doInstallPreset(presetToConfig.id, envVars, variante);
  }

  async function doInstallPreset(presetId: string, envVars: Record<string, string>, variante?: string) {
    if (demandesInstallation.current.has(presetId)) return;
    demandesInstallation.current.add(presetId);
    setInstallationsEnCours(new Set(demandesInstallation.current));

    try {
      // Install preset
      const installed = variante
        ? await api.installMCPPreset(presetId, envVars, variante)
        : await api.installMCPPreset(presetId, envVars);
      // Repartir du catalogue avant que la carte installée devienne inactive.
      if (document.activeElement?.getAttribute('data-preset-installation') === presetId) {
        catalogueRef.current?.focus();
      }
      setServers((prev) => [...prev, installed]);
      setPresets((prev) =>
        prev.map((p) => (p.id === presetId ? { ...p, installed: true } : p))
      );

      // Verifier si le serveur a demarre correctement
      if (installed.status === 'error') {
        // Lot odoo2 : une phrase qui dit quoi vérifier quand le préréglage en
        // a une ; la trace reste dans la fiche du connecteur, repliée.
        // Lot odoo3 : la phrase du moteur (refus connu traduit) passe d'abord.
        const aide = installed.aide ?? presets.find((p) => p.id === presetId)?.aide_demarrage;
        // 0.93 : le message du haut est hors de vue ; la fiche s'ouvre, avec sa cause et de quoi corriger.
        setExpandedServer(installed.id);
        window.setTimeout(() => document.getElementById(`mcp-server-details-${installed.id}`)?.scrollIntoView?.({ block: 'nearest' }), 350);
        onError(aide ?? installed.name + ' installé mais erreur au démarrage : ' + (installed.error || 'Consulte les détails du connecteur, puis réessaie de le démarrer.'));
      } else if (installed.status !== 'running') {
        // Auto-start seulement si pas deja running (le backend demarre deja)
        try {
          await handleStartServer(installed.id);
        } catch (startErr) {
          console.error('Failed to auto-start server:', startErr);
        }
      }

      await refreshStatus();
    } catch (err) {
      onError(`Erreur: ${err instanceof Error ? err.message : 'Impossible d\'installer le preset'}`);
    } finally {
      demandesInstallation.current.delete(presetId);
      setInstallationsEnCours(new Set(demandesInstallation.current));
    }
  }

  function getStatusBadge(serverStatus: api.MCPServerStatus | null) {
    switch (serverStatus) {
      case 'running':
        return (
          <span className="px-2 py-0.5 rounded-sm text-xs font-medium bg-[var(--color-success-tint)] text-success">
            Actif
          </span>
        );
      case 'starting':
        return (
          <span className="px-2 py-0.5 rounded-sm text-xs font-medium bg-[var(--color-warning-tint)] text-warning">
            Démarrage...
          </span>
        );
      case 'error':
        return (
          <span className="px-2 py-0.5 rounded-sm text-xs font-medium bg-[var(--color-error-tint)] text-error">
            Erreur
          </span>
        );
      case 'stopped':
      case null:
        return (
          <span className="px-2 py-0.5 rounded-sm text-xs font-medium bg-border/50 text-text-muted">
            {serverStatus === 'stopped' ? 'Arrêté' : 'État à vérifier'}
          </span>
        );
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-32">
        <Spinner taille="zone" className="text-accent-cyan-ink" />
      </div>
    );
  }

  const installations = servers.map((serveur) => ({
    serveur,
    etat: serveursLisibles ? serveur.status : null,
    preset: presets.find((entree) => correspondAuCatalogue(serveur, entree)),
  }));
  const groupes = [
    { id: 'fichiers', titre: 'Fichiers', installations: installations.filter(({ preset }) => preset?.id === 'filesystem') },
    { id: 'catalogue', titre: 'Autres connecteurs installés', installations: installations.filter(({ preset }) => preset && preset.id !== 'filesystem') },
    { id: 'personnalises', titre: 'Personnalisés', installations: installations.filter(({ preset }) => !preset) },
  ];

  return (
    <div className="space-y-4">
      {/* Catalogue et accès aux réglages manuels */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-sm bg-accent-tint border-[1.5px] border-[var(--btn-ink)] flex items-center justify-center">
            <Wrench className="w-5 h-5 text-accent" />
          </div>
          <div>
            <h3 className="font-semibold text-text">Connecteurs supplémentaires</h3>
            {serveursLisibles && status && <p className="text-xs text-text-muted">
              {status.running_servers} actif(s) sur {status.total_servers} ·{' '}
              {status.total_tools || 0} outil{status.total_tools === 1 ? '' : 's'} disponible{status.total_tools === 1 ? '' : 's'}
            </p>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button ref={catalogueRef} variant="ghost" size="sm" onClick={() => setShowPresets(!showPresets)} aria-expanded={showPresets} aria-controls="mcp-presets-panel">
            <Download className="w-4 h-4 mr-2" />
            Catalogue des connecteurs
          </Button>
        </div>
      </div>

      {/* Presets Panel */}
      <AnimatePresence>
        {showPresets && (
          <motion.div
            id="mcp-presets-panel"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="overflow-hidden"
          >
            <div className="p-4 bg-background/40 rounded-md border border-border/30 space-y-4">
              {!catalogueLisible && (
                <p role="status" className="text-sm text-text-muted">Le catalogue est indisponible pour le moment.</p>
              )}
              <div className="flex items-center justify-between mb-1">
                <div className="flex items-center gap-2">
                  <Zap className="w-4 h-4 text-accent-cyan-ink" />
                  <span className="text-sm font-medium text-text">
                    Connecteurs disponibles
                    <span className="text-text-muted font-normal ml-1">({presets.length})</span>
                  </span>
                </div>
              </div>

              {/* BUG-083 : Avertissement si npx manquant */}
              {requirementsCheck && !requirementsCheck.all_satisfied && (
                <div className="flex items-start gap-2 px-3 py-2 bg-[var(--color-warning-tint)] border border-warning/40 rounded-md">
                  <AlertCircle className="w-4 h-4 text-warning shrink-0 mt-0.5" />
                  <div className="text-xs text-warning">
                    <p className="font-medium mb-1">Prérequis manquants</p>
                    {Object.entries(requirementsCheck.commands)
                      .filter(([, v]) => !v.available)
                      .map(([cmd, v]) => (
                        <div key={cmd}>
                          <p className="text-warning">
                            <code className="bg-[var(--color-warning-tint)] px-1 rounded-sm">{cmd}</code> non trouvé sur le système
                          </p>
                          {/* B-1473 : un conseil par commande manquante. */}
                          {v.aide && <p className="mt-0.5 text-warning">{v.aide}</p>}
                        </div>
                      ))}
                  </div>
                </div>
              )}

              {/* Barre de recherche */}
              <input
                type="text"
                aria-label="Rechercher dans le catalogue"
                value={presetFilter}
                onChange={(e) => setPresetFilter(e.target.value)}
                placeholder="Nom ou catégorie"
                className="w-full px-3 py-1.5 bg-background/60 border border-border/50 rounded-md text-sm text-text placeholder:text-text-muted focus:outline-none focus:ring-2 focus:ring-ring/50"
              />

              {(() => {
                const CATEGORY_LABELS: Record<string, string> = {
                  essentiels: 'Essentiels',
                  productivite: 'Productivité',
                  recherche: 'Recherche',
                  marketing: 'Marketing',
                  crm: 'CRM & Ventes',
                  finance: 'Finance',
                  communication: 'Communication',
                  avance: 'Avancé',
                };
                // Filtrer par recherche
                // B-1214 : accents repliés des deux côtés ; « Avancé » tapé tel
                // qu'affiché retrouve la catégorie « avance ». B-1228 : le
                // libellé affiché compte aussi (« CRM & Ventes »).
                const filter = replierPourRecherche(presetFilter.trim());
                const filteredPresets = filter
                  ? presets.filter((p) =>
                      replierPourRecherche(p.name).includes(filter) ||
                      (p.id === 'filesystem' && 'fichiers'.includes(filter)) ||
                      replierPourRecherche(p.description).includes(filter) ||
                      replierPourRecherche(p.category || '').includes(filter) ||
                      replierPourRecherche(CATEGORY_LABELS[p.category || ''] ?? '').includes(filter)
                    )
                  : presets;

                // Grouper les presets par categorie
                const CATEGORY_ORDER = ['essentiels', 'productivite', 'recherche', 'marketing', 'crm', 'finance', 'communication', 'avance'];
                const CATEGORY_ICONS: Record<string, React.ReactNode> = {
                  essentiels: <Globe className="w-3.5 h-3.5" />,
                  productivite: <Briefcase className="w-3.5 h-3.5" />,
                  recherche: <Search className="w-3.5 h-3.5" />,
                  marketing: <Megaphone className="w-3.5 h-3.5" />,
                  crm: <BarChart3 className="w-3.5 h-3.5" />,
                  finance: <CreditCard className="w-3.5 h-3.5" />,
                  communication: <MessageCircle className="w-3.5 h-3.5" />,
                  avance: <Settings2 className="w-3.5 h-3.5" />,
                };

                const grouped: Record<string, api.MCPPreset[]> = {};
                for (const preset of filteredPresets) {
                  const cat = preset.category || 'essentiels';
                  if (!grouped[cat]) grouped[cat] = [];
                  grouped[cat].push(preset);
                }

                const categories = CATEGORY_ORDER.filter((cat) => grouped[cat]?.length);

                if (categories.length === 0 && filter) {
                  return (
                    <p className="text-sm text-text-muted text-center py-4">
                      Aucun preset pour "{presetFilter}"
                    </p>
                  );
                }

                return categories.map((cat) => (
                  <PresetCategory
                    key={cat}
                    category={cat}
                    label={CATEGORY_LABELS[cat] || cat}
                    icon={CATEGORY_ICONS[cat]}
                    presets={grouped[cat]}
                    servers={servers}
                    serveursLisibles={serveursLisibles}
                    installationsEnCours={installationsEnCours}
                    onInstall={handleInstallPreset}
                    defaultCollapsed={cat === 'avance' && !filter}
                    commandesAbsentes={commandesAbsentes}
                  />
                ));
              })()}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {groupes.map(({ id, titre, installations: groupe }) => {
        if (id !== 'fichiers' && groupe.length === 0) return null;
        return (
          <section key={id} aria-labelledby={`connecteurs-${id}-titre`} className="space-y-2">
            <h4 id={`connecteurs-${id}-titre`} className="font-medium text-text">{titre}</h4>
            {groupe.length === 0 && (
              <p className="text-sm text-text-muted">
                {!serveursLisibles ? 'Impossible de vérifier les connecteurs installés.'
                  : !catalogueLisible ? 'Impossible d’identifier Fichiers sans le catalogue.'
                  : 'Aucun connecteur Fichiers identifié. Retrouve-le dans le catalogue.'}
              </p>
            )}
            {groupe.map(({ serveur: server, etat, preset: entree }) => (
              <div
                key={server.id}
                className="bg-background/40 rounded-md border border-border/30 overflow-hidden"
              >
                {/* Server Header */}
                <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2 p-3">
                  <button
                    type="button"
                    aria-expanded={expandedServer === server.id}
                    aria-controls={`mcp-server-details-${server.id}`}
                    className="flex min-w-0 cursor-pointer items-center gap-3 text-left transition-opacity hover:opacity-80"
                    onClick={() => setExpandedServer(expandedServer === server.id ? null : server.id)}
                  >
                    <div className={`h-2 w-2 shrink-0 rounded-full ${
                      etat === 'running' ? 'bg-success-fill animate-pulse' :
                      etat === 'starting' ? 'bg-warning-fill animate-pulse' :
                      etat === 'error' ? 'bg-error-fill' : 'bg-border'
                    }`} />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <span className="min-w-0 text-sm font-medium text-text [overflow-wrap:anywhere]">{server.name}</span>
                        {getStatusBadge(etat)}
                      </div>
                      {etat !== null && id === 'fichiers' ? <AccesFichiers serveur={server} /> : (
                        <p className="text-xs text-text-muted">
                          {etat === null ? 'Accès à vérifier'
                            // Lot odoo3 : l'utilisateur lu au contrôle de connexion d'Odoo.
                            : etat === 'running' && server.connecte_en_tant_que ? `Connecté en tant que ${server.connecte_en_tant_que}`
                            : etat === 'running' ? 'Droits à vérifier dans le service d’origine' : 'Accès indisponible'}
                        </p>
                      )}
                    </div>
                  </button>

                  <div className="flex items-center gap-2">
                    {etat !== null && <span className="whitespace-nowrap text-xs text-text-muted">
                      {server.tools.length} outil{server.tools.length !== 1 ? 's' : ''}
                    </span>}
                    {/* Quick delete button for error servers */}
                    {etat === 'error' && (
                      <button
                        onClick={() => setServerToDelete(server.id)}
                        className="p-1 rounded-sm hover:bg-[var(--color-error-tint)] transition-colors"
                        title="Supprimer"
                        aria-label={`Supprimer ${server.name}`}
                      >
                        <Trash2 className="w-3 h-3 text-error" />
                      </button>
                    )}
                    <button
                      type="button"
                      aria-label={`${expandedServer === server.id ? 'Replier' : 'Déplier'} ${server.name}`}
                      aria-expanded={expandedServer === server.id}
                      aria-controls={`mcp-server-details-${server.id}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        setExpandedServer(expandedServer === server.id ? null : server.id);
                      }}
                      className="p-1"
                    >
                      {expandedServer === server.id ? (
                        <ChevronDown className="w-4 h-4 text-text-muted" />
                      ) : (
                        <ChevronRight className="w-4 h-4 text-text-muted" />
                      )}
                    </button>
                  </div>
                </div>

                {/* Server Details (Expanded) */}
                <AnimatePresence>
                  {expandedServer === server.id && (
                    <motion.div
                      id={`mcp-server-details-${server.id}`}
                      initial={{ height: 0, opacity: 0 }}
                      animate={{ height: 'auto', opacity: 1 }}
                      exit={{ height: 0, opacity: 0 }}
                      className="overflow-hidden border-t border-border/30"
                    >
                      <div className="p-3 space-y-3">
                        {/* Error message */}
                        {etat === 'error' && server.error && (
                          <div className="flex items-center gap-2 px-3 py-2 bg-[var(--color-error-tint)] border border-error/40 rounded-md">
                            <AlertCircle className="w-4 h-4 text-error shrink-0" />
                            {(server.aide ?? entree?.aide_demarrage) ? (
                              <div className="min-w-0 space-y-1 text-xs text-error">
                                <p>{server.aide ?? entree?.aide_demarrage}</p>
                                <details>
                                  <summary className="cursor-pointer">Détail technique</summary>
                                  <p className="[overflow-wrap:anywhere]">{server.error}</p>
                                </details>
                              </div>
                            ) : (
                              <span className="text-xs text-error">{server.error}</span>
                            )}
                          </div>
                        )}

                        {/* Actions */}
                        <div className="flex flex-wrap items-center gap-2">
                          {etat !== null && (
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              onClick={() => etat === 'running'
                                ? handleStopServer(server.id)
                                : handleStartServer(server.id)}
                            >
                              {etat === 'running'
                                ? <><Square className="w-4 h-4 mr-2" />Arrêter</>
                                : <><Play className="w-4 h-4 mr-2" />Démarrer</>}
                            </Button>
                          )}
                          {etat === 'error' && entree && (entree.env_required?.length ?? 0) > 0 && (
                            <Button
                              type="button"
                              variant="primary"
                              size="sm"
                              onClick={() => { setServeurACorriger(server.id); setPresetToConfig(entree); }}
                            >
                              Corriger mes accès
                            </Button>
                          )}
                          {etat === 'running' && (
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => handleRestartServer(server.id)}
                            >
                              <RefreshCw className="w-4 h-4 mr-2" />
                              Redémarrer
                            </Button>
                          )}
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setServerToDelete(server.id)}
                            className="text-error hover:text-error hover:bg-[var(--color-error-tint)]"
                          >
                            <Trash2 className="w-4 h-4 mr-2" />
                            Supprimer
                          </Button>
                        </div>

                        <details className="space-y-2">
                          <summary className="cursor-pointer text-xs font-medium text-text">Configuration avancée</summary>
                          <p className="break-all font-mono text-xs text-text-muted">{server.command} {server.args.join(' ')}</p>
                          {Object.keys(server.env).length > 0 && (
                            <p className="break-words text-xs text-text-muted">
                              Variables masquées · {Object.keys(server.env).join(', ')}
                            </p>
                          )}
                        </details>

                        {/* Tools list */}
                        {etat !== null && server.tools.length > 0 && (
                          <div>
                            <p className="text-xs text-text-muted mb-2">Outils disponibles :</p>
                            <div className="space-y-1">
                              {server.tools.map((tool) => (
                                <div
                                  key={tool.name}
                                  className="flex items-start gap-2 p-2 bg-background/60 rounded-md"
                                >
                                  <Wrench className="w-3 h-3 text-accent-cyan-ink mt-0.5 shrink-0" />
                                  <div>
                                    <p className="text-xs font-medium text-text">{tool.name}</p>
                                    <p className="text-xs text-text-muted line-clamp-2">
                                      {tool.description}
                                    </p>
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            ))}
          </section>
        );
      })}

      <details className="rounded-md border border-border/40 p-3">
        <summary className="cursor-pointer text-sm font-medium text-text">Configuration avancée</summary>
        <div className="mt-3 space-y-3">
          <Button variant="ghost" size="sm" onClick={() => setShowAddServer(!showAddServer)} aria-expanded={showAddServer} aria-controls="mcp-add-server-panel">
            <Plus className="w-4 h-4 mr-2" />
            Ajouter manuellement
          </Button>
          {/* Add Server Form */}
          <AnimatePresence>
            {showAddServer && (
              <motion.div
                id="mcp-add-server-panel"
                initial={{ height: 0, opacity: 0 }}
                animate={{ height: 'auto', opacity: 1 }}
                exit={{ height: 0, opacity: 0 }}
                className="overflow-hidden"
              >
                <div className="p-4 bg-background/40 rounded-md border border-border/30 space-y-3">
                  <div className="flex items-center gap-2 mb-3">
                    <Server className="w-4 h-4 text-accent-cyan-ink" />
                    <span className="text-sm font-medium text-text">Nouveau connecteur</span>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label htmlFor="toolspanel-nom" className="text-xs text-text-muted mb-1 block">Nom</label>
                      <input id="toolspanel-nom"
                        type="text"
                        value={newServer.name}
                        onChange={(e) => setNewServer((prev) => ({ ...prev, name: e.target.value }))}
                        placeholder="Mon serveur"
                        className="w-full px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text placeholder:text-text-muted focus:outline-none focus:ring-2 focus:ring-ring/50"
                      />
                    </div>
                    <div>
                      <label htmlFor="toolspanel-commande" className="text-xs text-text-muted mb-1 block">Commande</label>
                      <input id="toolspanel-commande"
                        type="text"
                        value={newServer.command}
                        onChange={(e) => setNewServer((prev) => ({ ...prev, command: e.target.value }))}
                        placeholder="npx"
                        className="w-full px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text placeholder:text-text-muted focus:outline-none focus:ring-2 focus:ring-ring/50"
                      />
                    </div>
                  </div>

                  <div>
                    <label htmlFor="toolspanel-arguments-separes-par-espace" className="text-xs text-text-muted mb-1 block">Arguments (séparés par espaces)</label>
                    <input id="toolspanel-arguments-separes-par-espace"
                      type="text"
                      value={newServer.args}
                      onChange={(e) => setNewServer((prev) => ({ ...prev, args: e.target.value }))}
                      placeholder="-y @anthropic/mcp-server-filesystem ~"
                      className="w-full px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text placeholder:text-text-muted focus:outline-none focus:ring-2 focus:ring-ring/50"
                    />
                  </div>

                  <fieldset className="space-y-2">
                    <legend className="text-xs text-text-muted mb-1">Variables d’environnement (adresse, clé API…)</legend>
                    {variables.map((variable, index) => (
                      <div key={index} className="flex items-center gap-2">
                        <input
                          aria-label={`Nom de la variable ${index + 1}`}
                          type="text"
                          value={variable.nom}
                          onChange={(e) => setVariables((prev) => prev.map((v, i) => i === index ? { ...v, nom: e.target.value } : v))}
                          placeholder="ODOO_URL"
                          className="flex-1 min-w-0 px-3 py-2 bg-background/60 border border-border/50 rounded-md text-sm text-text placeholder:text-text-muted focus:outline-none focus:ring-2 focus:ring-ring/50"
                        />
                        <div className="relative flex-1 min-w-0">
                          <input
                            aria-label={`Valeur de la variable ${index + 1}`}
                            type={variable.visible ? 'text' : 'password'}
                            value={variable.valeur}
                            onChange={(e) => setVariables((prev) => prev.map((v, i) => i === index ? { ...v, valeur: e.target.value } : v))}
                            placeholder="Valeur"
                            className="w-full px-3 py-2 pr-9 bg-background/60 border border-border/50 rounded-md text-sm text-text placeholder:text-text-muted focus:outline-none focus:ring-2 focus:ring-ring/50"
                          />
                          <button
                            type="button"
                            onClick={() => setVariables((prev) => prev.map((v, i) => i === index ? { ...v, visible: !v.visible } : v))}
                            aria-label={`Afficher la valeur de la variable ${index + 1}`}
                            aria-pressed={variable.visible}
                            className="absolute right-2 top-1/2 -translate-y-1/2 p-1 hover:bg-border/30 rounded-sm transition-colors"
                          >
                            {variable.visible
                              ? <EyeOff className="w-4 h-4 text-text-muted" />
                              : <Eye className="w-4 h-4 text-text-muted" />}
                          </button>
                        </div>
                        <button
                          type="button"
                          onClick={() => setVariables((prev) => prev.filter((_, i) => i !== index))}
                          aria-label={`Retirer la variable ${index + 1}`}
                          title="Retirer"
                          className="p-1 rounded-sm hover:bg-[var(--color-error-tint)] transition-colors"
                        >
                          <Trash2 className="w-3 h-3 text-error" />
                        </button>
                      </div>
                    ))}
                    {erreurVariables && (
                      <p role="alert" className="text-xs text-error">{erreurVariables}</p>
                    )}
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setVariables((prev) => [...prev, { nom: '', valeur: '', visible: false }])}
                    >
                      <Plus className="w-4 h-4 mr-2" />
                      Ajouter une variable
                    </Button>
                    {variables.length > 0 && (
                      <p className="text-xs text-text-muted">Les valeurs sont chiffrées et rangées sur cet ordinateur.</p>
                    )}
                  </fieldset>

                  <div className="flex items-center justify-between pt-2">
                    <label className="flex items-center gap-2 text-sm text-text">
                      <input
                        type="checkbox"
                        checked={newServer.enabled}
                        onChange={(e) => setNewServer((prev) => ({ ...prev, enabled: e.target.checked }))}
                        className="rounded-sm border-border bg-background"
                      />
                      Démarrer automatiquement
                    </label>
                    <div className="flex items-center gap-2">
                      <Button variant="ghost" size="sm" onClick={() => setShowAddServer(false)}>
                        Annuler
                      </Button>
                      <Button
                        variant="primary"
                        size="sm"
                        onClick={handleAddServer}
                        disabled={addingServer || !newServer.name.trim() || !newServer.command.trim() || Boolean(erreurVariables)}
                      >
                        {addingServer ? <Spinner taille="bouton" /> : 'Ajouter'}
                      </Button>
                    </div>
                  </div>
                </div>
              </motion.div>
            )}
          </AnimatePresence>

          {/* Help text */}
          <p className="text-xs text-text-muted">
            Les serveurs MCP permettent d'ajouter des outils externes à THÉRÈSE (filesystem, web, APIs...).{' '}
            <a
              href="https://modelcontextprotocol.io"
              target="_blank"
              rel="noopener noreferrer"
              className="text-accent-cyan-ink hover:underline"
            >
              En savoir plus
            </a>
          </p>

        </div>
      </details>

      {/* P-106 : Annuler reçoit le focus ; Échap et Tab passent par le piège commun. */}
      {presetToConfirm && (
        <div className={`fixed inset-0 ${Z_LAYER.MODAL} flex items-center justify-center p-4`}>
          <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" aria-hidden="true" />
          <div
            ref={questionInstallationRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="mcp-installation-title"
            aria-describedby="mcp-installation-description"
            className="relative bg-surface border border-border rounded-md p-6 max-w-md w-full shadow-2xl"
          >
            <h3 id="mcp-installation-title" className="font-semibold text-text">
              Installer {presetToConfirm.name} ?
            </h3>
            <div id="mcp-installation-description" className="mt-3 space-y-2 text-sm">
              <p className="text-text-muted">{presetToConfirm.description}</p>
              <p className="text-error"><strong>Risque élevé.</strong> {presetToConfirm.risk_warning}</p>
              <p className="text-text-muted">L’installation démarrera ce connecteur et rendra ses outils disponibles dans THÉRÈSE.</p>
            </div>
            <div className="flex items-center justify-end gap-3 mt-6">
              <Button variant="ghost" size="sm" data-dialog-autofocus onClick={() => setPresetToConfirm(null)}>
                Annuler
              </Button>
              <Button variant="primary" size="sm" onClick={() => {
                setPresetToConfirm(null);
                void continueInstallPreset(presetToConfirm);
              }}>
                Installer
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* EnvVar Configuration Modal */}
      <AnimatePresence>
        {presetToConfig && (
          <EnvVarModal
            preset={presetToConfig}
            onSubmit={handleEnvVarSubmit}
            onCancel={() => { setPresetToConfig(null); setServeurACorriger(null); }}
          />
        )}
      </AnimatePresence>

      {/* Delete Confirmation Modal */}
      <AnimatePresence>
        {serverToDelete && (
          <div className={`fixed inset-0 ${Z_LAYER.MODAL} flex items-center justify-center p-4`}>
            {/* Backdrop */}
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="absolute inset-0 bg-black/60 backdrop-blur-sm"
              onClick={annulerSuppression}
            />

            {/* Modal */}
            <motion.div
              ref={questionSuppressionRef}
              role="dialog"
              aria-modal="true"
              aria-label="Confirmer la suppression du connecteur"
              aria-describedby="mcp-suppression-cible"
              initial={{ opacity: 0, scale: 0.95 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.95 }}
              className="relative bg-surface border border-border rounded-md p-6 max-w-md w-full shadow-2xl"
            >
              <div className="flex items-center gap-3 mb-4">
                <div className="w-10 h-10 rounded-md bg-[var(--color-error-tint)] flex items-center justify-center">
                  <AlertCircle className="w-5 h-5 text-error" />
                </div>
                <div id="mcp-suppression-cible">
                  <h3 className="font-semibold text-text">Supprimer {servers.find((server) => server.id === serverToDelete)?.name ?? 'ce connecteur'} ?</h3>
                  <p className="text-sm text-text-muted">Cette action est irréversible.</p>
                </div>
              </div>

              <p role="status" className="text-sm text-text-muted">
                {suppressionEnCours && 'Suppression en cours…'}
              </p>
              <div className="flex items-center justify-end gap-3 mt-6">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={annulerSuppression}
                  aria-disabled={suppressionEnCours}
                  className="aria-disabled:opacity-50 aria-disabled:cursor-wait"
                >
                  Annuler
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  onClick={confirmDelete}
                  aria-disabled={suppressionEnCours}
                  className="bg-error-fill text-error-ink hover:opacity-90 aria-disabled:opacity-50 aria-disabled:cursor-wait"
                >
                  Supprimer
                </Button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </div>
  );
}
