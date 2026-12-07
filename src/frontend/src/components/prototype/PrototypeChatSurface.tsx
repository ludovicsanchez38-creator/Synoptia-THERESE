import { useState } from 'react';
import { MessageSquare, PanelRightClose } from '../../lib/icones';
import { MessageList } from '../chat/MessageList';
import { LectureDesReponses } from '../chat/LectureDesReponses';
import { ConversationProjectPicker } from '../chat/ConversationProjectPicker';
import { ChatInput } from '../chat/ChatInput';
import { ConversationMemoryChip } from '../chat/ConversationMemoryChip';
import { useChatStore } from '../../stores/chatStore';
import { usePanelStore } from '../../stores/panelStore';
import type { SlashCommand } from '../chat/SlashCommandsMenu';

interface PrototypeChatSurfaceProps {
  initialPrompt: string | null;
  userCommands: SlashCommand[];
  onInitialPromptConsumed: () => void;
  onOpenCommandPalette: () => void;
  onClose: () => void;
  /** B-1370 : transmis au composeur (focus après le choix d'une conversation). */
  demandeDeFocus?: number;
}

export function PrototypeChatSurface({
  initialPrompt,
  userCommands,
  onInitialPromptConsumed,
  onOpenCommandPalette,
  onClose,
  demandeDeFocus,
}: PrototypeChatSurfaceProps) {
  const [guidedPrompt, setGuidedPrompt] = useState<string | undefined>();
  const [guidedSkillId, setGuidedSkillId] = useState<string | undefined>();
  const [guidedPanelActive, setGuidedPanelActive] = useState(false);
  const conversations = useChatStore((state) => state.conversations);
  const currentConversationId = useChatStore((state) => state.currentConversationId);
  const conversation = conversations.find((item) => item.id === currentConversationId) ?? null;
  const openSaveCommand = usePanelStore((state) => state.openSaveCommand);
  const setConversationProjectId = useChatStore((state) => state.setConversationProjectId);

  const consumed = () => {
    setGuidedPrompt(undefined);
    setGuidedSkillId(undefined);
    onInitialPromptConsumed();
  };

  return (
    <section className="relative flex min-w-0 flex-1 flex-col overflow-hidden bg-bg" data-testid="prototype-chat-surface">
      <header className="flex min-h-12 shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-border bg-surface px-4 py-1.5">
        <div className="flex min-w-0 grow basis-56 items-center gap-3">
          <span className="grid h-7 w-7 shrink-0 place-items-center rounded-sm bg-accent-tint text-accent">
            <MessageSquare className="h-4 w-4" />
          </span>
          <div className="min-w-0">
            {/* 0.91 (Nadia) : la police des titres de globals.css (Plus Jakarta Sans, -0,01 em)
                colle les mots à cette taille (« Prépare-moiun compte rendude visite ») ; le titre
                du fil garde celle du texte, comme la carte de dossier (j89-opus-001). */}
            <h2 className="text-sm font-semibold text-text [overflow-wrap:anywhere] [font-family:var(--font-family-sans)] tracking-normal" data-testid="titre-du-fil">{conversation?.title || 'Nouvelle conversation'}</h2>
            <p className="text-xs text-text-muted">Conversation réelle, historique et fichiers conservés</p>
          </div>
        </div>
        <div className="ml-auto flex min-w-0 items-center gap-3">
          {/* Le sélecteur indique le périmètre des documents accessibles depuis la conversation. */}
          {conversation && (
            <ConversationProjectPicker
              conversationId={conversation.id}
              projectId={conversation.projectId ?? null}
              memoryScope={conversation.memoryScope ?? 'global'}
              /* L'identifiant vient du picker, jamais de la closure : une
                 conversation locale persistée pour être rattachée en change, et
                 écrire sur l'ancien laisserait l'en-tête annoncer « Documents
                 généraux » alors que le serveur cloisonne sur le projet. */
              onProjectChange={(projectId, memoryScope, conversationId) =>
                setConversationProjectId(conversationId, projectId, memoryScope)
              }
            />
          )}
          <button type="button" onClick={onClose} aria-label="Fermer la conversation" className="grid h-8 w-8 shrink-0 place-items-center rounded-md border border-border bg-surface text-text-muted hover:text-text">
            <PanelRightClose className="h-4 w-4" />
          </button>
        </div>
      </header>

      <LectureDesReponses conversationId={currentConversationId}>
        <div className="min-h-0 flex-1 overflow-hidden">
          <MessageList
            onPromptSelect={(prompt, skillId) => {
              setGuidedPrompt(prompt);
              setGuidedSkillId(skillId);
            }}
            onSaveAsCommand={openSaveCommand}
            onGuidedPanelChange={setGuidedPanelActive}
          />
        </div>
      </LectureDesReponses>
      {!guidedPanelActive && (
        <>
          <ConversationMemoryChip />
          <div className="shrink-0 border-t border-border bg-surface">
            <ChatInput
              onOpenCommandPalette={onOpenCommandPalette}
              initialPrompt={guidedPrompt ?? initialPrompt ?? undefined}
              initialSkillId={guidedSkillId}
              onInitialPromptConsumed={consumed}
              userCommands={userCommands}
              demandeDeFocus={demandeDeFocus}
            />
          </div>
        </>
      )}
    </section>
  );
}
