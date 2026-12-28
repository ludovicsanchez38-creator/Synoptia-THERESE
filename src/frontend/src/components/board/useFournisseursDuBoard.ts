/**
 * 0.90, lot B : l'état du choix des fournisseurs du Board (clés saisies,
 * choix gardé, vérification juste avant le lancement). L'affichage est dans
 * ChoixDesFournisseurs.tsx ; voir lib/fournisseursDuBoard.ts pour les règles.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { getFournisseursDuBoard, type AdvisorRole, type FournisseursDuBoard } from '../../services/api';
import { MISTRAL_LARGE, preversionMistral } from '../../lib/catalogueModeles';
import { avantDemandeInteractive, DemandeReportee } from '../../lib/demandeInteractive';
import { formaterCout } from '../../lib/coutAffiche';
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

function prixDeLarge(info: FournisseursDuBoard, choix: ChoixDuConseiller[]) {
  const prix = info.tarif_large_usd_par_million;
  const utilise = (info.synthese === 'mistral' && info.synthese_modele === MISTRAL_LARGE)
    || choix.some(c => c.fournisseur === 'mistral' && c.modele === MISTRAL_LARGE);
  if (!prix || !utilise) return;
  const montant = (valeur: number) => formaterCout(valeur).replace('.', ',');
  return `Mistral Large 4.0 coûte ${montant(prix.entree)} en entrée et ${montant(prix.sortie)} en sortie par million de jetons.`;
}

const MODELES_ILLISIBLES = 'Impossible de vérifier les modèles du Board. Réessaie avant de lancer.';

function destinationsIncompletes(info: FournisseursDuBoard, choix: ChoixDuConseiller[]) {
  return !info.synthese || (info.synthese === 'mistral' && !info.synthese_modele)
    || choix.some(c => !c.fournisseur || (c.fournisseur === 'mistral' && !c.modele));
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
  tarifLarge?: string;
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
    if (actif) void recharger();
    // Une clé ajoutée ou retirée dans Paramètres se voit sans rouvrir l'écran.
    const surChangement = (evenement: Event) => {
      if (evenement instanceof CustomEvent && evenement.detail?.choix_mistral_fait) {
        modelesRef.current = lireLesModeles();
        setModelesMemorises(modelesRef.current);
      }
      if (actif) void recharger();
    };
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
  const verifierAvantLancement = useCallback(async (signal: AbortSignal): Promise<VerificationAvantLancement> => {
    let frais = await recharger();
    if (!frais) {
      // L’application ne peut pas exclure une préversion si le moteur ne répond pas.
      if (avantDemandeInteractive) throw new Error(MODELES_ILLISIBLES);
      const garde: Record<string, string> = {};
      for (const [role, f] of Object.entries(memoriseRef.current)) if (f) garde[role] = f;
      // Le modèle gardé ne part qu'avec son fournisseur ; le moteur tranche.
      const modeles: Record<string, string> = {};
      for (const [role, m] of Object.entries(modelesRef.current)) {
        if (m && garde[role] === m.fournisseur) modeles[role] = m.modele;
      }
      return { erreur: null, fournisseurs: garde, modeles, choix: null, tarifsInconnus: [] };
    }
    let choixFrais = choixEffectif(frais, memoriseRef.current, modelesRef.current);
    const blocage = verifier(frais, choixFrais);
    if (avantDemandeInteractive && !blocage && destinationsIncompletes(frais, choixFrais)) {
      throw new Error(MODELES_ILLISIBLES);
    }
    const concernes = choixFrais.filter(c => preversionMistral(c.fournisseur, c.modele));
    // La synthèse suit le service du fil. Un conseiller seul ne doit pas le remplacer.
    const synthese = preversionMistral(frais.synthese, frais.synthese_modele ?? null);
    const preversion = synthese ?? concernes[0]?.modele;
    if (preversion && !blocage) {
      if (!avantDemandeInteractive) throw new DemandeReportee();
      const choisi = await avantDemandeInteractive(signal, preversion);
      if (signal.aborted) throw new DemandeReportee();
      if (choisi === MISTRAL_LARGE) {
        const modeles = { ...modelesRef.current };
        for (const c of concernes) modeles[c.role] = { fournisseur: 'mistral', modele: choisi };
        modelesRef.current = modeles;
        setModelesMemorises(modeles);
        memoriserLesModeles(modeles);
        // Refaire les six destinations et le prix après l’écriture du choix.
        frais = await recharger();
        if (!frais) throw new Error(MODELES_ILLISIBLES);
        choixFrais = choixEffectif(frais, memoriseRef.current, modelesRef.current);
        if (destinationsIncompletes(frais, choixFrais)) throw new Error(MODELES_ILLISIBLES);
        if ((synthese && (frais.synthese !== 'mistral' || frais.synthese_modele !== choisi))
          || concernes.some(c => !choixFrais.some(n =>
            n.role === c.role && n.fournisseur === 'mistral' && n.modele === choisi && n.disponible))) {
          throw new Error('Mistral Large 4.0 n’a pas pu être vérifié. Vérifie tes réglages avant de réessayer.');
        }
      }
    }
    const offres = frais.disponibles;
    const tarifsInconnus = choixFrais.filter(c => {
      const offre = offres.find(d => d.fournisseur === c.fournisseur);
      const modele = offre?.modeles?.find(m => m.id === c.modele);
      return (modele?.tarif_connu ?? (c.modele === offre?.modele ? offre?.tarif_connu : null)) === false;
    }).map(c => NOMS_DES_CONSEILLERS[c.role]);
    if (frais.synthese_tarif_connu === false) {
      tarifsInconnus.push(['la synthèse', frais.synthese_modele].filter(Boolean).join(' · '));
    }
    return {
      tarifLarge: prixDeLarge(frais, choixFrais),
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
