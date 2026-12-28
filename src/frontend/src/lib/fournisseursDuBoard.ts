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
 *
 * 0.91, point 17 quindecies (Ludo, TG 24959) : un couple fournisseur et
 * modèle par conseiller, par exemple cinq modèles chez Synthetic. Le même
 * menu propose chaque modèle de chaque fournisseur. Le modèle choisi est
 * gardé à part (`CLE_DES_MODELES`), avec son fournisseur : les choix de
 * fournisseur déjà enregistrés se relisent tels quels, sur la tête de liste.
 * Un modèle gardé que la liste ne propose plus (les modèles tournants de
 * Synthetic vont et viennent) retombe sur la tête de liste, et l'écran le dit
 * (suite du 07/12, carte val-2026-12-07-14). Le choix reste gardé : s'il
 * revient dans la liste, il revient au conseiller.
 */
import type { AdvisorRole, FournisseursDuBoard } from '../services/api';
import { MISTRAL_LARGE, preversionMistral } from './catalogueModeles';
import { libelleDuFournisseur } from './libellesFournisseurs';

export const CLE_DU_CHOIX = 'therese:board-fournisseurs';
/** 0.91 : rôle -> { fournisseur, modele } choisi à la main (hors tête de liste). */
export const CLE_DES_MODELES = 'therese:board-modeles';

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
export type ModelesMemorises = Partial<Record<AdvisorRole, { fournisseur: string; modele: string }>>;

export interface ChoixDuConseiller {
  role: AdvisorRole;
  fournisseur: string | null;
  /** Le modèle qu'il recevra : celui choisi, sinon la tête de liste. */
  modele: string | null;
  /** Son nom lisible, quand le moteur le donne. */
  nomDuModele?: string | null;
  /** Le modèle choisi à la main ; null = la tête de liste. */
  modeleChoisi?: string | null;
  /** Faux quand la clé du fournisseur choisi n'est plus saisie. */
  disponible: boolean;
  /** Le modèle gardé que la liste ne propose plus : le conseiller reçoit la tête de liste. */
  modeleRetombe?: string | null;
}

/** La valeur d'une option du menu : le fournisseur seul pour sa tête de liste. */
export function valeurDuCouple(fournisseur: string, modele: string | null, tete: string | null): string {
  return modele && modele !== tete ? `${fournisseur}|${modele}` : fournisseur;
}

/** L'inverse de valeurDuCouple : le nom d'un fournisseur ne contient jamais « | ». */
export function lireLeCouple(valeur: string): { fournisseur: string; modele: string | null } {
  const coupure = valeur.indexOf('|');
  if (coupure < 0) return { fournisseur: valeur, modele: null };
  return { fournisseur: valeur.slice(0, coupure), modele: valeur.slice(coupure + 1) || null };
}

/** Les modèles d'un fournisseur disponible, tête de liste d'abord. */
export function modelesDuFournisseur(
  info: FournisseursDuBoard,
  fournisseur: string,
): Array<{ id: string; nom: string }> {
  const d = info.disponibles.find((x) => x.fournisseur === fournisseur);
  if (!d) return [];
  if (d.modeles && d.modeles.length > 0) return d.modeles;
  return d.modele ? [{ id: d.modele, nom: d.modele }] : [];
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

export function lireLesModeles(): ModelesMemorises {
  try {
    const brut = localStorage.getItem(CLE_DES_MODELES);
    const lu: unknown = brut ? JSON.parse(brut) : {};
    if (!lu || typeof lu !== 'object') return {};
    const modeles: ModelesMemorises = {};
    for (const role of ORDRE_DES_CONSEILLERS) {
      const valeur = (lu as Record<string, unknown>)[role] as Record<string, unknown> | undefined;
      if (valeur && typeof valeur.fournisseur === 'string' && typeof valeur.modele === 'string'
        && valeur.fournisseur && valeur.modele) {
        // L’ancien identifiant de Large ne doit jamais retomber sur Flash.
        const modele = valeur.fournisseur === 'mistral' && valeur.modele === 'mistral-large-4'
          ? 'mistral-large-4-0' : valeur.modele;
        modeles[role] = { fournisseur: valeur.fournisseur, modele };
      }
    }
    return modeles;
  } catch {
    return {};
  }
}

export function memoriserLesModeles(modeles: ModelesMemorises): void {
  try {
    localStorage.setItem(CLE_DES_MODELES, JSON.stringify(modeles));
  } catch {
    // Stockage plein ou refusé : le choix vaut pour cette fois.
  }
}

/** Le service principal vient de passer de la préversion à Large, y compris au
 * démarrage. Les places sans fournisseur choisi suivent ce service. Garder
 * les choix explicites des autres modèles et ne figer aucun fournisseur. */
export function suivrePassageALarge(): void {
  const fournisseurs = lireLeChoix();
  const modeles = lireLesModeles();
  for (const role of ORDRE_DES_CONSEILLERS) {
    if ((fournisseurs[role] ?? 'mistral') !== 'mistral') continue;
    const garde = modeles[role];
    if (!garde || preversionMistral(garde.fournisseur, garde.modele)) {
      modeles[role] = { fournisseur: 'mistral', modele: MISTRAL_LARGE };
    }
  }
  memoriserLesModeles(modeles);
}

/** Le fournisseur et le modèle de chaque conseiller : le choix gardé, sinon la proposition du moteur. */
export function choixEffectif(
  info: FournisseursDuBoard,
  memorise: ChoixMemorise,
  modelesMemorises: ModelesMemorises = {},
): ChoixDuConseiller[] {
  const tetes = new Map(info.disponibles.map((d) => [d.fournisseur, d.modele]));
  return ORDRE_DES_CONSEILLERS.map((role) => {
    const fournisseur = memorise[role] ?? info.par_defaut[role] ?? null;
    const tete = fournisseur ? (tetes.get(fournisseur) ?? null) : null;
    const garde = modelesMemorises[role];
    // Un modèle gardé ne suit que son fournisseur.
    const voulu = garde && fournisseur && garde.fournisseur === fournisseur && garde.modele !== tete
      ? garde.modele
      : null;
    const liste = fournisseur ? modelesDuFournisseur(info, fournisseur) : [];
    const disponible = fournisseur !== null && tetes.has(fournisseur);
    // Clé absente : c'est elle qui se dit, le modèle gardé reste affiché.
    const retombe = voulu !== null && disponible && !liste.some((m) => m.id === voulu);
    const modeleChoisi = retombe ? null : voulu;
    const modele = modeleChoisi ?? tete;
    return {
      role,
      fournisseur,
      modele,
      nomDuModele: liste.find((m) => m.id === modele)?.nom ?? null,
      modeleChoisi,
      disponible,
      modeleRetombe: retombe ? voulu : null,
    };
  });
}

/** Ce qui part au moteur : le fournisseur de chaque conseiller. */
export function demandeDesFournisseurs(choix: ChoixDuConseiller[]): Record<string, string> {
  const demande: Record<string, string> = {};
  for (const c of choix) if (c.fournisseur) demande[c.role] = c.fournisseur;
  return demande;
}

/** Ce qui part au moteur : le modèle choisi à la main (la tête de liste n'est pas envoyée). */
export function demandeDesModeles(choix: ChoixDuConseiller[]): Record<string, string> {
  const demande: Record<string, string> = {};
  for (const c of choix) if (c.fournisseur && c.modeleChoisi) demande[c.role] = c.modeleChoisi;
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

/** « X n’est plus proposé par Synthetic : L'Analyste reçoit Synthetic Large. » */
export function phraseDuModeleRetombe(c: ChoixDuConseiller): string {
  const recu = c.nomDuModele ?? c.modele ?? 'le modèle par défaut';
  return `${c.modeleRetombe} n’est plus proposé par ${libelleDuFournisseur(c.fournisseur ?? '')} : ${NOMS_DES_CONSEILLERS[c.role]} reçoit ${recu}.`;
}

/** « Mistral · mistral-large-3 » : le fournisseur et le modèle qu'il recevra. */
export function libelleDuChoix(fournisseur: string, modele: string | null): string {
  return modele ? `${libelleDuFournisseur(fournisseur)} · ${modele}` : libelleDuFournisseur(fournisseur);
}
