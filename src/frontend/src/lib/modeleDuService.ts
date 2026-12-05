/**
 * THÉRÈSE 0.90, lot 4 : le modèle du service principal, lu pour l'afficher à
 * côté des boutons qui appellent l'IA (components/ui/ModeleDuService.tsx).
 * Gardé trente secondes, relu dès que les Paramètres le changent ; sans
 * lecture possible, null plutôt qu'un nom deviné.
 */
import { useEffect, useState } from 'react';

import { libelleDuFournisseur } from './libellesFournisseurs';
import { getLLMConfig } from '../services/api';

const DUREE_DU_CACHE = 30_000;
let cache: { quand: number; promesse: Promise<string | null> } | null = null;

function lireLeModele(): Promise<string | null> {
  if (cache && Date.now() - cache.quand < DUREE_DU_CACHE) return cache.promesse;
  let promesse: Promise<string | null>;
  try {
    promesse = getLLMConfig()
      .then((config) => (config?.provider && config.model ? `${libelleDuFournisseur(config.provider)} · ${config.model}` : null))
      .catch(() => null);
  } catch {
    // Lecture impossible (service absent) : aucun nom deviné.
    promesse = Promise.resolve(null);
  }
  cache = { quand: Date.now(), promesse };
  return promesse;
}

/** Pour les essais : oublier la configuration gardée. */
export function _oublierLeModeleDuService(): void {
  cache = null;
}

export function useModeleDuService(): string | null {
  const [libelle, setLibelle] = useState<string | null>(null);
  useEffect(() => {
    let actif = true;
    const lire = () => { void lireLeModele().then((l) => { if (actif) setLibelle(l); }); };
    const relire = () => { cache = null; lire(); };
    lire();
    window.addEventListener('therese:llm-config-changed', relire);
    return () => {
      actif = false;
      window.removeEventListener('therese:llm-config-changed', relire);
    };
  }, []);
  return libelle;
}
