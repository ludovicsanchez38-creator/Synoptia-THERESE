import catalogue from '../../../backend/app/data/moteurs_image.json';

// Les identifiants des accords restent stables quand le catalogue change.
export const moteursImage = catalogue;
type Identifiant = keyof typeof catalogue;

export function nomCourtImage(id: Identifiant): string {
  const moteur = catalogue[id];
  return 'court' in moteur ? moteur.court : moteur.nom;
}

/** Nom affiché d'un fournisseur d'images (Accueil, panneau de saisie). */
export function libelleFournisseurImage(provider: string): string {
  return catalogue[provider as Identifiant]?.nom ?? provider;
}
