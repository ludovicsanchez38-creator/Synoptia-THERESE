/**
 * 0.90, lot B : le Board choisit ses fournisseurs parmi les clés saisies.
 *
 * Promesse de l'annonce du 05/12 : le Board marche dès une seule clé. Le
 * moteur propose un fournisseur par conseiller (0.91 : le service principal
 * pour les cinq quand sa clé est saisie ; sinon le sien s'il a sa clé, ou un
 * fournisseur disponible) ; l'écran le montre AVANT le lancement, la
 * personne peut le changer, et son choix est gardé pour la fois suivante.
 *
 * Seul un choix fait à la main est mémorisé : les propositions du moteur
 * suivent les clés saisies. Un choix mémorisé dont la clé a disparu n'est
 * jamais remplacé en silence : l'écran le signale et le lancement attend un
 * autre choix (le moteur refuse de son côté, en nommant le fournisseur).
 */
import type { AdvisorRole, FournisseursDuBoard } from '../services/api';
import { libelleDuFournisseur } from './libellesFournisseurs';

export const CLE_DU_CHOIX = 'therese:board-fournisseurs';

export const ORDRE_DES_CONSEILLERS: AdvisorRole[] = [
  'analyst', 'strategist', 'devil', 'pragmatic', 'visionary',
];

export const NOMS_DES_CONSEILLERS: Record<AdvisorRole, string> = {
  analyst: "L'Analyste",
  strategist: 'Le Stratège',
  devil: "L'Avocat du Diable",
  pragmatic: 'Le Pragmatique',
  visionary: 'Le Visionnaire',
};

export const AUCUNE_CLE =
  'Aucune clé d’IA n’est saisie : le Board en mode Cloud en demande au moins une. Ajoute-la dans Paramètres > Service d’IA, ou passe en mode Souverain.';

export type ChoixMemorise = Partial<Record<AdvisorRole, string>>;

export interface ChoixDuConseiller {
  role: AdvisorRole;
  fournisseur: string | null;
  modele: string | null;
  /** Faux quand la clé du fournisseur choisi n'est plus saisie. */
  disponible: boolean;
}

export function lireLeChoix(): ChoixMemorise {
  try {
    const brut = localStorage.getItem(CLE_DU_CHOIX);
    const lu: unknown = brut ? JSON.parse(brut) : {};
    if (!lu || typeof lu !== 'object') return {};
    const choix: ChoixMemorise = {};
    for (const role of ORDRE_DES_CONSEILLERS) {
      const valeur = (lu as Record<string, unknown>)[role];
      if (typeof valeur === 'string' && valeur) choix[role] = valeur;
    }
    return choix;
  } catch {
    return {};
  }
}

export function memoriserLeChoix(choix: ChoixMemorise): void {
  try {
    localStorage.setItem(CLE_DU_CHOIX, JSON.stringify(choix));
  } catch {
    // Stockage plein ou refusé : le choix vaut pour cette fois.
  }
}

/** Le fournisseur de chaque conseiller : le choix gardé, sinon la proposition du moteur. */
export function choixEffectif(info: FournisseursDuBoard, memorise: ChoixMemorise): ChoixDuConseiller[] {
  const modeles = new Map(info.disponibles.map((d) => [d.fournisseur, d.modele]));
  return ORDRE_DES_CONSEILLERS.map((role) => {
    const fournisseur = memorise[role] ?? info.par_defaut[role] ?? null;
    return {
      role,
      fournisseur,
      modele: fournisseur ? (modeles.get(fournisseur) ?? null) : null,
      disponible: fournisseur !== null && modeles.has(fournisseur),
    };
  });
}

/** Ce qui part au moteur : le fournisseur de chaque conseiller. */
export function demandeDesFournisseurs(choix: ChoixDuConseiller[]): Record<string, string> {
  const demande: Record<string, string> = {};
  for (const c of choix) if (c.fournisseur) demande[c.role] = c.fournisseur;
  return demande;
}

/** Ce qui empêche de lancer, en une phrase ; null si rien. */
export function erreurDesFournisseurs(info: FournisseursDuBoard, choix: ChoixDuConseiller[]): string | null {
  if (info.disponibles.length === 0) return AUCUNE_CLE;
  const manques = new Map<string, string[]>();
  for (const c of choix) {
    if (c.disponible || !c.fournisseur) continue;
    manques.set(c.fournisseur, [...(manques.get(c.fournisseur) ?? []), NOMS_DES_CONSEILLERS[c.role]]);
  }
  if (manques.size === 0) return null;
  const parties = [...manques].map(([f, noms]) => `${libelleDuFournisseur(f)} (${noms.join(', ')})`);
  const debut = parties.length === 1
    ? `La clé ${parties[0]} n’est plus saisie`
    : `Les clés ${parties.slice(0, -1).join(', ')} et ${parties[parties.length - 1]} ne sont plus saisies`;
  return `${debut}. Choisis un autre fournisseur pour ce conseiller, ou ajoute la clé dans Paramètres > Service d’IA.`;
}

/** « Mistral · mistral-large-3 » : le fournisseur et le modèle qu'il recevra. */
export function libelleDuChoix(fournisseur: string, modele: string | null): string {
  return modele ? `${libelleDuFournisseur(fournisseur)} · ${modele}` : libelleDuFournisseur(fournisseur);
}
