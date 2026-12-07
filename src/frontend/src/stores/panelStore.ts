/**
 * THÉRÈSE v2 - Panel Store (US-016)
 *
 * Store Zustand pour la gestion centralisée des panneaux latéraux et modaux.
 * Remplace les 20+ useState de l'ancienne coque.
 */

import { create } from 'zustand';
import * as api from '../services/api';
import type { SettingsTab } from '../lib/deepLinks';

/** Sections d'une rubrique des Paramètres qu'un lien peut viser. */
export type SettingsSection = 'facturation' | 'agendas' | 'reglagesBot' | 'catalogueOdoo';

// ============================================================
// Types
// ============================================================

export type PanelId =
  | 'board'
  | 'settings'
  | 'atelier'
  | 'contacts'
  | 'projects'
  | 'commandPalette'
  | 'shortcuts'
  | 'conversationSidebar'
  | 'saveCommand';

/** 0.90, lot 4 : ce qu'une nouvelle fiche reprend d'un mail. */
export interface ContactPrerempli {
  first_name?: string;
  last_name?: string;
  email?: string;
}

interface SaveCommandData {
  userPrompt: string;
  assistantContent: string;
}

interface PanelState {
  // Panels ouverts/fermés
  activePanel: PanelId | null;
  showConversationSidebar: boolean;
  showCommandPalette: boolean;
  showShortcuts: boolean;
  showSettings: boolean;
  requestedSettingsTab: SettingsTab | null;
  /** B-1346 : la section de la rubrique à amener sous les yeux (et au focus). */
  requestedSettingsSection: SettingsSection | null;
  showPromptLibrary: boolean;
  showBoardPanel: boolean;
  showContactModal: boolean;
  showProjectModal: boolean;
  showSaveCommand: boolean;

  // Données contextuelles
  editingContact: api.Contact | null;
  /** 0.90, lot 4 : une nouvelle fiche ouverte depuis un mail arrive remplie (nom, adresse). */
  contactPrerempli: ContactPrerempli | null;
  editingProject: api.Project | null;
  saveCommandData: SaveCommandData | null;

  // Actions panneaux
  setActivePanel: (panel: PanelId | null) => void;
  togglePanel: (panel: PanelId) => void;
  closePanel: (panel: PanelId) => void;
  closeAll: () => void;

  // Actions spécifiques (pour éviter les dépendances circulaires)
  openCommandPalette: () => void;
  closeCommandPalette: () => void;
  openShortcuts: () => void;
  closeShortcuts: () => void;
  openSettings: (tab?: SettingsTab, section?: SettingsSection) => void;
  closeSettings: () => void;
  openPromptLibrary: () => void;
  closePromptLibrary: () => void;
  toggleBoardPanel: () => void;
  closeBoardPanel: () => void;
  toggleConversationSidebar: () => void;
  closeConversationSidebar: () => void;

  // Contacts
  openNewContact: () => void;
  openNewContactPrerempli: (prerempli: ContactPrerempli) => void;
  openEditContact: (contact: api.Contact) => void;
  closeContactModal: () => void;

  // Projects
  openNewProject: () => void;
  /** P-148 : jumeau d'openEditContact (la palette ouvre la fenêtre du projet trouvé). */
  openEditProject: (project: api.Project) => void;
  closeProjectModal: () => void;

  // Save Command
  openSaveCommand: (userPrompt: string, assistantContent: string) => void;
  closeSaveCommand: () => void;
}

// ============================================================
// Store
// ============================================================

export const usePanelStore = create<PanelState>((set, get) => ({
  // État initial. Sidebar conversations FERMÉE au lancement : l'utilisateur
  // atterrit sur l'Accueil sans overlay par-dessus (retour Ludo 11/06/2026).
  activePanel: null,
  showConversationSidebar: false,
  showCommandPalette: false,
  showShortcuts: false,
  showSettings: false,
  requestedSettingsTab: null,
  requestedSettingsSection: null,
  showPromptLibrary: false,
  showBoardPanel: false,
  showContactModal: false,
  showProjectModal: false,
  showSaveCommand: false,

  editingContact: null,
  contactPrerempli: null,
  editingProject: null,
  saveCommandData: null,

  // Actions génériques
  setActivePanel: (panel) => set({ activePanel: panel }),

  togglePanel: (panel) => {
    const state = get();
    const mapping: Record<string, keyof PanelState> = {
      board: 'showBoardPanel',
      settings: 'showSettings',
      commandPalette: 'showCommandPalette',
      shortcuts: 'showShortcuts',
      conversationSidebar: 'showConversationSidebar',
    };
    const key = mapping[panel];
    if (key) {
      set({ [key]: !state[key] } as Partial<PanelState>);
    }
  },

  closePanel: (panel) => {
    const mapping: Record<string, keyof PanelState> = {
      board: 'showBoardPanel',
      settings: 'showSettings',
      commandPalette: 'showCommandPalette',
      shortcuts: 'showShortcuts',
      conversationSidebar: 'showConversationSidebar',
      contacts: 'showContactModal',
      projects: 'showProjectModal',
      saveCommand: 'showSaveCommand',
    };
    const key = mapping[panel];
    if (key) {
      set({ [key]: false } as Partial<PanelState>);
    }
  },

  closeAll: () =>
    set({
      showCommandPalette: false,
      showShortcuts: false,
      showSettings: false,
      requestedSettingsTab: null,
      requestedSettingsSection: null,
      showBoardPanel: false,
      showContactModal: false,
      showProjectModal: false,
      showSaveCommand: false,
      editingContact: null,
      editingProject: null,
      saveCommandData: null,
    }),

  // Actions spécifiques
  openCommandPalette: () => set({ showCommandPalette: true }),
  closeCommandPalette: () => set({ showCommandPalette: false }),
  openShortcuts: () => set({ showShortcuts: true }),
  closeShortcuts: () => set({ showShortcuts: false }),
  openSettings: (tab, section) =>
    set({ showSettings: true, requestedSettingsTab: tab ?? null, requestedSettingsSection: section ?? null }),
  closeSettings: () => set({ showSettings: false, requestedSettingsTab: null, requestedSettingsSection: null }),
  openPromptLibrary: () => set({ showPromptLibrary: true }),
  closePromptLibrary: () => set({ showPromptLibrary: false }),
  toggleBoardPanel: () => set((s) => ({ showBoardPanel: !s.showBoardPanel })),
  closeBoardPanel: () => set({ showBoardPanel: false }),
  toggleConversationSidebar: () =>
    set((s) => ({ showConversationSidebar: !s.showConversationSidebar })),
  closeConversationSidebar: () => set({ showConversationSidebar: false }),

  // Contacts
  openNewContact: () => set({ editingContact: null, contactPrerempli: null, showContactModal: true }),
  openNewContactPrerempli: (prerempli) => set({ editingContact: null, contactPrerempli: prerempli, showContactModal: true }),
  openEditContact: (contact) => set({ editingContact: contact, contactPrerempli: null, showContactModal: true }),
  closeContactModal: () => set({ showContactModal: false, editingContact: null, contactPrerempli: null }),

  // Projects
  openNewProject: () => set({ editingProject: null, showProjectModal: true }),
  openEditProject: (project) => set({ editingProject: project, showProjectModal: true }),
  closeProjectModal: () => set({ showProjectModal: false, editingProject: null }),

  // Save Command
  openSaveCommand: (userPrompt, assistantContent) =>
    set({
      showSaveCommand: true,
      saveCommandData: { userPrompt, assistantContent },
    }),
  closeSaveCommand: () =>
    set({
      showSaveCommand: false,
      saveCommandData: null,
    }),
}));
