/**
 * THÉRÈSE v2 - Registre d'actions (L8, revue produit)
 *
 * Source de vérité UNIQUE de « ce que l'app sait faire ». Trois portes d'entrée :
 *  1. ⌘K (la palette de commandes lit ce registre, au lieu de props codées en dur)
 *  2. Test / appel bas niveau : runAction('memory.open') déclenche la fonction + son UI
 *     sans passer par une conversation (suggestion Dr_logic).
 *  3. (futur) Thérèse scripte une séquence d'actions.
 *
 * Le registre est volontairement SANS JSX (pas d'icônes ici) pour rester invocable
 * hors React. La palette mappe id -> icône de son côté.
 */

import { useNavigationStore, type AppView } from '../stores/navigationStore';
import { usePanelStore } from '../stores/panelStore';
import { useChatStore } from '../stores/chatStore';
import { useActionsStore } from '../stores/actionsStore';
import { useDocumentStore } from '../stores/documentStore';
import { sortieRetenueParUneSaisie } from './saisieEnCours';

export type ActionGroup = 'Chat' | 'Mémoire' | 'Contacts' | 'Navigation' | 'Réglages' | 'Actions';

export interface AppAction {
  id: string;
  label: string;
  description?: string;
  group: ActionGroup;
  /** Suffixe de raccourci (le mod ⌘/Ctrl est ajouté par l'UI). */
  shortcut?: string;
  /** Mots-clés supplémentaires pour la recherche dans la palette. */
  keywords?: string[];
  run: () => void;
}

/** Insère un prompt de départ dans le chat (correctif KO Syn 2.1 « Produire un document »). */
function insertChatPrompt(text: string): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('therese:insert-prompt', { detail: text }));
  }
}

const nav = () => useNavigationStore.getState();
const panel = () => usePanelStore.getState();
const chat = () => useChatStore.getState();
const documents = () => useDocumentStore.getState();

export const APP_ACTIONS: AppAction[] = [
  // -- Chat --
  { id: 'chat.new', label: 'Nouvelle conversation', description: 'Démarrer une nouvelle conversation', group: 'Chat', shortcut: 'N', run: () => chat().createConversation() },
  { id: 'chat.clear', label: 'Effacer la conversation', description: 'Supprimer tous les messages', group: 'Chat', keywords: ['vider', 'reset'], run: () => chat().clearCurrentConversation() },
  { id: 'conversations.toggle', label: 'Conversations', description: 'Ouvrir la liste des conversations', group: 'Chat', shortcut: 'B', run: () => panel().toggleConversationSidebar() },
  { id: 'guided.open', label: 'Produire un document', description: 'Générer DOCX, PPTX ou XLSX (Skills Office)', group: 'Chat', keywords: ['docx', 'pptx', 'xlsx', 'office'], run: () => { nav().setView('chat'); insertChatPrompt('Aide-moi à produire un document (DOCX, PPTX ou XLSX) : '); } },
  { id: 'prompt-library.open', label: 'Bibliothèque de prompts', description: 'Modèles de prompts prêts à l\'emploi', group: 'Chat', keywords: ['modèles', 'templates'], run: () => panel().openPromptLibrary() },

  // -- Mémoire --
  { id: 'memory.open', label: 'Ouvrir les Contacts', description: 'Fiches contacts et contexte', group: 'Contacts', shortcut: 'M', keywords: ['contacts'], run: () => nav().setView('memory') },
  { id: 'memory.search', label: 'Rechercher dans les Contacts', description: 'Chercher dans les contacts', group: 'Contacts', shortcut: '⇧F', keywords: ['recherche', 'find'], run: () => { nav().setView('memory'); nav().requestMemorySearchFocus(); } },
  { id: 'contact.new', label: 'Ajouter un contact', description: 'Créer un nouveau contact', group: 'Contacts', keywords: ['nouveau contact'], run: () => panel().openNewContact() },
  { id: 'project.new', label: 'Ajouter un projet', description: 'Créer un nouveau projet', group: 'Contacts', keywords: ['nouveau projet'], run: () => panel().openNewProject() },

  // -- Navigation (vues content-swap) --
  // 28/08 : cette action, son raccourci H et ses mots-clés « accueil » menaient
  // au SECOND écran d'accueil, celui que le plan retire. Le seul chemin nommé
  // vers l'accueil réel conduisait donc au mauvais.
  // #203 (cycle 6) : plus de raccourci annoncé ici, aucune branche ne traite la
  // touche h et Cmd+H est pris par macOS. Un raccourci affiché doit exister.
  { id: 'home.open', label: 'Accueil', description: "Revenir à la page d'accueil", group: 'Navigation', keywords: ['accueil', 'home', 'journée'], run: () => nav().retourAccueil() },
  { id: 'crm.open', label: 'Ouvrir les Clients', description: 'Prospects et opportunités à suivre', group: 'Navigation', shortcut: 'P', keywords: ['pipeline', 'prospects'], run: () => nav().setView('crm') },
  { id: 'email.open', label: 'Ouvrir Mail', description: 'Boîte mail et rédaction', group: 'Navigation', shortcut: 'E', keywords: ['email', 'courriel', 'e-mail'], run: () => nav().setView('email') },
  { id: 'calendar.open', label: 'Ouvrir l\'Agenda', description: 'Agenda et rendez-vous', group: 'Navigation', shortcut: '⇧C', keywords: ['agenda', 'rdv'], run: () => nav().setView('calendar') },
  { id: 'tasks.open', label: 'Ouvrir les Tâches', description: 'Tâches à suivre', group: 'Navigation', shortcut: 'T', keywords: ['todo'], run: () => nav().setView('tasks') },
  { id: 'invoices.open', label: 'Ouvrir les Devis et factures', description: 'Factures et devis', group: 'Navigation', shortcut: 'I', keywords: ['devis'], run: () => nav().setView('invoices') },
  { id: 'projects.open', label: 'Ouvrir les Projets', description: 'Tes projets et leur avancement (kanban par statut)', group: 'Navigation', keywords: ['projets', 'kanban', 'avancement'], run: () => nav().setView('projects') },
  { id: 'files.open', label: 'Ouvrir les Fichiers', description: 'Parcourir et indexer des fichiers locaux', group: 'Navigation', keywords: ['fichiers', 'indexation', 'documents'], run: () => nav().setView('files') },
  { id: 'documents.open', label: 'Ouvrir les Documents', description: 'Rédiger un document : propositions, dossiers, rapports', group: 'Navigation', keywords: ['documents', 'atelier', 'trame', 'sections', 'rédaction'], run: () => nav().setView('documents') },
  { id: 'documents.new', label: 'Nouveau document', description: 'Créer une proposition, un dossier ou un rapport structuré', group: 'Navigation', keywords: ['document', 'rédiger', 'dossier', 'atelier'], run: () => { nav().setView('documents'); documents().requestCreateModal(); } },
  { id: 'board.open', label: 'Décision', description: 'Convoquer le board de conseillers IA', group: 'Navigation', shortcut: 'D', run: () => panel().toggleBoardPanel() },
  { id: 'actions.open', label: 'Actions', description: 'Lancer un agent actionnable (rapport, relance, audit...)', group: 'Actions', run: () => useActionsStore.getState().openPanel() },

  { id: 'agent_memory.open', label: 'Ouvrir la Mémoire', description: 'Relire, corriger et effacer les fiches de Thérèse', group: 'Mémoire', keywords: ['fiches', 'préférences', 'corrections'], run: () => nav().setView('agent_memory') },

  // -- Réglages --
  { id: 'data.export', label: 'Exporter les données', description: 'Sauvegarder ta mémoire (via Réglages)', group: 'Réglages', keywords: ['backup', 'sauvegarde'], run: () => panel().openSettings() },
  { id: 'settings.open', label: 'Paramètres', description: 'Configurer THÉRÈSE', group: 'Réglages', shortcut: ',', run: () => panel().openSettings() },
  // P-143 : « aide » dans ⌘K rendait 0 résultat.
  { id: 'shortcuts.open', label: 'Raccourcis clavier', description: 'Voir tous les raccourcis', group: 'Réglages', shortcut: '/', keywords: ['aide', 'help', 'astuces', 'clavier'], run: () => panel().openShortcuts() },
];

/** Liste des actions disponibles (pour la palette ⌘K). */
export function getActions(): AppAction[] {
  return APP_ACTIONS;
}

/**
 * B-1003 : vue que chaque action de navigation fait quitter pour une autre
 * (`null` = l'accueil). Une saisie modifiée en cours retient ces actions AVANT
 * leur exécution : « Accueil » vidait sinon l'historique et « Nouveau
 * document » laissait une demande de modale en attente.
 */
const VUE_DES_ACTIONS: Record<string, AppView | null> = {
  'home.open': null,
  'memory.open': 'memory',
  'agent_memory.open': 'agent_memory',
  'memory.search': 'memory',
  'crm.open': 'crm',
  'email.open': 'email',
  'calendar.open': 'calendar',
  'tasks.open': 'tasks',
  'invoices.open': 'invoices',
  'projects.open': 'projects',
  'files.open': 'files',
  'documents.open': 'documents',
  'documents.new': 'documents',
};

/** Déclenche une action par son id. Retourne false si l'id est inconnu (sans planter). */
export function runAction(id: string): boolean {
  const action = APP_ACTIONS.find((a) => a.id === id);
  if (!action) return false;
  if (id in VUE_DES_ACTIONS && VUE_DES_ACTIONS[id] !== nav().activeView && sortieRetenueParUneSaisie()) {
    // La saisie pose elle-même sa question ; rien ne bouge.
    return true;
  }
  action.run();
  return true;
}
