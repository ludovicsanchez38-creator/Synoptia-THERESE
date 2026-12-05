/**
 * 0.90, lot 4, Q6 : la sonde Ollama du Board, pour l'écran Décision unique.
 *
 * Même règle que le Board complet de la 0.89 (BoardPanel, B-842, B-1172,
 * B-1229) : la sonde passe par le moteur (l'adresse d'Ollama réglée dans les
 * Paramètres compte) ; un modèle Ollama Cloud part chez ollama.com, le mode
 * Souverain ne le propose donc pas ; sans réponse, l'état est inconnu et
 * aucun ancien motif n'est gardé. Les modèles sont rangés du plus petit au
 * plus gros : le premier est le choix par défaut (le plus sûr pour la mémoire).
 */
import { useCallback, useEffect, useState } from 'react';

import { getOllamaStatus } from '../../services/api';
import { estModeleOllamaCloud } from '../../lib/ollamaCloud';

export interface ModeleLocal {
  name: string;
  size: number;
}

export interface OllamaDuBoard {
  /** Vrai pendant la première sonde et pendant « Vérifier Ollama ». */
  verification: boolean;
  disponible: boolean;
  /** Pourquoi le mode Souverain est indisponible, quand on le sait. */
  raison?: string;
  modeles: ModeleLocal[];
  verifier: () => void;
}

export function useOllamaDuBoard(): OllamaDuBoard {
  const [verification, setVerification] = useState(true);
  const [disponible, setDisponible] = useState(false);
  const [raison, setRaison] = useState<string | undefined>();
  const [modeles, setModeles] = useState<ModeleLocal[]>([]);

  const verifier = useCallback(() => {
    setVerification(true);
    let promesse: ReturnType<typeof getOllamaStatus>;
    try {
      promesse = getOllamaStatus();
    } catch (erreur) {
      promesse = Promise.reject(erreur);
    }
    void promesse
      .then((statut) => {
        const locaux = (statut?.models ?? [])
          .filter((m) => !estModeleOllamaCloud(m.name))
          .map((m) => ({ name: m.name, size: m.size ?? 0 }))
          .sort((a, b) => a.size - b.size);
        setDisponible(Boolean(statut?.available) && locaux.length > 0);
        setRaison(
          !statut?.available || locaux.length > 0
            ? undefined
            : (statut.models ?? []).length > 0
              ? 'Aucun modèle local installé : les modèles Ollama Cloud partent en ligne'
              : 'Aucun modèle installé dans Ollama',
        );
        setModeles(locaux);
      })
      .catch(() => {
        setDisponible(false);
        setRaison(undefined);
        setModeles([]);
      })
      .finally(() => setVerification(false));
  }, []);

  useEffect(() => {
    verifier();
  }, [verifier]);

  return { verification, disponible, raison, modeles, verifier };
}

/** « 4,7 Go » : la taille d'un modèle local, pour choisir en connaissance de cause. */
export function tailleDuModele(octets: number): string {
  if (!octets) return '';
  const go = octets / 1_073_741_824;
  return go >= 1 ? `${go.toFixed(1).replace('.', ',')} Go` : `${Math.round(octets / 1_048_576)} Mo`;
}
