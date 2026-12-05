/**
 * 0.90, lot B : l'état du choix des fournisseurs du Board (clés saisies,
 * choix gardé, vérification juste avant le lancement). L'affichage est dans
 * ChoixDesFournisseurs.tsx ; voir lib/fournisseursDuBoard.ts pour les règles.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { getFournisseursDuBoard, type AdvisorRole, type FournisseursDuBoard } from '../../services/api';
import {
  choixEffectif,
  demandeDesFournisseurs,
  erreurDesFournisseurs,
  lireLeChoix,
  memoriserLeChoix,
  type ChoixDuConseiller,
  type ChoixMemorise,
} from '../../lib/fournisseursDuBoard';

export type EtatDesFournisseurs = 'chargement' | 'pret' | 'echec';

export interface VerificationAvantLancement {
  erreur: string | null;
  /** Ce qui part au moteur ; le choix gardé seul si les clés n'ont pu être lues. */
  fournisseurs: Record<string, string>;
  choix: ChoixDuConseiller[] | null;
}

export function useFournisseursDuBoard(actif: boolean) {
  const [etat, setEtat] = useState<EtatDesFournisseurs>('chargement');
  const [info, setInfo] = useState<FournisseursDuBoard | null>(null);
  const [memorise, setMemorise] = useState<ChoixMemorise>(() => lireLeChoix());
  // Tenu à jour par `choisir` (jamais écrit pendant le rendu).
  const memoriseRef = useRef(memorise);
  const vivant = useRef(true);

  useEffect(() => {
    vivant.current = true;
    return () => { vivant.current = false; };
  }, []);

  const recharger = useCallback(async (): Promise<FournisseursDuBoard | null> => {
    try {
      const lu = await getFournisseursDuBoard();
      // Une réponse d'une autre forme (moteur plus ancien) vaut un échec de lecture.
      if (!lu || !Array.isArray(lu.disponibles) || typeof lu.par_defaut !== 'object') {
        throw new Error('Réponse inattendue');
      }
      if (vivant.current) {
        setInfo(lu);
        setEtat('pret');
      }
      return lu;
    } catch {
      if (vivant.current) setEtat('echec');
      return null;
    }
  }, []);

  useEffect(() => {
    if (!actif) return;
    void recharger();
    // Une clé ajoutée ou retirée dans Paramètres se voit sans rouvrir l'écran.
    const surChangement = () => { void recharger(); };
    window.addEventListener('therese:llm-config-changed', surChangement);
    return () => window.removeEventListener('therese:llm-config-changed', surChangement);
  }, [actif, recharger]);

  const choisir = useCallback((role: AdvisorRole, fournisseur: string) => {
    const suivant = { ...memoriseRef.current, [role]: fournisseur };
    memoriseRef.current = suivant;
    setMemorise(suivant);
    memoriserLeChoix(suivant);
  }, []);

  const choix = useMemo(() => (info ? choixEffectif(info, memorise) : null), [info, memorise]);

  /** Ce qui part au moteur maintenant : ce que l'écran montre, ou le choix gardé. */
  const demande = useMemo((): Record<string, string> => {
    if (choix) return demandeDesFournisseurs(choix);
    const garde: Record<string, string> = {};
    for (const [role, f] of Object.entries(memorise)) if (f) garde[role] = f;
    return garde;
  }, [choix, memorise]);

  /** Ce qui empêche de lancer selon ce que l'écran montre ; null si rien. */
  const erreur = useMemo(() => (info && choix ? erreurDesFournisseurs(info, choix) : null), [info, choix]);

  /** Relit les clés juste avant de lancer : une clé retirée entre-temps se dit ici. */
  const verifierAvantLancement = useCallback(async (): Promise<VerificationAvantLancement> => {
    const frais = await recharger();
    if (!frais) {
      const garde: Record<string, string> = {};
      for (const [role, f] of Object.entries(memoriseRef.current)) if (f) garde[role] = f;
      return { erreur: null, fournisseurs: garde, choix: null };
    }
    const choixFrais = choixEffectif(frais, memoriseRef.current);
    return {
      erreur: erreurDesFournisseurs(frais, choixFrais),
      fournisseurs: demandeDesFournisseurs(choixFrais),
      choix: choixFrais,
    };
  }, [recharger]);

  return { etat, info, choix, demande, erreur, choisir, recharger, verifierAvantLancement };
}

export type FournisseursDuBoardEtat = ReturnType<typeof useFournisseursDuBoard>;
