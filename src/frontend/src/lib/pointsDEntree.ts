/**
 * THÉRÈSE 0.90 : « ne rien perdre » (Ludo, 05/12/2026 à 14h11 : « Ya un vrai
 * enjeu a ne pas perdre de fonctionnalités dans l'histoire »).
 *
 * La 0.90 retire « Plus d'outils » (choix q4) et déplace les vues dans le
 * volet de droite. Ce module dit, pour CHAQUE capacité et CHAQUE action de la
 * palette telles qu'elles existaient dans la 0.89, où l'utilisateur les
 * retrouve. La garde `pointsDEntree.test.tsx` vérifie la liste contre les
 * registres et contre l'écran : une capacité ou une action sans point
 * d'entrée fait échouer la suite.
 *
 * Les deux listes de la 0.89 sont FIGÉES ici, recopiées du tag `v0.89.0-beta`
 * (`CapabilityCenter.tsx:127-347`, `actionRegistry.ts:49-86`) : les retirer
 * d'un registre ne les retire pas de la garde.
 */

/** Où l'on retrouve une entrée dans la 0.90. */
export type LieuDEntree =
  /** une entrée de la barre de gauche (`data-entree`) */
  | 'barre'
  /** la rubrique Outils de la barre (`data-entree`) */
  | 'outils'
  /** le groupe Connecteurs, dans les rubriques de la barre (Q2 du 05/12) */
  | 'connecteurs'
  /** un des cinq boutons du volet (`data-entree="volet:<vue>"`) */
  | 'volet'
  /** un verbe de l'établi, au bord du composeur (`data-entree="etabli:<id>"`) */
  | 'etabli'
  /** la palette Rechercher (`Ctrl+K`), qui indexe toujours tout */
  | 'palette'
  /** un raccourci clavier */
  | 'raccourci';

export interface PointDEntree {
  lieu: LieuDEntree;
  /** La valeur de `data-entree` à trouver à l'écran (lieux barre, outils, volet, établi). */
  entree?: string;
  /** Pour un raccourci : la combinaison. */
  touches?: string;
}

/** Les 35 capacités de « Plus d'outils » dans la 0.89. */
export const CAPACITES_089 = [
  'agent-memory', 'daily-brief', 'email', 'calendar', 'connecter-agenda', 'connecter-outlook', 'connecter-gmail',
  'tasks', 'attention', 'contacts-memory', 'crm', 'connecter-odoo', 'projects', 'billing', 'deliverables',
  'document-workshop', 'office', 'images', 'voice', 'prompts-variables', 'web-research', 'files-rag',
  'decision-board', 'calculators', 'legal', 'actions', 'agents', 'mcp', 'skills-commands', 'providers',
  'privacy', 'security', 'usage', 'profile', 'personalization',
] as const;

/** Les 25 actions de la palette dans la 0.89. */
export const ACTIONS_089 = [
  'chat.new', 'chat.clear', 'conversations.toggle', 'guided.open', 'prompt-library.open', 'memory.open',
  'memory.search', 'contact.new', 'project.new', 'home.open', 'crm.open', 'email.open', 'calendar.open',
  'tasks.open', 'invoices.open', 'projects.open', 'files.open', 'documents.open', 'documents.new', 'board.open',
  'actions.open', 'agent_memory.open', 'data.export', 'settings.open', 'shortcuts.open',
] as const;

/**
 * Les cartes de « Plus d'outils » qui n'ont pas d'autre place visible dans la
 * 0.90 : elles vivent dans la rubrique Outils de la barre, repliée par défaut
 * (choix q1 de la carte 05). Elles y font exactement ce que faisait leur
 * carte (même fonction, `chooseCapability`).
 */
export const CAPACITES_DES_OUTILS = [
  'attention', 'deliverables', 'calculators', 'images', 'voice', 'prompts-variables', 'actions', 'agents',
  'office', 'web-research', 'legal',
] as const;

/**
 * Q2 de Ludo (05/12) : les quatre connexions vivent sous Connecteurs, dans
 * les rubriques de la barre (groupe replié), et plus dans les Outils.
 */
export const CAPACITES_DES_CONNECTEURS = [
  'connecter-agenda', 'connecter-outlook', 'connecter-gmail', 'connecter-odoo',
] as const;

const palette: PointDEntree = { lieu: 'palette' };
const barre = (entree: string): PointDEntree => ({ lieu: 'barre', entree });
const outils = (entree: string): PointDEntree => ({ lieu: 'outils', entree });
const connecteurs = (entree: string): PointDEntree => ({ lieu: 'connecteurs', entree });
const volet = (vue: string): PointDEntree => ({ lieu: 'volet', entree: `volet:${vue}` });
const etabli = (id: string): PointDEntree => ({ lieu: 'etabli', entree: `etabli:${id}` });
const raccourci = (touches: string): PointDEntree => ({ lieu: 'raccourci', touches });

/** Où vit chaque capacité de la 0.89 dans la 0.90. La palette les indexe toutes. */
/**
 * 0.91 (Ludo, carte val-2026-12-07-14, q2) : « Odoo, connecteur complet »
 * vit dans Rechercher ; la fiche du Pont Odoo y renvoie par une phrase.
 * 0.93 : dans la barre, « Connecter Odoo » y mène aussi.
 */
export const CAPACITES_091 = ['connecter-odoo-complet'] as const;

export const ENTREES_DES_CAPACITES: Record<(typeof CAPACITES_089)[number] | (typeof CAPACITES_091)[number], PointDEntree[]> = {
  'agent-memory': [barre('agent-memory'), palette],
  'daily-brief': [barre('home.open'), palette],
  email: [etabli('email'), volet('email'), palette],
  calendar: [etabli('meeting'), volet('calendar'), palette],
  'connecter-agenda': [connecteurs('connecter-agenda'), palette],
  'connecter-outlook': [connecteurs('connecter-outlook'), palette],
  'connecter-gmail': [connecteurs('connecter-gmail'), palette],
  tasks: [barre('tasks'), raccourci('Ctrl+T'), palette],
  attention: [outils('attention'), palette],
  'contacts-memory': [etabli('memory'), volet('crm'), palette],
  crm: [volet('crm'), raccourci('Ctrl+P'), palette],
  'connecter-odoo': [connecteurs('connecter-odoo'), palette],
  'connecter-odoo-complet': [connecteurs('connecter-odoo'), palette],
  projects: [barre('projects'), palette],
  billing: [etabli('invoice'), barre('invoices.open'), raccourci('Ctrl+I'), palette],
  deliverables: [outils('deliverables'), palette],
  'document-workshop': [barre('document-workshop'), palette],
  office: [outils('office'), palette],
  images: [outils('images'), palette],
  voice: [outils('voice'), palette],
  'prompts-variables': [outils('prompts-variables'), palette],
  'web-research': [outils('web-research'), palette],
  'files-rag': [volet('files'), raccourci('Ctrl+O'), palette],
  'decision-board': [etabli('board'), volet('board'), raccourci('Ctrl+D'), palette],
  calculators: [outils('calculators'), palette],
  legal: [outils('legal'), palette],
  actions: [outils('actions'), palette],
  agents: [outils('agents'), palette],
  mcp: [barre('mcp'), palette],
  'skills-commands': [barre('skills-commands'), palette],
  providers: [barre('settings.open'), barre('controle-des-donnees'), palette],
  privacy: [barre('settings.open'), barre('controle-des-donnees'), palette],
  security: [barre('settings.open'), palette],
  usage: [barre('settings.open'), palette],
  profile: [barre('profile'), palette],
  personalization: [barre('settings.open'), palette],
};

/** Où vit chaque action de la palette de la 0.89 dans la 0.90. */
export const ENTREES_DES_ACTIONS: Record<(typeof ACTIONS_089)[number], PointDEntree[]> = {
  'chat.new': [barre('chat.new'), raccourci('Ctrl+N'), palette],
  'chat.clear': [palette],
  'conversations.toggle': [barre('conversations.toggle'), raccourci('Ctrl+B'), palette],
  'guided.open': [outils('office'), palette],
  'prompt-library.open': [outils('prompts-variables'), palette],
  'memory.open': [volet('crm'), raccourci('Ctrl+M'), palette],
  'memory.search': [raccourci('Ctrl+Maj+F'), palette],
  'contact.new': [palette],
  'project.new': [palette],
  'home.open': [barre('home.open'), palette],
  'crm.open': [volet('crm'), raccourci('Ctrl+P'), palette],
  'email.open': [volet('email'), raccourci('Ctrl+E'), palette],
  'calendar.open': [volet('calendar'), raccourci('Ctrl+Maj+C'), palette],
  'tasks.open': [barre('tasks'), raccourci('Ctrl+T'), palette],
  'invoices.open': [barre('invoices.open'), raccourci('Ctrl+I'), palette],
  'projects.open': [barre('projects'), palette],
  'files.open': [volet('files'), raccourci('Ctrl+O'), palette],
  'documents.open': [barre('document-workshop'), palette],
  'documents.new': [palette],
  'board.open': [volet('board'), raccourci('Ctrl+D'), palette],
  'actions.open': [outils('actions'), palette],
  'agent_memory.open': [barre('agent-memory'), palette],
  'data.export': [barre('controle-des-donnees'), palette],
  'settings.open': [barre('settings.open'), raccourci('Ctrl+,'), palette],
  'shortcuts.open': [raccourci('Ctrl+/'), palette],
};
