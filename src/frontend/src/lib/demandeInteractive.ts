/**
 * Seule la fenêtre de l'application peut demander un choix. Les appels
 * programmés du moteur ne dépendent jamais de cette vérification.
 */
export class DemandeReportee extends Error {
  constructor() {
    super('Aucune demande envoyée. Tu peux reprendre après avoir choisi ton modèle.');
  }
}

// Une mission peut désigner explicitement une autre préversion que le fil.
// Le résultat porte le modèle retenu quand la personne vient de choisir.
type Verification = (signal?: AbortSignal, preversionExplicite?: string) => Promise<string | undefined>;
export let avantDemandeInteractive: Verification | undefined;

export function installerVerification(verifier: Verification) {
  avantDemandeInteractive = verifier;
  return () => {
    if (avantDemandeInteractive === verifier) avantDemandeInteractive = undefined;
  };
}
