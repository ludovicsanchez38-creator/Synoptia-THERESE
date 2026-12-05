/**
 * THÉRÈSE 0.90, lot 4 : une vue montée dans le volet de droite le sait.
 *
 * Le volet porte un en-tête unique au nom du bouton (Mail, Agenda, Clients,
 * Décision, Fichiers). Une vue qui y est montée ne répète pas son propre
 * titre (« Email », « Agenda », « Pipeline »…) : elle garde ses commandes et
 * laisse le nom à l'en-tête. Hors du volet, rien ne change.
 */
import { createContext, useContext } from 'react';

export const DansLeVolet = createContext(false);

export function useDansLeVolet(): boolean {
  return useContext(DansLeVolet);
}
