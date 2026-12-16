import { useSyncExternalStore } from 'react';

// L’accord est consigné par le moteur au lancement. Seule sa présence
// dans Confidentialité est temporairement signalée à cette fenêtre.
let accord: { id: string; timestamp: string } | null = null;
const auditeurs = new Set<() => void>();

function ecouter(auditeur: () => void) {
  auditeurs.add(auditeur);
  return () => { auditeurs.delete(auditeur); };
}

export function signalerAccordDebat(id: string, timestamp = new Date().toISOString()) {
  accord = { id, timestamp };
  auditeurs.forEach(f => f());
}

export function retirerAccordDebat(id: string) {
  if (accord?.id !== id) return;
  accord = null;
  auditeurs.forEach(f => f());
}

export function useAccordDebat() {
  return useSyncExternalStore(ecouter, () => accord);
}
