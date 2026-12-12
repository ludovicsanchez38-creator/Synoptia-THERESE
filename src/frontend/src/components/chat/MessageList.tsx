import { useEffect, useId, useLayoutEffect, useRef, useCallback, useMemo, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { List } from '../../lib/icones';
import { Virtuoso, type VirtuosoHandle } from 'react-virtuoso';
import { useChatStore } from '../../stores/chatStore';
import {
  useConfirmationsDeLaConversation,
  useToolConfirmationStore,
} from '../../stores/toolConfirmationStore';
import { useAccessibilityStore } from '../../stores/accessibilityStore';
import { announceToScreenReader } from '../../lib/accessibility';
import { MessageBubble } from './MessageBubble';
import { TypingIndicator } from './TypingIndicator';
import { Button } from '../ui/Button';
import { HomeCommands } from '../home';
import { EntitySuggestion } from './EntitySuggestion';
import { useDemoMask } from '../../hooks';
import { computeFollowOutput } from './followOutput';

/** Distance au bas sous laquelle le fil est considéré « en bas » (Virtuoso et recalage). */
const SEUIL_BAS_PX = 120;
import { nombreMessagesManquants } from './conversationTronquee';
import { lireMessagesAvant, PAGE_MESSAGES } from '../../hooks/useConversationSync';
import type { Conversation, Message } from '../../stores/chatStore';
import { PlanConversation } from './PlanConversation';

interface MessageListProps {
  onPromptSelect?: (prompt: string, skillId?: string) => void;
  onSaveAsCommand?: (userPrompt: string, assistantContent: string) => void;
  onGuidedPanelChange?: (active: boolean) => void;
}

// Revue adversariale US-010 : Header/Footer au niveau MODULE. Définis inline,
// leur identité changeait à chaque rendu et react-virtuoso (comparaison par
// référence) démontait/remontait le sous-arbre à chaque flush de phrase :
// l'animation d'entrée du TypingIndicator rejouait en boucle pendant tout le
// stream. Le Footer lit les stores directement pour rester autonome.
function ListHeader() {
  return <div className="pt-4" aria-hidden="true" />;
}

function ChargementHistorique({ conversation }: { conversation: Conversation }) {
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState(false);
  const restants = conversation.anciensNonCharges === undefined
    ? nombreMessagesManquants(conversation)
    : conversation.anciensNonCharges;
  if (restants === 0) return null;

  async function charger() {
    const ancre = conversation.messages[0].id;
    setEnCours(true);
    setErreur(false);
    try {
      const page = await lireMessagesAvant(conversation.id, ancre);
      useChatStore.getState().ajouterHistorique(conversation.id, ancre, page, page.length === PAGE_MESSAGES);
    } catch {
      setErreur(true);
    } finally {
      setEnCours(false);
    }
  }

  return (
    <div className="mx-auto flex min-w-0 max-w-3xl flex-1 flex-wrap items-center gap-x-3 px-4 pt-2 text-xs text-text-muted">
      <span role="status">
        {erreur ? 'Impossible de charger les messages plus anciens.' : restants === 1
          ? '1 message plus ancien non chargé'
          : restants === null ? '' : `${restants} messages plus anciens non chargés`}
      </span>
      <button
        type="button"
        disabled={enCours}
        onClick={() => void charger()}
        className="rounded-sm px-1 py-1 text-accent underline underline-offset-2 focus-visible:outline-2 disabled:opacity-60"
      >
        {enCours ? 'Chargement…' : 'Charger les messages plus anciens'}
      </button>
    </div>
  );
}

function ListFooter() {
  const isStreaming = useChatStore((state) => state.isStreaming);
  const fournisseurCourant = useChatStore((state) => state.fournisseurCourant);
  // B-812 : dès que la bulle d'assistant en flux existe, elle EST l'emplacement
  // de la réponse ; l'indicateur « Réflexion... » ne s'y ajoute plus.
  const bulleEnFlux = useChatStore((state) => {
    const conversation = state.conversations.find((c) => c.id === state.currentConversationId);
    const dernier = conversation?.messages[conversation.messages.length - 1];
    return dernier?.role === 'assistant' && Boolean(dernier.isStreaming);
  });
  const reduceMotion = useAccessibilityStore((s) => s.reduceMotion);
  return (
    <div className="max-w-3xl mx-auto px-4 pb-4">
      <AnimatePresence>
        {isStreaming && !bulleEnFlux && (
          <motion.div
            initial={reduceMotion ? false : { opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
          >
            <TypingIndicator />
          </motion.div>
        )}
      </AnimatePresence>
      {/* B-942 : le repère appartient à l'attente du fil, y compris lorsque
          la bulle assistant vide remplace l'indicateur (B-812). */}
      {isStreaming && fournisseurCourant === 'ollama' && (
        <p className="text-xs text-text-muted mt-2">
          Avec un modèle local, cela peut prendre plusieurs minutes.
        </p>
      )}
    </div>
  );
}

export function MessageList({ onPromptSelect, onSaveAsCommand, onGuidedPanelChange }: MessageListProps) {
  // Subscribe to actual state to trigger re-renders when messages change
  const conversations = useChatStore((state) => state.conversations);
  const currentConversationId = useChatStore((state) => state.currentConversationId);
  const isStreaming = useChatStore((state) => state.isStreaming);
  const clearMessageEntities = useChatStore((state) => state.clearMessageEntities);
  const { enabled: demoEnabled, maskText } = useDemoMask();
  // B-248 : le calque de confirmation est fixe, à la racine de l'application,
  // et recouvrait la fin du dernier message. Le fil réserve la bande qu'il
  // occupe tant qu'une action attend.
  const confirmationsEnAttente = useConfirmationsDeLaConversation().length;
  const hauteurCalqueConfirmation = useToolConfirmationStore((state) => state.hauteurCalque);
  const ancreCalqueConfirmation = useToolConfirmationStore((state) => state.ancreCalque);
  const announceMessages = useAccessibilityStore((s) => s.announceMessages);
  const filPrecedent = useRef<Conversation | null>(null);
  const [planOuvert, setPlanOuvert] = useState(false);
  const idPlan = useId();

  // Compute current conversation from subscribed state
  const conversation = conversations.find((c) => c.id === currentConversationId) || null;
  const ajoutsEnTête = conversation?.messagesAjoutesAuDebut ?? 0;
  const suiviHistorique = useRef({ conversationId: currentConversationId, ajoutsEnTête });

  const handleEntityDismiss = useCallback((messageId: string) => {
    clearMessageEntities(messageId);
  }, [clearMessageEntities]);

  const handleEntitySaved = useCallback(() => {
    console.log('Entity saved to memory');
  }, []);

  // US-012 : Annoncer les nouveaux messages assistant au lecteur d'écran
  useEffect(() => {
    const avant = filPrecedent.current;
    filPrecedent.current = conversation;
    if (!announceMessages || !conversation || avant?.id !== conversation.id) return;
    const dernier = conversation.messages.at(-1);
    if (dernier?.role !== 'assistant' || dernier.isStreaming) return;

    // La réponse garde son identifiant jusqu’à la fin du flux. Une réponse
    // immédiate s’ajoute à la suite du fil, contrairement à une relecture.
    const precedent = avant.messages.at(-1);
    const finDuFlux = precedent?.id === dernier.id && precedent.isStreaming;
    const ajout = conversation.messages.length > avant.messages.length && (
      precedent
        ? conversation.messages[avant.messages.length - 1].id === precedent.id
        : !avant.messageCount
    );
    if (finDuFlux || ajout) announceToScreenReader('Nouveau message de Thérèse');
  }, [conversation, announceMessages]);

  // Mode démo : masquer le contenu des messages avant rendu
  const displayMessages = useMemo(() => {
    if (!conversation) return [];
    if (!demoEnabled) return conversation.messages;
    return conversation.messages.map((msg) => ({
      ...msg,
      content: maskText(msg.content),
      // B-933 : les entités détectées portent des noms réels, et
      // « Enregistrer » les écrirait dans la vraie mémoire : aucune
      // suggestion d'entité en démonstration.
      detectedEntities: undefined,
      // B-483 : titres de sources web et noms de fichiers générés restaient en
      // clair sous le masque.
      webSources: msg.webSources?.map((source) => ({
        ...source,
        title: maskText(source.title),
        snippet: maskText(source.snippet),
      })),
      skillFile: msg.skillFile ? { ...msg.skillFile, file_name: maskText(msg.skillFile.file_name) } : msg.skillFile,
      skillFiles: msg.skillFiles?.map((file) => ({ ...file, file_name: maskText(file.file_name) })),
    }));
  }, [demoEnabled, conversation, maskText]);

  const demandes = displayMessages.length >= 12 ? displayMessages.filter((message) => message.role === 'user') : [];
  const proposerPlan = demandes.length >= 2;

  // Une bulle mémorisée garde son action. Au clic, elle doit lire la fenêtre
  // affichée à cet instant, qui peut inclure des messages chargés depuis.
  const fenêtreAffichée = useRef(displayMessages);
  useLayoutEffect(() => {
    fenêtreAffichée.current = displayMessages;
  }, [displayMessages]);

  // US-010 : le scroll ne « colle » au bas que si l'utilisateur y est déjà.
  // react-virtuoso gère la position ; followOutput décide du comportement.
  useLayoutEffect(() => {
    const suivi = suiviHistorique.current;
    if (suivi.conversationId !== currentConversationId || suivi.ajoutsEnTête > ajoutsEnTête) {
      suiviHistorique.current = { conversationId: currentConversationId, ajoutsEnTête };
    }
  }, [currentConversationId, ajoutsEnTête]);
  const followOutput = useCallback(
    (isAtBottom: boolean) => {
      const courant = useChatStore.getState().currentConversation();
      const suivi = suiviHistorique.current;
      const nouveauSuivi = {
        conversationId: courant?.id ?? null,
        ajoutsEnTête: courant?.messagesAjoutesAuDebut ?? 0,
      };
      suiviHistorique.current = nouveauSuivi;
      // Virtuoso conserve déjà la position quand on ajoute au début du fil.
      if (suivi.conversationId === nouveauSuivi.conversationId && suivi.ajoutsEnTête < nouveauSuivi.ajoutsEnTête) return false;
      return computeFollowOutput(isAtBottom, isStreaming);
    },
    [isStreaming]
  );

  // Suggestion Dr_logic 20/07 : ENVOYER un message ramène toujours en bas
  // (même si on avait remonté l'historique) ; pendant la réponse, le scroll
  // manuel reste respecté (followOutput ci-dessus ne change pas).
  const virtuosoRef = useRef<VirtuosoHandle>(null);
  useEffect(() => {
    const onScrollBottom = () => {
      virtuosoRef.current?.scrollToIndex({ index: 'LAST', behavior: 'smooth' });
    };
    window.addEventListener('therese:scroll-chat-bottom', onScrollBottom);
    return () => window.removeEventListener('therese:scroll-chat-bottom', onScrollBottom);
  }, []);

  // 0.91 (lot ecran6, Nadia) : une carte qui apparaît ou grandit (réserve),
  // une bannière qui pousse le composeur, réduisent la zone du fil par le bas.
  // Le haut ne bouge pas, donc le bas s'éloigne d'autant : si l'on était en
  // bas avant ce rétrécissement, on y reste (bas du dernier message, là où la
  // réponse se termine) ; si l'on avait remonté le fil, on ne bouge pas.
  // Référence par état : la zone n'existe qu'une fois le premier message là.
  const [zone, setZone] = useState<HTMLDivElement | null>(null);
  // WebKit peut tronquer le défilement quand Virtuoso démonte les messages
  // avant de réserver leur hauteur. Conserver cette hauteur le temps du saut,
  // à l'ouverture du fil comme lors du choix d'une demande éloignée.
  const finDuSaut = useRef<() => void>(() => {});
  const garderLaHauteur = useCallback((liste: HTMLElement) => {
    finDuSaut.current();
    const minimum = liste.style.minHeight;
    liste.style.minHeight = `${liste.offsetHeight}px`;
    let image = requestAnimationFrame(() => { image = requestAnimationFrame(liberer); });
    function liberer() {
      cancelAnimationFrame(image);
      liste.style.minHeight = minimum;
      finDuSaut.current = () => {};
    }
    finDuSaut.current = liberer;
  }, []);

  useLayoutEffect(() => {
    const defil = zone?.querySelector<HTMLElement>('[data-virtuoso-scroller="true"]');
    const liste = defil?.querySelector<HTMLElement>('[data-testid="virtuoso-item-list"]');
    if (!defil || !liste) return;
    const ouverture = new MutationObserver(() => {
      if (liste.style.visibility === 'hidden') return;
      ouverture.disconnect();
      garderLaHauteur(liste);
      defil.scrollTop = defil.scrollHeight - defil.clientHeight;
    });
    if (liste.style.visibility === 'hidden') ouverture.observe(liste, { attributeFilter: ['style'] });
    return () => {
      ouverture.disconnect();
      finDuSaut.current();
    };
  }, [zone, currentConversationId, garderLaHauteur]);

  useEffect(() => {
    if (!zone || typeof ResizeObserver === 'undefined') return;
    let hauteurAvant = zone.getBoundingClientRect().height;
    const observateur = new ResizeObserver(() => {
      const hauteur = zone.getBoundingClientRect().height;
      const perte = hauteurAvant - hauteur;
      hauteurAvant = hauteur;
      if (perte <= 0) return;
      const defil = zone.querySelector<HTMLElement>('[data-virtuoso-scroller="true"]');
      if (!defil) return;
      const distanceAuBas = defil.scrollHeight - defil.scrollTop - defil.clientHeight;
      if (distanceAuBas <= perte + SEUIL_BAS_PX) {
        // Défilement natif : Virtuoso n'a pas encore pris sa nouvelle hauteur
        // et calerait la fin sur l'ancienne. Une seconde fois à l'image
        // suivante, quand il a remesuré.
        const auBas = () => { defil.scrollTop = defil.scrollHeight; };
        auBas();
        requestAnimationFrame(auBas);
      }
    });
    observateur.observe(zone);
    return () => observateur.disconnect();
  }, [zone]);

  const demandeChoisie = useRef<string | null>(null);
  const aRecentrer = useRef<string | null>(null);

  function basculerPlan() {
    // Mesurer avant que le fil reprenne toute la largeur. Si le lecteur
    // a déjà quitté cette demande, ne pas le ramener à son ancien choix.
    if (planOuvert && zone && demandeChoisie.current) {
      const bulle = Array.from(zone.querySelectorAll<HTMLElement>('[data-message-id]'))
        .find((element) => element.dataset.messageId === demandeChoisie.current);
      if (bulle) {
        const cadre = zone.getBoundingClientRect();
        const position = bulle.getBoundingClientRect();
        if (position.bottom > cadre.top && position.top < cadre.bottom) {
          aRecentrer.current = demandeChoisie.current;
        }
      }
    }
    demandeChoisie.current = null;
    setPlanOuvert(!planOuvert);
  }

  useLayoutEffect(() => {
    const id = aRecentrer.current;
    aRecentrer.current = null;
    if (planOuvert || !id) return;
    // Laisser Virtuoso remesurer les messages à leur nouvelle largeur.
    let image = requestAnimationFrame(() => {
      image = requestAnimationFrame(() => {
        const index = fenêtreAffichée.current.findIndex((message) => message.id === id);
        if (index >= 0) virtuosoRef.current?.scrollToIndex({ index, align: 'center', behavior: 'auto' });
      });
    });
    return () => cancelAnimationFrame(image);
  }, [planOuvert, currentConversationId]);

  function allerAuMessage(id: string) {
    // L'identifiant reste stable après un ajout en tête. Virtuoso attend un indice
    // dans les données courantes, indépendamment de firstItemIndex.
    const index = fenêtreAffichée.current.findIndex((message) => message.id === id);
    if (index < 0) return;
    demandeChoisie.current = id;
    const liste = zone?.querySelector<HTMLElement>('[data-testid="virtuoso-item-list"]');
    if (liste) garderLaHauteur(liste);
    virtuosoRef.current?.scrollToIndex({ index, align: 'center', behavior: 'auto' });
  }

  // Virtuoso requiert un indice positif qui diminue à chaque ajout en tête.
  const firstItemIndex = 1_000_000_000 - ajoutsEnTête;

  const itemContent = useCallback(
    (_index: number, message: Message) => (
      <div className="max-w-3xl mx-auto px-4 py-2" data-testid="chat-message-item">
        <MessageBubble
          message={message}
          onSaveAsCommand={
            message.role === 'assistant' && !message.isStreaming && onSaveAsCommand
              ? () => {
                  const messages = fenêtreAffichée.current;
                  const position = messages.findIndex(({ id }) => id === message.id);
                  let userPrompt = '';
                  for (let i = position - 1; i >= 0; i--) {
                    if (messages[i].role === 'user') {
                      userPrompt = messages[i].content;
                      break;
                    }
                  }
                  onSaveAsCommand(userPrompt, message.content);
                }
              : undefined
          }
        />

        {/* Show entity suggestions after assistant messages */}
        {message.role === 'assistant' && message.detectedEntities && (
          (message.detectedEntities.contacts.length > 0 ||
            message.detectedEntities.projects.length > 0) && (
            <EntitySuggestion
              contacts={message.detectedEntities.contacts}
              projects={message.detectedEntities.projects}
              messageId={message.id}
              onDismiss={() => handleEntityDismiss(message.id)}
              onSaved={handleEntitySaved}
            />
          )
        )}
      </div>
    ),
    [onSaveAsCommand, handleEntityDismiss, handleEntitySaved]
  );

  // Empty state with guided prompts UI
  if (!conversation || conversation.messages.length === 0) {
    return (
      <div className="h-full overflow-y-auto flex items-center justify-center py-8">
        <HomeCommands onPromptSelect={onPromptSelect || (() => {})} onGuidedPanelChange={onGuidedPanelChange} />
      </div>
    );
  }

  return (
    // Revue adversariale US-010 : PAS d'aria-live sur un conteneur virtualisé
    // (remonter une vieille conversation monte d'anciens messages dans le DOM
    // -> le lecteur d'écran les annoncerait comme nouveaux). Les nouveaux
    // messages sont annoncés via announceToScreenReader (canal dédié).
    <div
      className="@container flex h-full flex-col"
      aria-label="Messages de la conversation"
      data-testid="chat-message-list"
    >
      <div className="flex shrink-0 items-center">
        <ChargementHistorique key={conversation.id} conversation={conversation} />
        {proposerPlan && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="my-1 mr-3 ml-auto shrink-0 gap-2"
            aria-label="Plan de la conversation"
            aria-expanded={planOuvert}
            aria-controls={idPlan}
            onClick={basculerPlan}
          >
            <List aria-hidden="true" className="h-4 w-4" />
            Plan
          </Button>
        )}
      </div>
      <div className="min-h-0 flex-1 [container:lecture/size]">
        <div className="disposition-fil flex h-full flex-col">
          {proposerPlan && (
            <PlanConversation
              key={conversation.id}
              id={idPlan}
              ouvert={planOuvert}
              conversation={conversation}
              demandes={demandes}
              allerAuMessage={allerAuMessage}
            />
          )}
          <div ref={setZone} className="min-h-0 min-w-0 flex-1">
            {/* US-010 : virtualisation - seuls les messages visibles sont montés,
                les longues conversations restent fluides.
                key={conversation.id} : changer de conversation REMONTE la liste,
                donc initialTopMostItemIndex repositionne en bas (sinon on héritait
                d'un offset en pixels arbitraire de la conversation précédente). */}
            <Virtuoso
              ref={virtuosoRef}
              key={conversation.id}
              style={{ height: '100%' }}
              data={displayMessages}
              firstItemIndex={firstItemIndex}
              computeItemKey={(index, message) => message.id || String(index)}
              itemContent={itemContent}
              // Pendant le choix d'une demande, le recalcul des hauteurs
              // à l'ouverture du plan ne doit pas ramener en bas du fil.
              followOutput={planOuvert && !isStreaming ? false : followOutput}
              atBottomThreshold={SEUIL_BAS_PX}
              initialTopMostItemIndex={{ index: 'LAST', align: 'end' }}
              increaseViewportBy={{ top: 400, bottom: 400 }}
              components={{ Header: ListHeader, Footer: ListFooter }}
            />
          </div>
        </div>
      </div>
      {/* Réserve d'espace, pas un déplacement : la carte doit rester visible
          quand un canevas remplace le contenu principal. Hauteur de la pile
          plus l'écart mesuré entre son bas et celui du fil (96 px tant qu'il
          n'est pas mesuré). 0.91 (lot ecran6) : l'ancrage fixe de 96 px
          laissait une bande vide d'environ 90 px au-dessus de la carte. */}
      {confirmationsEnAttente > 0 && (
        <div
          data-testid="reserve-confirmation"
          aria-hidden="true"
          className="shrink-0"
          style={{ height: `${hauteurCalqueConfirmation + ancreCalqueConfirmation}px` }}
        />
      )}
    </div>
  );
}
