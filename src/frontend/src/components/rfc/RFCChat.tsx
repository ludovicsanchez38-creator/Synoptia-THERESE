/**
 * THÉRÈSE V3 - RFCChat
 *
 * Mini-chat éphémère pour les étapes Réfléchir et Faire du workflow RFC.
 * Utilise un system prompt spécialisé "concepteur de commandes".
 *
 * BUG-097 : ajout AbortController (stop/cancel), timeout 60s,
 *           limite de contenu 8000 caractères pour éviter les boucles infinies.
 */

import { useState, useRef, useEffect, useCallback } from 'react';
import { avantDemandeInteractive } from '../../lib/demandeInteractive';
import { Send, Square } from '../../lib/icones';
import { motion, AnimatePresence } from 'framer-motion';
import { Button } from '../ui/Button';
import { streamMessage } from '../../services/api';
import { cn } from '../../lib/utils';
import { Spinner } from '../ui/Spinner';
import { retirerSources, sourcesVerifiees, type RFCMessage } from './rfcSources';

export type { RFCMessage } from './rfcSources';

const NOTE_HORS_SUITE = 'Réponse non conservée : elle ne sera pas reprise dans la suite.';

interface RFCChatProps {
  systemPrompt: string;
  placeholder: string;
  initialMessage?: string;
  initialSourceIds?: string[];
  onConversationUpdate: (messages: RFCMessage[]) => void;
  onStreamingChange?: (streaming: boolean) => void;
  /** Tour 8 : références que le moteur signale supprimées, à retirer partout. */
  onSourcesAbsentes?: (ids: string[]) => void;
}

/** Limite de contenu par réponse pour couper les boucles LLM (BUG-097) */
const MAX_RESPONSE_LENGTH = 8_000;
/** Timeout global par requête en ms (BUG-097) */
const STREAM_TIMEOUT_MS = 60_000;

export function RFCChat({ systemPrompt, placeholder, initialMessage, initialSourceIds, onConversationUpdate, onStreamingChange, onSourcesAbsentes }: RFCChatProps) {
  const [messages, setMessages] = useState<RFCMessage[]>([]);
  const [input, setInput] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [erreurChoix, setErreurChoix] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const edition = useRef(0);
  const idCounter = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  const nextId = () => `rfc-${++idCounter.current}`;

  useEffect(() => {
    onStreamingChange?.(isStreaming);
    return () => onStreamingChange?.(false);
  }, [isStreaming, onStreamingChange]);

  // Auto-scroll
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages]);

  // Cleanup : aborter le stream si le composant est démonté (changement d'étape)
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  // Envoyer le message initial si fourni
  useEffect(() => {
    if (initialMessage) {
      sendMessage(initialMessage);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** Interrompre le streaming en cours (BUG-097) */
  const stopStreaming = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  const sendMessage = useCallback(async (text?: string) => {
    const content = text || input.trim();
    if (!content || isStreaming || (abortRef.current && !abortRef.current.signal.aborted)) return;
    const controller = new AbortController();
    abortRef.current = controller;
    setErreurChoix('');
    if (avantDemandeInteractive) {
      // Attendre avant de vider la saisie ou de lancer le délai de réponse.
      const version = edition.current;
      if (text) setInput(text);
      try {
        await avantDemandeInteractive(controller.signal);
      } catch (error) {
        if (!controller.signal.aborted) {
          abortRef.current = null;
          setErreurChoix(error instanceof Error ? error.message : 'Vérifie ton modèle avant de réessayer.');
        }
        return;
      }
      if (controller.signal.aborted) return;
      if (edition.current !== version) {
        abortRef.current = null;
        return;
      }
    }

    const userMsg: RFCMessage = { id: nextId(), role: 'user', content };
    const updatedMessages = [...messages, userMsg];
    setMessages(updatedMessages);
    setInput('');
    setIsStreaming(true);

    const assistantMsg: RFCMessage = { id: nextId(), role: 'assistant', content: '' };
    setMessages((prev) => [...prev, assistantMsg]);

    // AbortController pour le stop button + timeout (BUG-097)
    const timeoutId = setTimeout(() => {
      controller.abort();
    }, STREAM_TIMEOUT_MS);

    try {
      // Préfixer le message avec le contexte système pour le RFC
      // Ajouter une instruction explicite de ne pas utiliser d'outils (BUG-097)
      const prefixedMessage = `[Instructions système : ${systemPrompt}\n\nIMPORTANT : Tu es dans un mini-chat RFC (Réfléchir-Faire-Capturer). Ne fais PAS d'appels d'outils (web_search, browser, mémoire, etc.). Réponds uniquement avec du texte. Sois concis (max 500 mots par réponse).]\n\nMessage de l'utilisateur : ${content}`;
      // Tour 7 : seules les réponses vérifiées sont reprises. Une réponse
      // refusée ou interrompue n'empêche plus la suite ; sans réponse
      // vérifiée, le message part seul (aucune référence, aucun document).
      const sources = sourcesVerifiees(messages, initialSourceIds);
      const stream = streamMessage({
        message: prefixedMessage,
        stream: true,
        rfc_source_ids: sources.length ? sources : undefined,
        disable_tools: true,  // BUG-097 : pas d'outils dans le mini-chat RFC
        // Tour 8 (relecture 7) : la consigne du mini-chat exclut la mémoire ;
        // ni fiche ni extrait indexé n'accompagnent ses messages.
        include_memory: false,
      }, controller.signal);

      let accumulated = '';
      let wasTruncated = false;
      let absentes: string[] = [];
      for await (const chunk of stream) {
        // Vérifier si annulé (BUG-097)
        if (controller.signal.aborted) break;

        if (chunk.type === 'done' && chunk.message_id) {
          assistantMsg.sourceId = chunk.message_id;
        }
        if (chunk.type === 'done' && chunk.rfc_sources_absentes?.length) {
          absentes = chunk.rfc_sources_absentes;
        }
        if (chunk.type === 'error' || chunk.type === 'memory_consent_required') {
          throw new Error(chunk.content || 'Cet envoi a été refusé. Vérifie tes accords avant de réessayer.');
        }
        if (chunk.type === 'text') {
          accumulated += chunk.content;

          // Garde-fou : couper si la réponse dépasse la limite (BUG-097)
          if (accumulated.length > MAX_RESPONSE_LENGTH) {
            accumulated = accumulated.slice(0, MAX_RESPONSE_LENGTH);
            wasTruncated = true;
            controller.abort(); // Arrêter le stream
            break;
          }

          setMessages((prev) =>
            prev.map((m) => (m.id === assistantMsg.id ? { ...m, content: accumulated } : m))
          );
        }
        // Ignorer les chunks de type tool_result/status pour le RFC (BUG-097)
      }

      if (wasTruncated) {
        accumulated += '\n\n_(Réponse tronquée - trop longue)_';
      }

      const finalContent = accumulated || (controller.signal.aborted ? '_(Interrompu)_' : '');
      const finalMessages = retirerSources(
        [...updatedMessages, { ...assistantMsg, content: finalContent, horsSuite: !assistantMsg.sourceId }], absentes);
      setMessages(finalMessages);
      onConversationUpdate(finalMessages);
      if (absentes.length) onSourcesAbsentes?.(absentes);
    } catch (err) {
      // AbortError = annulation volontaire, pas une erreur
      const isAbort = err instanceof DOMException && err.name === 'AbortError';
      if (isAbort) {
        // Garder le contenu accumulé tel quel
        const currentMessages = [...updatedMessages];
        setMessages((prev) => {
          const lastMsg = prev.find((m) => m.id === assistantMsg.id);
          const content = lastMsg?.content || '_(Interrompu)_';
          const final = [...currentMessages, { ...assistantMsg, content, horsSuite: !assistantMsg.sourceId }];
          // Mettre à jour via le callback dans le prochain tick
          setTimeout(() => onConversationUpdate(final), 0);
          return final;
        });
      } else {
        const content = err instanceof Error ? err.message : 'Erreur de communication. Réessaie.';
        const final = [...updatedMessages, { ...assistantMsg, sourceId: undefined, content, horsSuite: true }];
        setMessages(final);
        // L'étape suivante sait qu'un échange a eu lieu, sans le reprendre.
        onConversationUpdate(final);
      }
    } finally {
      clearTimeout(timeoutId);
      abortRef.current = null;
      setIsStreaming(false);
    }
  }, [input, isStreaming, messages, systemPrompt, initialSourceIds, onConversationUpdate, onSourcesAbsentes]);

  const attenteReponse = isStreaming && messages[messages.length - 1]?.content === '';

  return (
    <div className="flex flex-col h-full">
      {/* Messages */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto space-y-3 p-3">
        <AnimatePresence initial={false}>
          {messages.map((msg) => (
            <motion.div
              key={msg.id}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              className={cn(
                'px-3 py-2 rounded-md text-sm max-w-[85%]',
                msg.role === 'user'
                  ? 'ml-auto bg-accent-cyan/10 text-text'
                  : 'mr-auto bg-surface-elevated text-text',
              )}
            >
              <p className="whitespace-pre-wrap">{msg.content}</p>
              {msg.horsSuite && (
                <p className="mt-1 text-xs text-text-muted">{NOTE_HORS_SUITE}</p>
              )}
            </motion.div>
          ))}
        </AnimatePresence>

        <div role="status" aria-live="polite" aria-atomic="true"
          className={attenteReponse ? 'flex items-center gap-2 text-text-muted text-sm' : 'sr-only'}>
          {attenteReponse && <><Spinner taille="bouton" />THÉRÈSE réfléchit...</>}
        </div>
      </div>

      {erreurChoix && <p role="alert" className="px-3 text-sm text-error">{erreurChoix}</p>}
      {/* Input */}
      <div className="p-3 border-t border-border">
        <div className="flex items-end gap-2">
          <textarea aria-label="Message"
            ref={textareaRef}
            value={input}
            onChange={(e) => { edition.current++; setInput(e.target.value); }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
              }
            }}
            placeholder={placeholder}
            disabled={isStreaming}
            rows={2}
            className="flex-1 resize-none bg-surface-elevated/60 text-text text-sm leading-5 rounded-md px-3 py-2 border border-border focus:border-accent-cyan/50 focus:outline-none placeholder:text-text-muted"
          />
          {/* BUG-097 : Stop button pendant le streaming */}
          {isStreaming ? (
            <Button
              variant="primary"
              size="icon"
              className="h-9 w-9 flex-shrink-0 bg-error hover:bg-error/80"
              onClick={stopStreaming}
              aria-label="Arrêter la réponse"
              title="Arrêter la réponse"
            >
              <Square className="w-4 h-4" />
            </Button>
          ) : (
            <Button
              variant="primary"
              size="icon"
              className="h-9 w-9 flex-shrink-0"
              onClick={() => sendMessage()}
              disabled={!input.trim()}
              aria-label="Envoyer"
              title="Envoyer"
            >
              <Send className="w-4 h-4" />
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
