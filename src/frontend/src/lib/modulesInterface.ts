import type { IdEtabli } from './etabli';

/** Identifiants des capacités dont l’affichage peut être personnalisé. */
export const MODULES_INTERFACE = [
  { id: 'email', label: 'Messagerie' },
  { id: 'calendar', label: 'Agenda' },
  { id: 'contacts-memory', label: 'Contacts' },
  { id: 'crm', label: 'Pipeline commercial' },
  { id: 'tasks', label: 'Tâches' },
  { id: 'attention', label: 'Relances et alertes' },
  { id: 'projects', label: 'Projets' },
  { id: 'billing', label: 'Devis et factures' },
  { id: 'deliverables', label: 'Livrables et suivi client' },
  { id: 'document-workshop', label: 'Documents' },
  { id: 'office', label: 'Word, PowerPoint et Excel' },
  { id: 'files-rag', label: 'Fichiers' },
  { id: 'voice', label: 'Atelier voix et transcription' },
  { id: 'agent-memory', label: 'Mémoire de Thérèse' },
  { id: 'decision-board', label: 'Décision' },
  { id: 'images', label: 'Images' },
  { id: 'calculators', label: 'Calculateurs' },
  { id: 'web-research', label: 'Recherche web' },
  { id: 'legal', label: 'Références juridiques' },
  { id: 'actions', label: 'Actions automatisées' },
  { id: 'agents', label: 'Améliorer THÉRÈSE' },
  { id: 'mcp', label: 'Connecteurs' },
  { id: 'prompts-variables', label: 'Modèles et variables' },
  { id: 'skills-commands', label: 'Skills et commandes' },
] as const;

export type ModuleInterface = (typeof MODULES_INTERFACE)[number]['id'];

const MODULES_TERRAIN = new Set<ModuleInterface>([
  'email', 'calendar', 'contacts-memory', 'crm', 'tasks', 'attention', 'projects',
  'deliverables', 'document-workshop', 'office', 'files-rag', 'voice', 'agent-memory',
]);

export const MODULES_MASQUES_TERRAIN = MODULES_INTERFACE
  .map(({ id }) => id)
  .filter((id) => !MODULES_TERRAIN.has(id));

export const MODULE_PAR_PARCOURS: Record<IdEtabli, ModuleInterface> = {
  email: 'email',
  memory: 'contacts-memory',
  meeting: 'calendar',
  invoice: 'billing',
  board: 'decision-board',
};

const MODULE_PAR_DOMAINE_DE_COMMANDE: Partial<Record<string, ModuleInterface>> = {
  guided: 'office',
  'prompt-library': 'prompts-variables',
  memory: 'contacts-memory',
  contact: 'contacts-memory',
  project: 'projects',
  crm: 'crm',
  email: 'email',
  calendar: 'calendar',
  tasks: 'tasks',
  invoices: 'billing',
  projects: 'projects',
  files: 'files-rag',
  documents: 'document-workshop',
  board: 'decision-board',
  actions: 'actions',
  agent_memory: 'agent-memory',
};

export function commandeVisible(id: string, modulesMasques: readonly ModuleInterface[]): boolean {
  const module = MODULE_PAR_DOMAINE_DE_COMMANDE[id.split('.')[0]];
  return module === undefined || !modulesMasques.includes(module);
}

const MODULE_PAR_CONNEXION: Partial<Record<string, ModuleInterface>> = {
  'connecter-outlook': 'email',
  'connecter-gmail': 'email',
  'connecter-agenda': 'calendar',
  'connecter-odoo': 'crm',
};

export function capaciteVisible(id: string, modulesMasques: readonly ModuleInterface[]): boolean {
  return !modulesMasques.some((module) => module === (MODULE_PAR_CONNEXION[id] ?? id));
}
