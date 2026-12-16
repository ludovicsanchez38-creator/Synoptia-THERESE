/**
 * 0.90, lot B : l'état du choix des fournisseurs du Board (clés saisies,
 * choix gardé, vérification juste avant le lancement). L'affichage est dans
 * ChoixDesFournisseurs.tsx ; voir lib/fournisseursDuBoard.ts pour les règles.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { getFournisseursDuBoard, type AdvisorRole, type FournisseursDuBoard } from '../../services/api';
import {
  NOMS_DES_CONSEILLERS,
  choixEffectif,
  demandeDesFournisseurs,
  demandeDesModeles,
  erreurDesFournisseurs,
  lireLeChoix,
  lireLeCouple,
  lireLesModeles,
  memoriserLeChoix,
  memoriserLesModeles,
  type ChoixDuConseiller,
  type ChoixMemorise,
  type ModelesMemorises,
} from '../../lib/fournisseursDuBoard';

export const REFUS_CHATGPT = 'L’abonnement ChatGPT est réservé au chat, choisis un service avec clé ou Ollama comme service principal pour utiliser le Board.';

function verifier(info: FournisseursDuBoard, choix: ChoixDuConseiller[]) {
  return info.synthese === 'chatgpt' ? REFUS_CHATGPT : erreurDesFournisseurs(info, choix);
}

export type EtatDesFournisseurs = 'chargement' | 'pret' | 'echec';

export interface VerificationAvantLancement {
  erreur: string | null;
  /** Ce qui part au moteur ; le choix gardé seul si les clés n'ont pu être lues. */
  fournisseurs: Record<string, string>;
  /** 0.91 : le modèle choisi à la main par conseiller (la tête de liste n'y est pas). */
  modeles: Record<string, string>;
  choix: ChoixDuConseiller[] | null;
  tarifsInconnus: string[];
  synthese?: { fournisseur: string; modele?: string | null; locale?: boolean | null };
}

export function useFournisseursDuBoard(actif: boolean) {
  const [etat, setEtat] = useState<EtatDesFournisseurs>('chargement');
  const [info, setInfo] = useState<FournisseursDuBoard | null>(null);
  const [memorise, setMemorise] = useState<ChoixMemorise>(() => lireLeChoix());
  const [modelesMemorises, setModelesMemorises] = useState<ModelesMemorises>(() => lireLesModeles());
  // Tenus à jour par `choisir` (jamais écrits pendant le rendu).
  const memoriseRef = useRef(memorise);
  const modelesRef = useRef(modelesMemorises);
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

  /** `valeur` : un fournisseur seul (sa tête de liste) ou « fournisseur|modèle ». */
  const choisir = useCallback((role: AdvisorRole, valeur: string) => {
    const { fournisseur, modele } = lireLeCouple(valeur);
    const suivant = { ...memoriseRef.current, [role]: fournisseur };
    memoriseRef.current = suivant;
    setMemorise(suivant);
    memoriserLeChoix(suivant);
    const modeles: ModelesMemorises = { ...modelesRef.current };
    if (modele) modeles[role] = { fournisseur, modele };
    else delete modeles[role];
    modelesRef.current = modeles;
    setModelesMemorises(modeles);
    memoriserLesModeles(modeles);
  }, []);

  const choix = useMemo(
    () => (info ? choixEffectif(info, memorise, modelesMemorises) : null),
    [info, memorise, modelesMemorises],
  );

  /** Ce qui part au moteur maintenant : ce que l'écran montre, ou le choix gardé. */
  const demande = useMemo((): Record<string, string> => {
    if (choix) return demandeDesFournisseurs(choix);
    const garde: Record<string, string> = {};
    for (const [role, f] of Object.entries(memorise)) if (f) garde[role] = f;
    return garde;
  }, [choix, memorise]);

  /** Ce qui empêche de lancer selon ce que l'écran montre ; null si rien. */
  const erreur = useMemo(() => (info && choix ? verifier(info, choix) : null), [info, choix]);

  /** Relit les clés juste avant de lancer : une clé retirée entre-temps se dit ici. */
  const verifierAvantLancement = useCallback(async (): Promise<VerificationAvantLancement> => {
    const frais = await recharger();
    if (!frais) {
      const garde: Record<string, string> = {};
      for (const [role, f] of Object.entries(memoriseRef.current)) if (f) garde[role] = f;
      // Le modèle gardé ne part qu'avec son fournisseur ; le moteur tranche.
      const modeles: Record<string, string> = {};
      for (const [role, m] of Object.entries(modelesRef.current)) {
        if (m && garde[role] === m.fournisseur) modeles[role] = m.modele;
      }
      return { erreur: null, fournisseurs: garde, modeles, choix: null, tarifsInconnus: [] };
    }
    const choixFrais = choixEffectif(frais, memoriseRef.current, modelesRef.current);
    const tarifsInconnus = choixFrais.filter(c => {
      const offre = frais.disponibles.find(d => d.fournisseur === c.fournisseur);
      const modele = offre?.modeles?.find(m => m.id === c.modele);
      return (modele?.tarif_connu ?? (c.modele === offre?.modele ? offre?.tarif_connu : null)) === false;
    }).map(c => NOMS_DES_CONSEILLERS[c.role]);
    if (frais.synthese_tarif_connu === false) {
      tarifsInconnus.push(['la synthèse', frais.synthese_modele].filter(Boolean).join(' · '));
    }
    return {
      tarifsInconnus,
      synthese: frais.synthese ? {
        fournisseur: frais.synthese, modele: frais.synthese_modele, locale: frais.synthese_locale,
      } : undefined,
      erreur: verifier(frais, choixFrais),
      fournisseurs: demandeDesFournisseurs(choixFrais),
      modeles: demandeDesModeles(choixFrais),
      choix: choixFrais,
    };
  }, [recharger]);

  return { etat, info, choix, demande, erreur, choisir, recharger, verifierAvantLancement };
}

export type FournisseursDuBoardEtat = ReturnType<typeof useFournisseursDuBoard>;
