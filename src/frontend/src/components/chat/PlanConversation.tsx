import { useRef, useState } from 'react';
import { formatMessageFromResponse, lireMessagesAvant, PAGE_MESSAGES } from '../../hooks/useConversationSync';
import { demanderLOuvertureDuTravail } from '../../lib/destinationDuTravail';
import { getConversationMessages } from '../../services/api';
import type { DocumentCreateRequest } from '../../services/api/documents';
import type { Conversation, Message } from '../../stores/chatStore';
import { useDemoStore } from '../../stores/demoStore';
import { useDocumentStore } from '../../stores/documentStore';
import { Button } from '../ui/Button';
import { nombreMessagesManquants } from './conversationTronquee';

function aperçuDuRepère(message: Message) {
  const texte = message.content.trim().slice(0, 400).replace(/\s+/g, ' ');
  if (!texte) return message.hasAttachments ? 'Fichier joint' : 'Message sans texte';
  const caracteres = Array.from(texte);
  return caracteres.length > 90 ? `${caracteres.slice(0, 90).join('')}…` : texte;
}

async function lireLeFil(conversation: Conversation): Promise<Message[]> {
  const anciens = conversation.anciensNonCharges;
  const filPartiel = anciens === null || (anciens ?? 0) > 0 || nombreMessagesManquants(conversation) > 0;
  if (!conversation.synced || !filPartiel) return conversation.messages;

  // Près d’une source ancienne, la fenêtre peut aussi omettre la fin du fil.
  // Dans la fenêtre habituelle, garder les messages affichés évite de répéter
  // les tours récents dont les identifiants locaux et serveur diffèrent.
  const centreeSurUneSource = anciens !== undefined;
  let page = centreeSurUneSource
    ? (await getConversationMessages(conversation.id, PAGE_MESSAGES)).map(formatMessageFromResponse)
    : conversation.messages;
  if (page.length === 0) throw new Error('Historique absent');
  const pages = [page];
  let resteDesPages = !centreeSurUneSource || page.length === PAGE_MESSAGES;
  while (resteDesPages) {
    const ancre = page[0].id;
    page = await lireMessagesAvant(conversation.id, ancre);
    if (page.some((message) => message.id === ancre)) throw new Error('Ancre répétée');
    pages.push(page);
    resteDesPages = page.length === PAGE_MESSAGES;
  }

  const messages = pages.reverse().flat();
  if (messages.length < (conversation.messageCount ?? 0)) throw new Error('Historique incomplet');
  return messages;
}

interface PlanConversationProps {
  id: string;
  ouvert: boolean;
  conversation: Conversation;
  demandes: Message[];
  allerAuMessage: (id: string) => void;
}

export function PlanConversation({ id, ouvert, conversation, demandes, allerAuMessage }: PlanConversationProps) {
  const demonstration = useDemoStore((s) => s.enabled);
  const [documentId, setDocumentId] = useState<string>();
  const [exportEnCours, setExportEnCours] = useState(false);
  const [erreur, setErreur] = useState<string>();
  const enCours = useRef(false);
  const demandeConservee = useRef<DocumentCreateRequest>(null);

  async function exporter() {
    if (enCours.current) return;
    enCours.current = true;
    setExportEnCours(true);
    setErreur(undefined);
    try {
      if (!demandeConservee.current) {
        const messages = await lireLeFil(conversation);
        const titres = messages.filter((message) => message.role === 'user').map(aperçuDuRepère);
        demandeConservee.current = {
          title: `Plan · ${conversation.title}`,
          brief: 'Repères de la conversation, dans l’ordre des demandes.',
          project_id: conversation.projectId,
          plan_initial: { conversation_id: conversation.id, titres },
        };
      }
      if (useDemoStore.getState().enabled) return;
      const document = await useDocumentStore.getState().createDocument(demandeConservee.current);
      if (document) setDocumentId(document.id);
      else setErreur('Impossible d’enregistrer le plan. Réessaie depuis le plan de la conversation.');
    } catch {
      setErreur('Impossible de lire tout le fil. Réessaie quand l’historique est disponible.');
    } finally {
      enCours.current = false;
      setExportEnCours(false);
    }
  }

  return (
    <div
      id={id}
      hidden={!ouvert}
      className="plan-fil flex max-h-40 shrink-0 flex-col overflow-y-auto border-y border-border bg-surface p-2"
    >
      {ouvert && (
        <>
          {!demonstration && !conversation.ephemeral && (
            <div className="mb-1 shrink-0">
              {documentId ? (
                <Button type="button" size="sm" variant="secondary" className="h-auto min-h-8 max-w-full" onClick={() => demanderLOuvertureDuTravail({ kind: 'document', id: documentId })}>
                  Ouvrir dans Documents
                </Button>
              ) : (
                <Button type="button" size="sm" variant="secondary" className="h-auto min-h-8 max-w-full" aria-disabled={exportEnCours} onClick={() => void exporter()}>
                  {exportEnCours ? 'Export du plan…' : 'Exporter dans Documents'}
                </Button>
              )}
              <span aria-live="polite" aria-atomic="true" className="sr-only">
                {documentId ? 'Plan enregistré dans Documents.' : ''}
              </span>
              {erreur && <p role="alert" className="px-2 pt-1 text-sm text-error">{erreur}</p>}
            </div>
          )}
          <nav aria-label="Plan de la conversation" className="liste-demandes min-h-0 overflow-y-auto">
            <ol className="space-y-1">
              {demandes.map((message, index) => {
                const aperçu = aperçuDuRepère(message);
                return (
                  <li key={message.id}>
                    <button
                      type="button"
                      aria-label={`Demande ${index + 1} · ${aperçu}`}
                      onFocus={(event) => event.currentTarget.scrollIntoView?.({ block: 'nearest' })}
                      onClick={() => allerAuMessage(message.id)}
                      className="block w-full wrap-anywhere rounded-sm px-2 py-2 text-left text-sm text-text hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-ring"
                    >
                      {aperçu}
                    </button>
                  </li>
                );
              })}
            </ol>
          </nav>
        </>
      )}
    </div>
  );
}
