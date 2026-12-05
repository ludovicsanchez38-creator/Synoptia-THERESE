import { create } from 'zustand';

/**
 * Q5 de la carte des personas (Ludo, 05/12 à 19h10) : le nom de l'expéditeur
 * ouvre la fiche en lecture du Pipeline (avec Modifier dedans). Le Mail pose
 * la demande ; la coque ouvre Clients sur l'onglet Activités, avec la fiche.
 */
export const useDemandeDeFicheClient = create<{ contactId: string | null }>(() => ({ contactId: null }));

export function demanderLaFicheClient(contactId: string): void {
  useDemandeDeFicheClient.setState({ contactId });
}
