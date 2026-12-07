/**
 * THÉRÈSE v2 - EmailSetupWizard - Étape 1
 *
 * Choix de la connexion email.
 */

import { motion } from 'framer-motion';
import { Inbox, Mail, Server, ShieldCheck, Zap, type LucideIcon } from '../../../lib/icones';
import type { EmailProvider } from './EmailSetupWizard';
import type { GoogleCredentials } from '../../../services/api';
import { Carte } from '../../ui/Carte';

interface ChoiceStepProps {
  onSelect: (provider: EmailProvider) => void;
  mcpCredentials: GoogleCredentials | null;
}

/**
 * Point 17 sexies (0.91) : les trois cartes partagent une seule structure
 * (pastille, picto BD dans un rond teinté, titre, phrase, trois points) et
 * alignent leur contenu en haut. Un bouton centre son contenu verticalement :
 * étirées par la grille, les cartes posaient picto et titre à trois hauteurs.
 */
interface CarteChoixDonnees {
  provider: EmailProvider;
  pastille: string;
  /** Pastille mise en avant (teintée) ou discrète. */
  pastilleMiseEnAvant: boolean;
  Picto: LucideIcon;
  titre: string;
  phrase: string;
  points: [string, string, string];
}

const CARTES: CarteChoixDonnees[] = [
  {
    provider: 'gmail',
    // US-012 : « Recommandé » retiré - ce chemin exige de créer un projet
    // Google Cloud, ce qui était l'impasse n°1 des testeurs
    pastille: 'Avancé',
    pastilleMiseEnAvant: false,
    Picto: Mail,
    titre: 'Gmail OAuth',
    phrase: 'Connexion sécurisée via Google OAuth 2.0',
    points: ['Très sécurisé (OAuth PKCE)', 'Officiel Google', 'Révocable à tout moment'],
  },
  {
    provider: 'microsoft',
    // Comme Gmail OAuth, ce chemin demande d'inscrire son application (Entra).
    // Pas de picto Microsoft ou Outlook dans la bibliothèque BD : le bac à
    // courrier (Inbox) en tient lieu.
    pastille: 'Avancé',
    pastilleMiseEnAvant: false,
    Picto: Inbox,
    titre: 'Microsoft 365 et Outlook.com',
    phrase: 'Courrier et agenda. Identifiant d’application Microsoft Entra requis.',
    points: ['Très sécurisé (OAuth PKCE)', 'Compte professionnel ou personnel', 'Jetons chiffrés localement'],
  },
  {
    provider: 'smtp',
    pastille: 'Recommandé',
    pastilleMiseEnAvant: true,
    Picto: Server,
    titre: 'SMTP / IMAP classique',
    phrase: "Gmail (mot de passe d'application), OVH, Gandi, Infomaniak...",
    points: [
      'Prêt en 2 minutes, sans projet Google Cloud',
      'Pour les fournisseurs compatibles IMAP/SMTP',
      'Mot de passe chiffré localement',
    ],
  },
];

function CarteChoix({
  carte,
  onSelect,
}: {
  carte: CarteChoixDonnees;
  onSelect: (provider: EmailProvider) => void;
}) {
  const { Picto } = carte;
  return (
    <motion.button
      type="button"
      onClick={() => onSelect(carte.provider)}
      className="relative flex h-full flex-col items-stretch justify-start rounded-md border border-border bg-surface p-6 text-left text-sm transition-colors hover:bg-surface-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <span className="absolute top-3 right-3">
        <span
          data-role="pastille"
          className={
            carte.pastilleMiseEnAvant
              ? 'rounded-sm bg-accent-tint px-2 py-1 text-sm font-medium text-accent-cyan-ink'
              : 'rounded-sm bg-surface px-2 py-1 text-sm font-medium text-text-muted'
          }
        >
          {carte.pastille}
        </span>
      </span>

      <span
        data-role="visuel"
        className="mb-4 flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-accent-tint"
      >
        <Picto className="h-6 w-6 text-accent-cyan-ink" aria-hidden="true" />
      </span>

      <h4 className="mb-2 text-base font-semibold text-text">{carte.titre}</h4>
      <p className="mb-4 text-sm text-text-muted">{carte.phrase}</p>

      <span className="block space-y-2">
        {carte.points.map((point) => (
          <span key={point} data-role="point" className="flex items-center gap-2 text-sm text-text-muted">
            <ShieldCheck className="h-4 w-4 shrink-0 text-success" />
            <span>{point}</span>
          </span>
        ))}
      </span>
    </motion.button>
  );
}

export function ChoiceStep({ onSelect, mcpCredentials }: ChoiceStepProps) {
  return (
    <motion.div
      initial={{ opacity: 0, x: 50 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: -50 }}
      className="space-y-6"
    >
      <div className="text-center space-y-2">
        <h3 className="text-lg font-semibold text-text">
          Comment veux-tu connecter ton email ?
        </h3>
        <p className="text-sm text-text-muted">
          {mcpCredentials
            ? 'Super ! J\'ai trouvé tes identifiants Google MCP'
            : 'Choisis la méthode qui te convient le mieux'}
        </p>
      </div>

      {mcpCredentials && (
        <Carte as="section" className="p-4">
          <div className="flex items-start gap-3">
            <Zap className="w-5 h-5 text-accent-cyan-ink shrink-0 mt-0.5" />
            <div className="space-y-1">
              <p className="text-sm font-medium text-text">Credentials Google détectés</p>
              <p className="text-xs text-text-muted">
                Tes identifiants OAuth du serveur MCP Google Workspace seront réutilisés.
                Tu seras redirigé directement vers la connexion !
              </p>
            </div>
          </div>
        </Carte>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {CARTES.map((carte) => (
          <CarteChoix key={carte.provider} carte={carte} onSelect={onSelect} />
        ))}
      </div>

      {/* US-012 : le chemin Gmail SANS créer de projet Google Cloud doit être
          visible - c'était l'impasse n°1 des testeurs alpha */}
      <Carte as="section" className="p-4">
        <p className="text-sm text-text-muted">
          <strong className="text-text">Gmail sans prise de tête :</strong> choisis « SMTP / IMAP
          classique », sélectionne le preset Gmail et utilise un{' '}
          <strong className="text-text">mot de passe d'application</strong> (Google →
          myaccount.google.com/apppasswords, validation en 2 étapes requise). Aucune
          configuration Google Cloud n'est nécessaire. L'option Gmail OAuth reste là pour
          ceux qui préfèrent un accès API complet (elle demande de créer ses propres
          identifiants OAuth dans Google Cloud Console).
        </p>
      </Carte>
    </motion.div>
  );
}
