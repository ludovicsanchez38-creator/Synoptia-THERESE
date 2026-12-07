import { useEffect, useCallback } from 'react';

// B-112 : `onNewContact` et `onNewProject` ont été retirés. Ils étaient
// déclarés ici et remplis par la coque, mais aucune branche du hook ne les
// appelait : aucune touche ne pouvait les atteindre. La création reste
// accessible par les actions `contact.new` et `project.new`. Ouvrir un
// créneau ici veut dire lui donner une touche ET l'annoncer dans
// ShortcutsModal, sans quoi la fiche d'aide se remet à mentir.
interface ShortcutHandlers {
  onCommandPalette?: () => void;
  onNewConversation?: () => void;
  onShowShortcuts?: () => void;
  onToggleMemoryPanel?: () => void;
  onToggleConversationSidebar?: () => void;
  onToggleBoardPanel?: () => void;
  onToggleEmailPanel?: () => void;
  onToggleCalendarPanel?: () => void;
  onToggleTasksPanel?: () => void;
  onToggleInvoicesPanel?: () => void;
  onToggleCRMPanel?: () => void;
  onOpenSettings?: () => void;
  onSearch?: () => void;
  onOpenFile?: () => void;
  onEscape?: () => void;
  onToggleDemoMode?: () => void;
  onToggleAtelierPanel?: () => void;
  onOpenKatiaNewTask?: () => void;
  /** Personas 0.90 (Romain, Q3 de Ludo) : replier ou déplier la barre. */
  onToggleBarreLaterale?: () => void;
  /** Personas 0.90 (Romain, Q3 de Ludo) : agrandir ou réduire le volet. */
  onBasculerAgrandi?: () => void;
}

/**
 * Hook for handling global keyboard shortcuts.
 *
 * Uses Cmd (Mac) / Ctrl (Windows/Linux) as modifier.
 */
export function useKeyboardShortcuts(handlers: ShortcutHandlers) {
  const handleKeyDown = useCallback(
    (event: KeyboardEvent) => {
      // Un glisser ou une commande locale a déjà consommé cette frappe.
      if (event.defaultPrevented) return;
      // Determine the correct modifier key
      const isMac = navigator.platform.toUpperCase().indexOf('MAC') >= 0;
      const modKey = isMac ? event.metaKey : event.ctrlKey;
      const key = event.key.toLowerCase();

      // Don't trigger shortcuts when typing in inputs (except specific ones)
      const target = event.target as HTMLElement;
      const isInput =
        target.tagName === 'INPUT' ||
        target.tagName === 'TEXTAREA' ||
        target.isContentEditable;

      // Escape always works
      if (key === 'escape') {
        handlers.onEscape?.();
        return;
      }

      // These shortcuts only work with modifier key
      if (!modKey) return;

      // B-638 (Nadia, c4) : la Décision ouverte, ⌘E ⌘T ⌘I ⌘P ⌘O changeaient
      // la vue DERRIÈRE la fenêtre modale, et ⌘E empilait deux dialogues. Un
      // dialogue modal absorbe les raccourcis de navigation. Seuls les
      // réglages autorisent la palette au-dessus, pour conserver la saisie.
      // Une confirmation ou une autre modale garde la priorité.
      const dialogues = Array.from(document.querySelectorAll('[role="dialog"][aria-modal="true"]'));
      const rechercheDepuisReglages = key === 'k' && !event.shiftKey
        && dialogues.every((dialogue) => dialogue.hasAttribute('data-allow-command-palette'));
      if (dialogues.length > 0 && !rechercheDepuisReglages) return;

      // Cmd+Shift+K - Ouvrir Atelier en mode Katia + focus nouvelle tache
      if (key === 'k' && event.shiftKey) {
        event.preventDefault();
        handlers.onOpenKatiaNewTask?.();
        return;
      }

      // Cmd+K - Command palette (works even in inputs)
      if (key === 'k' && !event.shiftKey) {
        event.preventDefault();
        handlers.onCommandPalette?.();
        return;
      }

      // Cmd+/ - Show shortcuts (works even in inputs)
      if (event.key === '/') {
        event.preventDefault();
        handlers.onShowShortcuts?.();
        return;
      }

      // Cmd+N - Nouvelle conversation (fonctionne meme si le focus est dans le textarea)
      if (key === 'n' && !event.shiftKey) {
        event.preventDefault();
        handlers.onNewConversation?.();
        return;
      }

      // Cmd+, - Paramètres : promis « à tout moment » par la mise en route
      // (cycle 6, Sophie sophie-07), donc aussi depuis le composeur.
      if (event.key === ',') {
        event.preventDefault();
        handlers.onOpenSettings?.();
        return;
      }

      // Point 15 (0.91) : Cmd+D - Décision, aussi depuis une zone de texte.
      // B-1376 ignore les raccourcis dans un champ pour qu'une frappe ne
      // change pas d'écran ; ⌘D n'en change pas (la Décision s'ouvre dans le
      // volet de droite, la conversation et son texte restent en place) et
      // Ctrl+4, même geste, marche déjà depuis un champ. Sans ⇧ seulement :
      // ⌘⇧D (mode démo) garde la règle.
      if (key === 'd' && !event.shiftKey) {
        event.preventDefault();
        handlers.onToggleBoardPanel?.();
        return;
      }

      // Skip other shortcuts when in inputs
      if (isInput) return;

      // --- Shift combos first (before non-shift) ---

      // Q3 de Ludo (personas 0.90, 05/12) : deux raccourcis pour les habitués
      // de Codex et de Claude Code, sans toucher à ⌘B (le tiroir, Q5).
      // ⌘⇧S replie ou déplie la barre, comme ⌘⇧S dans Codex.
      if (key === 's' && event.shiftKey) {
        event.preventDefault();
        handlers.onToggleBarreLaterale?.();
        return;
      }

      // ⌘⇧↵ agrandit ou réduit le volet de droite.
      if (key === 'enter' && event.shiftKey) {
        event.preventDefault();
        handlers.onBasculerAgrandi?.();
        return;
      }


      // Cmd+Shift+D - Toggle demo mode
      if (key === 'd' && event.shiftKey) {
        event.preventDefault();
        handlers.onToggleDemoMode?.();
        return;
      }

      // Cmd+Shift+C - Calendar panel
      if (key === 'c' && event.shiftKey) {
        event.preventDefault();
        handlers.onToggleCalendarPanel?.();
        return;
      }

      // Cmd+Shift+F - Search memory
      if (key === 'f' && event.shiftKey) {
        event.preventDefault();
        handlers.onSearch?.();
        return;
      }

      // --- Non-shift combos ---

      // Cmd+M - Toggle memory panel
      if (key === 'm') {
        event.preventDefault();
        handlers.onToggleMemoryPanel?.();
        return;
      }

      // Cmd+B - Toggle conversation sidebar
      if (key === 'b') {
        event.preventDefault();
        handlers.onToggleConversationSidebar?.();
        return;
      }

      // Cmd+E - Toggle email panel
      if (key === 'e' && !event.shiftKey) {
        event.preventDefault();
        handlers.onToggleEmailPanel?.();
        return;
      }

      // Cmd+T - Toggle tasks panel
      if (key === 't' && !event.shiftKey) {
        event.preventDefault();
        handlers.onToggleTasksPanel?.();
        return;
      }

      // Cmd+I - Toggle invoices panel
      if (key === 'i' && !event.shiftKey) {
        event.preventDefault();
        handlers.onToggleInvoicesPanel?.();
        return;
      }

      // Cmd+P - Toggle CRM pipeline
      if (key === 'p' && !event.shiftKey) {
        event.preventDefault();
        handlers.onToggleCRMPanel?.();
        return;
      }

      // Cmd+Shift+A - Toggle Atelier (agents IA)
      if (key === 'a' && event.shiftKey) {
        event.preventDefault();
        handlers.onToggleAtelierPanel?.();
        return;
      }

      // Cmd+O - Open file
      if (key === 'o' && !event.shiftKey) {
        event.preventDefault();
        handlers.onOpenFile?.();
        return;
      }
    },
    [handlers]
  );

  useEffect(() => {
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [handleKeyDown]);
}
