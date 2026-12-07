/**
 * Les réglages que demande un préréglage du catalogue des connecteurs
 * (`env_required` côté moteur) : libellé lu par l'utilisateur, lien pour
 * obtenir la clé, contrôle de forme. Partagé par la fenêtre de saisie
 * (`EnvVarModal`) et la carte du catalogue (`ToolsPanel`), pour que la carte
 * dise « Adresse de ton Odoo » et non « ODOO_URL ».
 */

export interface ConfigVariable {
  prefix?: string;
  consoleUrl: string;
  label: string;
  /** Faux pour une adresse ou un nom de base : le champ s'affiche en clair.
   * Par défaut, une valeur est un secret et le champ est masqué. */
  secret?: boolean;
  placeholder?: string;
  /** Une phrase sous le champ : où trouver la valeur, ce qu'elle engage. */
  aide?: string;
  /** Message d'erreur si la valeur (sans espaces autour) n'a pas la bonne forme. */
  verifier?: (valeur: string) => string | null;
}

// Configuration de validation par variable d'environnement
export const ENV_VAR_CONFIG: Record<string, ConfigVariable> = {
  // Google Workspace
  GOOGLE_OAUTH_CLIENT_ID: {
    consoleUrl: 'https://console.cloud.google.com/apis/credentials',
    label: 'Google OAuth - ID client',
  },
  GOOGLE_OAUTH_CLIENT_SECRET: {
    consoleUrl: 'https://console.cloud.google.com/apis/credentials',
    label: 'Google OAuth - Code secret du client',
  },
  // Productivite
  NOTION_API_KEY: {
    prefix: 'secret_',
    consoleUrl: 'https://www.notion.so/my-integrations',
    label: 'Notion Integration Token',
  },
  AIRTABLE_API_KEY: {
    prefix: 'pat',
    consoleUrl: 'https://airtable.com/create/tokens',
    label: 'Airtable Personal Access Token',
  },
  TODOIST_API_KEY: {
    consoleUrl: 'https://todoist.com/app/settings/integrations/developer',
    label: 'Todoist API Key',
  },
  // Recherche
  BRAVE_API_KEY: {
    consoleUrl: 'https://brave.com/search/api/',
    label: 'Brave Search API Key',
  },
  // Marketing
  BREVO_API_KEY: {
    prefix: 'xkeysib-',
    consoleUrl: 'https://app.brevo.com/settings/keys/api',
    label: 'Brevo API Key',
  },
  // CRM
  HUBSPOT_ACCESS_TOKEN: {
    consoleUrl: 'https://developers.hubspot.com/',
    label: 'HubSpot Access Token',
  },
  // Finance
  STRIPE_API_KEY: {
    prefix: 'sk_',
    consoleUrl: 'https://dashboard.stripe.com/apikeys',
    label: 'Stripe Secret Key',
  },
  // Communication
  WHATSAPP_API_TOKEN: {
    consoleUrl: 'https://developers.facebook.com/apps/',
    label: 'WhatsApp API Token',
  },
  WHATSAPP_PHONE_NUMBER_ID: {
    consoleUrl: 'https://developers.facebook.com/apps/',
    label: 'WhatsApp Phone Number ID',
  },
  WHATSAPP_BUSINESS_ACCOUNT_ID: {
    consoleUrl: 'https://developers.facebook.com/apps/',
    label: 'WhatsApp Business Account ID',
  },
  // Recherche (Tier A)
  PERPLEXITY_API_KEY: {
    prefix: 'pplx-',
    consoleUrl: 'https://www.perplexity.ai/settings/api',
    label: 'Perplexity API Key',
  },
  // LLM (DeepSeek)
  DEEPSEEK_API_KEY: {
    prefix: 'sk-',
    consoleUrl: 'https://platform.deepseek.com/api_keys',
    label: 'DeepSeek API Key',
  },
  SYNTHETIC_API_KEY: {
    consoleUrl: 'https://synthetic.new/',
    label: 'Clé API Synthetic',
  },
  // CRM (Tier A)
  PIPEDRIVE_API_TOKEN: {
    consoleUrl: 'https://app.pipedrive.com/settings/personal/api',
    label: 'Pipedrive API Token',
  },
  // Productivite (Tier A)
  TRELLO_API_KEY: {
    consoleUrl: 'https://trello.com/power-ups/admin',
    label: 'Trello API Key',
  },
  TRELLO_TOKEN: {
    consoleUrl: 'https://trello.com/power-ups/admin',
    label: 'Trello Token',
  },
  // Avance
  SLACK_BOT_TOKEN: {
    prefix: 'xoxb-',
    consoleUrl: 'https://api.slack.com/apps',
    label: 'Slack Bot Token',
  },
  // ERP (0.91, point 17 quater : serveur `mcp-server-odoo`, Hydro Group).
  // Pas de lien « Obtenir une clé » : la clé se crée dans l'Odoo du client,
  // dont l'adresse varie.
  ODOO_URL: {
    consoleUrl: '',
    label: 'Adresse de ton Odoo',
    secret: false,
    placeholder: 'https://monentreprise.odoo.com',
    aide: "L'adresse que tu tapes dans ton navigateur pour ouvrir Odoo.",
    verifier: (valeur) => /^https?:\/\/\S+$/i.test(valeur)
      ? null
      : 'Commence par https:// (ou http:// pour un Odoo installé chez toi)',
  },
  ODOO_DB: {
    consoleUrl: '',
    label: 'Nom de la base',
    secret: false,
    placeholder: 'monentreprise',
    aide: 'Le nom de la base de données Odoo ; ton administrateur Odoo peut te le donner.',
  },
  // Lot odoo3 : sans le module « MCP Server », le serveur demande aussi le
  // login (README 0.9.0 : « ODOO_USER is required even when using an API key »).
  ODOO_USER: {
    consoleUrl: '',
    label: 'Identifiant de connexion Odoo',
    secret: false,
    placeholder: 'prenom.nom',
    aide: "L'identifiant que l'utilisateur de la clé tape pour se connecter à Odoo.",
  },
  ODOO_API_KEY: {
    consoleUrl: '',
    label: 'Clé API Odoo',
    // Chemin du README de mcp-server-odoo (Settings > Users & Companies >
    // Users, onglet « API Keys ») ; aucun libellé français d'Odoo inventé.
    aide: "À créer dans Odoo, sur la fiche de l'utilisateur (réglages d'Odoo, utilisateurs), onglet des clés API ; sur Odoo 20, donne-lui la portée « rpc ». THÉRÈSE aura les mêmes droits que cet utilisateur.",
  },
};

/** Le libellé d'un réglage pour l'utilisateur, ou son nom technique s'il n'est pas connu. */
export function libelleVariable(nom: string): string {
  return ENV_VAR_CONFIG[nom]?.label ?? nom;
}

/** L'erreur de forme d'une valeur saisie, ou null si elle convient (ou est vide). */
export function erreurVariable(nom: string, valeur: string): string | null {
  if (!valeur) return null;
  const config = ENV_VAR_CONFIG[nom];
  if (config?.prefix && !valeur.trim().startsWith(config.prefix)) {
    return `Doit commencer par "${config.prefix}"`;
  }
  return config?.verifier?.(valeur.trim()) ?? null;
}

// 0.91 : variables saisies à l'ajout manuel d'un connecteur. Mêmes règles
// que le moteur (`schemas_mcp.verifier_noms_de_variables`) : PATH et les
// chargeurs de bibliothèques choisiraient le programme réellement lancé.
const VARIABLES_RESERVEES = new Set([
  'PATH', 'LD_PRELOAD', 'LD_LIBRARY_PATH', 'LD_AUDIT',
  'DYLD_INSERT_LIBRARIES', 'DYLD_LIBRARY_PATH', 'DYLD_FRAMEWORK_PATH',
  // 0.91 (persona Bruno, D2) : code chargé au démarrage ou paquet pris ailleurs.
  'NODE_OPTIONS', 'NODE_PATH', 'PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP',
  'UV_INDEX', 'UV_INDEX_URL', 'UV_EXTRA_INDEX_URL', 'UV_DEFAULT_INDEX',
  'PIP_INDEX_URL', 'PIP_EXTRA_INDEX_URL', 'NPM_CONFIG_REGISTRY',
]);
const NOM_DE_VARIABLE = /^[A-Za-z_][A-Za-z0-9_]*$/;

export interface VariableSaisie {
  nom: string;
  valeur: string;
}

/** La première erreur des lignes saisies, ou null. Une ligne vide est ignorée. */
export function erreurDesVariables(lignes: VariableSaisie[]): string | null {
  const vus = new Set<string>();
  for (const [index, ligne] of lignes.entries()) {
    const nom = ligne.nom.trim();
    if (!nom && !ligne.valeur.trim()) continue;
    if (!nom) return `Donne un nom à la variable ${index + 1}.`;
    if (!NOM_DE_VARIABLE.test(nom)) {
      return `« ${nom} » n’est pas un nom de variable : lettres, chiffres et _ seulement, sans commencer par un chiffre.`;
    }
    if (VARIABLES_RESERVEES.has(nom.toUpperCase())) {
      return `La variable ${nom} est réservée : THÉRÈSE la fixe elle-même.`;
    }
    if (vus.has(nom.toUpperCase())) return `La variable ${nom} est saisie deux fois.`;
    vus.add(nom.toUpperCase());
  }
  return null;
}

/** Les lignes remplies, sans les espaces d'un copier-coller. */
export function variablesAEnvoyer(lignes: VariableSaisie[]): Record<string, string> {
  return Object.fromEntries(
    lignes
      .filter((ligne) => ligne.nom.trim())
      .map((ligne) => [ligne.nom.trim(), ligne.valeur.trim()]),
  );
}
