import { titreDuFil } from '../lib/titreDuFil';
import { create } from 'zustand';
import type { ContexteTransmis } from '../lib/contexteTransmis';
import { texteDuContenu } from '../lib/texteDuContenu';
import { createJSONStorage, persist } from 'zustand/middleware';
import { generateId } from '../lib/utils';
import { aUnBrouillonLocal, appliquerLectureChat, createChatStorage } from '../lib/chatPersistence';
import { useNavigationStore } from './navigationStore';

import type { DetectedEntities } from '../services/api';

const TITRE_NOUVELLE_CONVERSATION = 'Nouvelle conversation';

export interface MessageUsage {
  input_tokens: number;
  output_tokens: number;
  cost_eur?: number;
  model: string;
  provider?: string; // P0-IA-3 : badge local/cloud par message
}

export interface MessageUncertainty {
  is_uncertain: boolean;
  confidence_level: 'high' | 'medium' | 'low';
  confidence_score: number;
  uncertainty_phrases: string[];
}

// BUG-131 : fichier généré par un skill (ex. « Produire un document »),
// attaché au message pour un vrai bouton de téléchargement (le lien markdown
// relatif `/api/skills/download/...` était mort dans l'app desktop Tauri).
export interface MessageSkillFile {
  skill_id: string;
  file_id: string;
  file_name: string;
  file_size: number;
  format: string;
  gabarit_standard?: boolean;
  /** 0.93 : le gabarit a tout rendu ; l'écran n'annonce plus d'options manquantes. */
  rien_ne_manque?: boolean;
  /** 0.92 : ce que le contrôle du fichier a constaté (graphiques absents, formules sur du vide). */
  avertissement?: string | null;
  /** Dossier local des sorties (~/.therese/outputs) - permet « Afficher dans
   * le dossier » côté desktop. Absent en contexte purement web. */
  local_dir?: string;
}

export interface MemoryReceipt { id: string; version: number; operation: string }

/** 0.93 : ce qui se règle sous une réponse du poste (point, rappel, suivi d'une réponse). */
export interface CarteLocale {
  type: 'point' | 'rappel' | 'suivi';
  message_id?: string;
  point_id?: string;
  suivi_id?: string;
  heure?: string | null;
  jours?: string | null;
  le?: string | null;
  texte?: string | null;
  destinataire?: string | null;
  echeance?: string | null;
}

export interface Message {
  carteLocale?: CarteLocale;
  dossierCree?: string;
  /** Lot odoo4 : message d'origine d'un échec de connecteur, texte inerte, écran seulement. */
  detailTechnique?: string;
  gesteLocal?: boolean;
  memoryReceipts?: MemoryReceipt[];
  memoryUsed?: string[];
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  timestamp: Date;
  isStreaming?: boolean;
  detectedEntities?: DetectedEntities;
  usage?: MessageUsage;
  uncertainty?: MessageUncertainty;
  /** P-159 : messages passés relus, et ceux gardés après la coupe du modèle. */
  contexte?: ContexteTransmis;
  imageId?: string;
  skillFile?: MessageSkillFile;
  // Revue Soso : ce message portait-il des pièces jointes ? Le backend les
  // rejoue aux tours suivants, donc le consentement cloud doit en tenir compte
  // même quand le composeur est vide.
  hasAttachments?: boolean;
  // BUG-136 : plusieurs fichiers peuvent naître dans un même tour (outil
  // generate_document appelé N fois) - skillFile reste le premier (compat).
  skillFiles?: MessageSkillFile[];
  provider?: string; // P0-IA-3 : provider LLM (messages d'historique)
  referencesDossier?: string[];
  /** Sources d'une recherche approfondie, persistées dans extra_data. */
  webSources?: Array<{ title: string; url: string; snippet: string }>;
  /** Tour 11 : avis système du tour, affichés à part, jamais dans `content`. */
  avis?: string[];
  /** Avis du flux en cours, distinct des avis conservés dans le fil. */
  avisAttente?: string;
  /** 0.92 : étapes (appels d'outils) exécutées pendant la réponse en cours. */
  compteEtapes?: CompteEtapes;
}

/** 0.92 : jumeau de `CompteDesOutils.pour_l_ecran` (services/accord_de_tache.py). */
export interface CompteEtapes {
  faits: number;
  maximum: number;
}

export function libelleDuCompte({ faits, maximum }: CompteEtapes): string {
  return `${faits} ${faits === 1 ? 'étape faite' : 'étapes faites'} sur ${maximum} au plus`;
}

export interface Conversation {
  id: string;
  title: string;
  messages: Message[];
  createdAt: Date;
  updatedAt: Date;
  messageCount?: number;
  /** `null` lorsque la fenêtre est centrée sur un message source et le total antérieur est inconnu. */
  anciensNonCharges?: number | null;
  messagesAjoutesAuDebut?: number;
  synced?: boolean;
  /** Projet de rattachement (0.43). Commande le cloisonnement du contexte
   *  documentaire : `null`/absent = toute la mémoire est consultable. */
  projectId?: string | null;
  /** Politique documentaire : `global` | `project` | `all`. */
  memoryScope?: string;
  /** 0.90 : date d'épinglage (ISO), `null` ou absente si le fil n'est pas épinglé. */
  pinnedAt?: string | null;
  ephemeral?: boolean; // Conversations éphémères ne sont pas persistées
}

interface ChatStore {
  // State
  conversations: Conversation[];
  currentConversationId: string | null;
  isStreaming: boolean;
  /** P-094 : fournisseur courant du chat (posé par ChatInput), pour prévenir qu'un modèle local est lent. */
  fournisseurCourant: string | null;
  queuedPrompt: string | null;
  /** Lot F : le listing a été coupé au plafond. */
  conversationsTruncated: boolean;

  // Computed
  currentConversation: () => Conversation | null;
  isCurrentConversationEmpty: () => boolean;

  // Actions
  /** `options.naviguer` : faux pour une conversation créée par un événement de fond (B-409). */
  createConversation: (ephemeral?: boolean, options?: { naviguer?: boolean }) => string;
  loadConversation: (id: string) => void;
  deleteConversation: (id: string) => void;
  addMessage: (message: Omit<Message, 'id' | 'timestamp'> & { id?: string }, conversationId?: string) => string;
  removeMessage: (id: string) => void;
  updateMessage: (id: string, content: string, meta?: Partial<Message>) => void;
  setMessageEntities: (id: string, entities: DetectedEntities) => void;
  clearMessageEntities: (id: string) => void;
  setMessageMetadata: (
    id: string,
    usage?: MessageUsage,
    uncertainty?: MessageUncertainty,
    contexte?: ContexteTransmis,
  ) => void;
  setMessageSkillFile: (id: string, skillFile: MessageSkillFile) => void;
  setStreaming: (isStreaming: boolean) => void;
  setFournisseurCourant: (fournisseur: string | null) => void;
  setQueuedPrompt: (prompt: string | null) => void;
  clearCurrentConversation: () => void;
  /** 0.91 : retire une conversation restée sans message ; ouverte, l'écran revient à l'accueil. */
  retirerConversationVide: (id: string) => void;

  // Rename
  renameConversation: (id: string, title: string) => void;
  /** 0.90 : épingle (date ISO) ou désépingle (`null`) un fil, sans toucher à sa date. */
  epinglerConversation: (id: string, pinnedAt: string | null) => void;
  setConversationProjectId: (id: string, projectId: string | null, memoryScope?: string) => void;

  // Sync actions
  setConversations: (conversations: Conversation[]) => void;
  setConversationsTruncated: (truncated: boolean) => void;
  setConversationMessages: (conversationId: string, messages: Message[], anciensNonCharges?: number | null) => void;
  ajouterHistorique: (conversationId: string, ancre: string, messages: Message[], pageComplete: boolean) => void;
  updateConversationId: (oldId: string, newId: string) => void;
}

export const useChatStore = create<ChatStore>()(
  persist(
    (set, get) => ({
      conversations: [],
      currentConversationId: null,
      isStreaming: false,
      fournisseurCourant: null,
      queuedPrompt: null,
      conversationsTruncated: false,

      currentConversation: () => {
        const { conversations, currentConversationId } = get();
        return conversations.find((c) => c.id === currentConversationId) || null;
      },

      isCurrentConversationEmpty: () => {
        const { conversations, currentConversationId } = get();
        if (!currentConversationId) return true;
        const current = conversations.find((c) => c.id === currentConversationId);
        return !current || current.messages.length === 0;
      },

      createConversation: (ephemeral = false, options = {}) => {
        const id = generateId();
        const newConversation: Conversation = {
          id,
          title: ephemeral ? 'Conversation éphémère' : TITRE_NOUVELLE_CONVERSATION,
          messages: [],
          createdAt: new Date(),
          updatedAt: new Date(),
          synced: false, // Not yet synced to backend
          ephemeral,
        };
        set((state) => ({
          conversations: [newConversation, ...state.conversations],
          currentConversationId: id,
        }));
        // BUG-107 : activer une conversation doit toujours afficher le chat.
        // Avant la vue Accueil (0.21), l'app était toujours sur 'chat' et ce
        // couplage était implicite ; depuis, créer une conversation depuis
        // l'Accueil laissait la zone centrale sur l'Accueil (Cmd+N « invisible »).
        // B-409 : sauf quand la conversation naît d'un événement de fond
        // (résultat d'action) : l'utilisateur n'est alors pas déplacé.
        if (options.naviguer !== false) useNavigationStore.getState().setView('chat');
        return id;
      },

      loadConversation: (id) => {
        set({ currentConversationId: id });
        // BUG-107 : sélectionner une conversation (sidebar, Accueil) doit ramener
        // la zone centrale sur le chat, sinon « rien ne s'ouvre » depuis l'Accueil.
        useNavigationStore.getState().setView('chat');
      },

      deleteConversation: (id) => {
        set((state) => {
          const filtered = state.conversations.filter((c) => c.id !== id);
          const newCurrentId =
            state.currentConversationId === id
              ? filtered[0]?.id || null
              : state.currentConversationId;
          return {
            conversations: filtered,
            currentConversationId: newCurrentId,
          };
        });
      },

      addMessage: (message, conversationId) => {
        const messageId = message.id || generateId();
        const newMessage: Message = {
          ...message,
          // B-1468 : un contenu non textuel (résultat brut d'un connecteur)
          // faisait planter la bulle puis, persisté, le tiroir.
          content: texteDuContenu(message.content),
          id: messageId,
          timestamp: new Date(),
        };

        set((state) => {
          const { conversations } = state;
          const cible = conversationId ?? state.currentConversationId;

          // Create conversation if none exists
          if (!cible) {
            const id = generateId();
            const title =
              message.role === 'user'
                ? titreDuFil(message.content)
                : TITRE_NOUVELLE_CONVERSATION;
            return {
              conversations: [
                {
                  id,
                  title,
                  messages: [newMessage],
                  createdAt: new Date(),
                  updatedAt: new Date(),
                  synced: false, // B-571 : même statut qu'une création explicite
                },
                ...conversations,
              ],
              currentConversationId: id,
            };
          }

          // Add to existing conversation
          return {
            conversations: conversations.map((c) =>
              c.id === cible
                ? {
                    ...c,
                    messages: [...c.messages, newMessage],
                    messageCount: c.messageCount === undefined
                      ? undefined
                      : Math.max(c.messageCount, c.messages.length) + 1,
                    updatedAt: new Date(),
                    // Update title from first user message
                    title:
                      c.messages.length === 0 && message.role === 'user'
                        ? titreDuFil(message.content)
                        : c.title,
                  }
                : c
            ),
          };
        });

        return messageId;
      },

      removeMessage: (id) => set((state) => ({
        conversations: state.conversations.map((c) => {
          const messages = c.messages.filter((m) => m.id !== id);
          if (messages.length === c.messages.length) return c;
          return {
            ...c,
            messages,
            messageCount: c.messageCount === undefined
              ? undefined : Math.max(messages.length, c.messageCount - 1),
          };
        }),
      })),

      updateMessage: (id, content, meta) => {
        // Revue adversariale US-010 : chercher le message par id dans TOUTES
        // les conversations, pas seulement la courante. Si l'utilisateur
        // change de conversation pendant le streaming, la finalisation
        // (isStreaming:false) doit atteindre le message, sinon curseur
        // fantôme éternel + markdown jamais rendu.
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.messages.some((m) => m.id === id)
              ? {
                  ...c,
                  messages: c.messages.map((m) =>
                    m.id === id ? { ...m, content, isStreaming: false, ...meta } : m
                  ),
                  updatedAt: new Date(),
                }
              : c
          ),
        }));
      },

      setMessageEntities: (id, entities) => {
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.messages.some((m) => m.id === id)
              ? {
                  ...c,
                  messages: c.messages.map((m) =>
                    m.id === id ? { ...m, detectedEntities: entities } : m
                  ),
                }
              : c
          ),
        }));
      },

      clearMessageEntities: (id) => {
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.id === state.currentConversationId
              ? {
                  ...c,
                  messages: c.messages.map((m) =>
                    m.id === id ? { ...m, detectedEntities: undefined } : m
                  ),
                }
              : c
          ),
        }));
      },

      setMessageMetadata: (id, usage, uncertainty, contexte) => {
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.messages.some((m) => m.id === id)
              ? {
                  ...c,
                  messages: c.messages.map((m) =>
                    m.id === id
                      ? {
                          ...m,
                          ...(usage && { usage }),
                          ...(uncertainty && { uncertainty }),
                          ...(contexte && { contexte }),
                        }
                      : m
                  ),
                }
              : c
          ),
        }));
      },

      setMessageSkillFile: (id, skillFile) => {
        // BUG-136 : APPEND (dédupliqué par file_id) - un événement skill_file
        // par fichier du tour, skillFile garde le premier pour compat.
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.messages.some((m) => m.id === id)
              ? {
                  ...c,
                  messages: c.messages.map((m) => {
                    if (m.id !== id) return m;
                    const existing = m.skillFiles ?? (m.skillFile ? [m.skillFile] : []);
                    const skillFiles = existing.some(
                      (f) => f.file_id === skillFile.file_id
                    )
                      ? existing
                      : [...existing, skillFile];
                    return { ...m, skillFile: m.skillFile ?? skillFile, skillFiles };
                  }),
                }
              : c
          ),
        }));
      },

      setStreaming: (isStreaming) => set({ isStreaming }),
      setFournisseurCourant: (fournisseur) => set({ fournisseurCourant: fournisseur }),

      setQueuedPrompt: (prompt) => set({ queuedPrompt: prompt }),

      clearCurrentConversation: () => {
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.id === state.currentConversationId
              ? {
                  ...c,
                  messages: [],
                  messageCount: 0,
                  anciensNonCharges: 0,
                  messagesAjoutesAuDebut: undefined,
                  updatedAt: new Date(),
                }
              : c
          ),
        }));
      },

      retirerConversationVide: (id) => {
        set((state) => {
          const cible = state.conversations.find((c) => c.id === id);
          if (!cible || cible.messages.length > 0) return state;
          return {
            conversations: state.conversations.filter((c) => c.id !== id),
            currentConversationId: state.currentConversationId === id ? null : state.currentConversationId,
          };
        });
      },

      // Renommer une conversation (local uniquement, pas d'API backend)
      renameConversation: (id, title) => {
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.id === id ? { ...c, title, updatedAt: new Date() } : c
          ),
        }));
      },

      epinglerConversation: (id, pinnedAt) => {
        set((state) => ({
          conversations: state.conversations.map((c) => (c.id === id ? { ...c, pinnedAt } : c)),
        }));
      },

      // 0.43 : le rattachement à un projet commande le cloisonnement du
      // contexte documentaire. Le store le porte pour que l'en-tête l'affiche
      // sans recharger la conversation.
      setConversationProjectId: (id, projectId, memoryScope) => {
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.id === id
              ? { ...c, projectId, memoryScope: memoryScope ?? c.memoryScope }
              : c
          ),
        }));
      },

      // Sync actions
      setConversations: (conversations) => {
        // Tri par updatedAt desc (plus récentes en haut)
        const sorted = [...conversations].sort(
          (a, b) => new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime()
        );
        appliquerLectureChat(() => set({ conversations: sorted }));
      },

      setConversationsTruncated: (truncated) => set({ conversationsTruncated: truncated }),

      setConversationMessages: (conversationId, messages, anciensNonCharges) => {
        appliquerLectureChat(() => set((state) => {
          const existingConv = state.conversations.find((c) => c.id === conversationId);

          if (existingConv) {
            // BUG-107 (Capov 12/06/2026) : ne pas écraser une conversation locale
            // NON synchronisée (ex: résultat d'un agent de préparation de RDV) avec
            // une liste vide. Le backend renvoie [] (HTTP 200) pour un ID local
            // qu'il ne connaît pas ; écraser ici effacerait le message ET marquerait
            // synced:true → la conversation disparaîtrait de l'historique.
            if (messages.length === 0 && !existingConv.synced) {
              return state;
            }
            // Update existing conversation
            return {
              conversations: state.conversations.map((c) =>
                c.id === conversationId
                  ? {
                      ...c,
                      messages,
                      anciensNonCharges,
                      messagesAjoutesAuDebut: undefined,
                      // Lot F : le GET /messages est plafonné (100). Le listing
                      // connaît le vrai total. L'écraser faisait taire le plafond.
                      messageCount: Math.max(c.messageCount ?? 0, messages.length),
                      synced: true,
                    }
                  : c
              ),
            };
          } else {
            // Create conversation if it doesn't exist (loaded from backend)
            const firstUserMessage = messages.find((m) => m.role === 'user');
            const title = firstUserMessage
              ? titreDuFil(firstUserMessage.content)
              : 'Conversation';

            const newConversation: Conversation = {
              id: conversationId,
              title,
              messages,
              createdAt: messages[0]?.timestamp || new Date(),
              updatedAt: messages[messages.length - 1]?.timestamp || new Date(),
              messageCount: messages.length,
              anciensNonCharges,
              synced: true,
            };

            return {
              conversations: [newConversation, ...state.conversations],
            };
          }
        }));
      },

      ajouterHistorique: (conversationId, ancre, messages, pageComplete) => {
        appliquerLectureChat(() => set((state) => {
          const conversation = state.conversations.find((c) => c.id === conversationId);
          if (state.currentConversationId !== conversationId || conversation?.messages[0]?.id !== ancre) return state;

          const ids = new Set(conversation.messages.map((message) => message.id));
          const anciens = messages.filter((message) => !ids.has(message.id));
          const chargés = [...anciens, ...conversation.messages];
          return {
            conversations: state.conversations.map((c) => c.id === conversationId ? {
              ...c,
              messages: chargés,
              messagesAjoutesAuDebut: (c.messagesAjoutesAuDebut ?? 0) + anciens.length,
              anciensNonCharges: !pageComplete ? 0 : c.anciensNonCharges,
            } : c),
          };
        }));
      },

      updateConversationId: (oldId, newId) => {
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.id === oldId ? { ...c, id: newId, synced: true } : c
          ),
          currentConversationId:
            state.currentConversationId === oldId ? newId : state.currentConversationId,
        }));
      },
    }),
    {
      name: 'therese-chat',
      // US-010 : écritures localStorage coalescées (au plus 1 par 400ms).
      // Sans ça, chaque flush de phrase pendant le streaming sérialisait
      // toutes les conversations vers localStorage.
      storage: createJSONStorage(() => createChatStorage()),
      partialize: (state) => ({
        isStreaming: state.isStreaming,
        // Exclure les conversations éphémères de la persistance, et assainir
        // isStreaming (revue adversariale US-010 : un crash/fermeture pendant
        // le streaming persistait un curseur fantôme éternel)
        conversations: state.conversations
          // Un fil vierge devient durable au premier brouillon ou au premier envoi.
          .filter((c) => !c.ephemeral && (
            c.synced || c.messages.length > 0 || c.projectId || c.title !== TITRE_NOUVELLE_CONVERSATION
            || aUnBrouillonLocal(c.id)
          ))
          .map(({ messagesAjoutesAuDebut, ...conversation }) => {
            // Ces pages sont déjà en base. Les renvoyer grossirait chaque sauvegarde suivante.
            const messages = messagesAjoutesAuDebut
              ? conversation.messages.slice(messagesAjoutesAuDebut)
              : conversation.messages;
            return {
              ...conversation,
              messages: messages.some((m) => m.isStreaming)
                ? messages.map((m) => m.isStreaming ? { ...m, isStreaming: false } : m)
                : messages,
            };
          }),
        // BUG-076 : ne pas restaurer la dernière conversation au lancement
        // L'app démarre toujours sur l'écran d'accueil
      }),
      // B-1468 : un cache déjà empoisonné (contenu non textuel) faisait
      // planter le tiroir à chaque ouverture ; il est assaini à la lecture.
      merge: (persiste, courant) => {
        const lu = (persiste ?? {}) as Partial<ChatStore>;
        const conversations = (lu.conversations ?? courant.conversations).map((conversation: Conversation) => ({
          ...conversation,
          messages: (conversation.messages ?? []).map((m: Message) =>
            typeof m.content === 'string' ? m : { ...m, content: texteDuContenu(m.content) },
          ),
        }));
        return { ...courant, ...lu, conversations };
      },
    }
  )
);
