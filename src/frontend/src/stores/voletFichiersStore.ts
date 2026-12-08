/**
 * THÉRÈSE - dossier ouvert dans le volet Fichiers
 *
 * Point 17 quinquies (0.91) : « crée un dossier dans ce répertoire » ne
 * désignait rien pour le modèle, le dossier du volet restant dans l'état
 * local de FileBrowser. Le volet publie ici le dossier qu'il a pu lire ;
 * la saisie du chat l'envoie avec la demande (`repertoire_ouvert`).
 */

import { create } from 'zustand';

interface VoletFichiersState {
  dossierOuvert: string | null;
  poserDossierOuvert: (dossier: string | null) => void;
  /**
   * 0.90.2 (persona Hélène, paquet du 08/12) : après « Créer » sur une carte
   * de dossier, le volet ouvert affichait encore « Dossier vide ». Chaque
   * création vérifiée par le moteur avance ce compteur ; le volet relit alors
   * le dossier qu'il montre, sans geste de la personne.
   */
  versionDuContenu: number;
  signalerDossierCree: () => void;
}

export const useVoletFichiersStore = create<VoletFichiersState>((set) => ({
  dossierOuvert: null,
  poserDossierOuvert: (dossier) => set({ dossierOuvert: dossier || null }),
  versionDuContenu: 0,
  signalerDossierCree: () => set((etat) => ({ versionDuContenu: etat.versionDuContenu + 1 })),
}));

/** Les champs à joindre à la requête du chat : rien si aucun dossier lisible n'est ouvert. */
export function champsDuVoletFichiers(): { repertoire_ouvert?: string } {
  const dossier = useVoletFichiersStore.getState().dossierOuvert;
  return dossier ? { repertoire_ouvert: dossier } : {};
}
