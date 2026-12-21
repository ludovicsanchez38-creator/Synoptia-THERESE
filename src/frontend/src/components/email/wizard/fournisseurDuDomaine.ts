/**
 * 0.93 : l'adresse suffit pour reconnaître les messageries courantes. La
 * personne donne son adresse et son mot de passe ; les serveurs se règlent
 * tout seuls. Un domaine à soi (artisan, commerce) reste à régler à la main ou
 * en choisissant son hébergeur dans la liste.
 */
const DOMAINES: Record<string, string> = {
  'gmail.com': 'gmail', 'googlemail.com': 'gmail',
  'icloud.com': 'icloud', 'me.com': 'icloud', 'mac.com': 'icloud',
  'yahoo.com': 'yahoo', 'yahoo.fr': 'yahoo', 'ymail.com': 'yahoo',
  'orange.fr': 'orange', 'wanadoo.fr': 'orange',
  'free.fr': 'free',
  'sfr.fr': 'sfr', 'neuf.fr': 'sfr', 'cegetel.net': 'sfr', '9online.fr': 'sfr',
  'laposte.net': 'laposte',
  'fastmail.com': 'fastmail', 'fastmail.fm': 'fastmail',
  'zoho.com': 'zoho',
  'ik.me': 'infomaniak', 'ikmail.com': 'infomaniak',
  'outlook.com': 'outlook', 'outlook.fr': 'outlook', 'hotmail.com': 'outlook', 'hotmail.fr': 'outlook',
  'live.com': 'outlook', 'live.fr': 'outlook', 'msn.com': 'outlook',
};

const NOMS: Record<string, string> = {
  gmail: 'Gmail', icloud: 'iCloud', yahoo: 'Yahoo', orange: 'Orange', free: 'Free', sfr: 'SFR', laposte: 'La Poste',
  fastmail: 'Fastmail', zoho: 'Zoho', infomaniak: 'Infomaniak', ovh: 'OVH', outlook: 'Microsoft', protonmail: 'Proton Mail',
};

/** Le mot de passe que ces messageries attendent d'un logiciel, quand ce n'est pas l'habituel. */
const MOT_DE_PASSE_A_PART: Record<string, string> = {
  gmail: 'Gmail demande un « mot de passe d’application », pas ton mot de passe habituel. Tu le crées sur myaccount.google.com/apppasswords (validation en deux étapes activée).',
  icloud: 'iCloud demande un « mot de passe pour application », pas ton mot de passe habituel. Tu le crées sur account.apple.com, rubrique Connexion et sécurité.',
  yahoo: 'Yahoo demande un « mot de passe d’application », pas ton mot de passe habituel. Tu le crées dans la sécurité de ton compte Yahoo.',
  orange: 'Orange recommande un « mot de passe dédié » aux logiciels de messagerie. Une fois créé, il remplace ici celui de ton compte. Tu le crées sur espace-client.orange.fr/compte/securite#logiciels.',
  fastmail: 'Fastmail demande un « mot de passe d’application », pas ton mot de passe habituel.',
};

export function fournisseurDuDomaine(adresse: string): string | null {
  const domaine = /^[^@\s]+@([^@\s]+\.[^@\s]+)$/.exec(adresse.trim().toLowerCase())?.[1];
  return domaine ? DOMAINES[domaine] ?? null : null;
}

export const nomDuFournisseur = (fournisseur: string): string => NOMS[fournisseur.toLowerCase()] ?? fournisseur;

export const conseilMotDePasse = (fournisseur: string): string | null => MOT_DE_PASSE_A_PART[fournisseur.toLowerCase()] ?? null;
