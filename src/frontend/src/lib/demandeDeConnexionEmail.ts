import { create } from 'zustand';

/** Une demande explicite attend l'écran Email, déjà affiché ou chargé à la demande. */
export type ConnexionEmail = 'choix' | 'gmail' | 'microsoft';

export const useDemandeDeConnexionEmail = create<{ demande: ConnexionEmail | null }>(() => ({ demande: null }));

export function demanderLaConnexionEmail(demande: ConnexionEmail = 'choix'): void {
  useDemandeDeConnexionEmail.setState({ demande });
}
