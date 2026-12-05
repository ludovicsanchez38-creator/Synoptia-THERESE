import type { Conversation } from '../stores/chatStore';

/** Les fils, épinglés d'abord (le dernier épinglé en tête), puis du plus récent au plus ancien. */
export function trierLesFils(conversations: Conversation[]): Conversation[] {
  return conversations
    .filter((c) => !c.ephemeral)
    .sort((a, b) => {
      if (a.pinnedAt && b.pinnedAt) return b.pinnedAt.localeCompare(a.pinnedAt);
      if (a.pinnedAt) return -1;
      if (b.pinnedAt) return 1;
      return new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime();
    });
}

/** La date courte d'un fil (tiroir des conversations et barre de gauche, 0.90). */
export function updatedLabel(date: Date): string {
  const value = new Date(date);
  if (Number.isNaN(value.getTime())) return 'Date inconnue';

  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const day = new Date(value.getFullYear(), value.getMonth(), value.getDate());
  const distance = Math.round((today.getTime() - day.getTime()) / 86_400_000);

  if (distance === 0 || distance === 1) {
    return value.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  }
  if (distance > 1 && distance < 7) {
    return value.toLocaleDateString('fr-FR', { weekday: 'short' });
  }
  return value.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
}
