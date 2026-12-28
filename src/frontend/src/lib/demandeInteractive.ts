/**
 * Seule la fenêtre de l'application peut demander un choix. Les appels
 * programmés du moteur ne dépendent jamais de cette vérification.
 */
type Verification = (signal?: AbortSignal) => Promise<void>;
export let avantDemandeInteractive: Verification | undefined;

export function installerVerification(verifier: Verification) {
  avantDemandeInteractive = verifier;
  return () => {
    if (avantDemandeInteractive === verifier) avantDemandeInteractive = undefined;
  };
}
