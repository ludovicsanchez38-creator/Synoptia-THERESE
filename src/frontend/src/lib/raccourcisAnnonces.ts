/**
 * Raccourcis clavier annoncés à l'utilisateur : une seule table pour la
 * fenêtre des raccourcis (⌘/) et la liste de Paramètres > Accessibilité.
 *
 * B-1376 (persona Hugo, cycle 13) : les deux listes divergeaient (⌘M
 * « Mémoire » d'un côté, « Contacts » de l'autre et à l'écran) et aucune ne
 * disait que la plupart des raccourcis sont ignorés dans un champ de saisie.
 */

export interface Raccourci {
  keys: string;
  description: string;
  /** B-1376 : actif aussi quand le curseur est dans un champ de saisie. Le
   *  gestionnaire ignore les autres dans un champ (une frappe ne doit pas
   *  changer d'écran) ; la fenêtre et Paramètres le disent. */
  pendantLaSaisie?: true;
}

export interface ShortcutGroup {
  title: string;
  shortcuts: Raccourci[];
}

export const TOUCHES_DICTEE_CHAT = 'Ctrl + Maj + F8';
export const TOUCHES_DICTEE_CHAT_ARIA = 'Control+Shift+F8';

/** Exporté pour que le test de véracité puisse confronter chaque raccourci
 *  annoncé au gestionnaire de clavier. Une fiche d'aide qui ment est pire que
 *  pas de fiche : l'utilisateur essaie, rien ne se passe, il conclut que
 *  l'application est cassée. */
export const SHORTCUT_GROUPS: ShortcutGroup[] = [
  {
    title: 'Chat',
    shortcuts: [
      { keys: '↵', description: 'Envoyer le message' },
      { keys: '⇧ + ↵', description: 'Nouvelle ligne' },
      { keys: '⌘ + N', description: 'Nouvelle conversation', pendantLaSaisie: true },
      { keys: TOUCHES_DICTEE_CHAT, description: 'Démarrer ou arrêter la dictée locale dans le chat' },
    ],
  },
  {
    title: 'Navigation',
    shortcuts: [
      // B-1375 : le même nom que le dialogue qu'il ouvre.
      { keys: '⌘ + K', description: 'Rechercher une commande, une capacité ou une donnée', pendantLaSaisie: true },
      { keys: '⌘ + /', description: 'Raccourcis clavier', pendantLaSaisie: true },
      { keys: '⌘ + B', description: 'Liste des conversations' },
      // Q3 des personas (05/12) : comme ⌘⇧S dans Codex.
      { keys: '⌘ + ⇧ + S', description: 'Replier ou déplier la barre latérale' },
      { keys: '⌘ + M', description: 'Contacts' },
      { keys: '⌘ + ,', description: 'Paramètres', pendantLaSaisie: true },
      { keys: 'Échap', description: 'Fermer le panneau actif' },
    ],
  },
  {
    title: 'Fonctions principales',
    shortcuts: [
      { keys: '⌘ + D', description: 'Décision', pendantLaSaisie: true },
      // 0.90 : le nom du bouton ; Gmail, Outlook ou IMAP, c'est la même vue.
      { keys: '⌘ + E', description: 'Mail' },
      { keys: '⌘ + T', description: 'Tâches (Kanban)' },
      { keys: '⌘ + I', description: 'Devis et factures' },
      { keys: '⌘ + P', description: 'Pipeline' },
      // Personas 0.90 (Romain, 05/12) : l'Agenda est une vue, pas un outil ;
      // il était rangé dans « Outils ».
      { keys: '⌘ + ⇧ + C', description: 'Agenda' },
    ],
  },
  {
    title: 'Outils',
    shortcuts: [
      { keys: '⌘ + ⇧ + A', description: 'Améliorer THÉRÈSE' },
      // P-095 : nommer par ce que fait le raccourci, pas par le prénom interne de l'agent.
      { keys: '⌘ + ⇧ + K', description: 'Écrire à l’agent de l’Atelier', pendantLaSaisie: true },
      { keys: '⌘ + ⇧ + F', description: 'Rechercher dans les Contacts' },
      { keys: '⌘ + ⇧ + D', description: 'Mode démonstration' },
    ],
  },
  {
    // 0.90 : les cinq boutons du haut à droite, dans leur ordre. Le même
    // raccourci rouvre ou referme la vue dans le volet.
    title: 'Volet de droite',
    shortcuts: [
      { keys: '⌘ + 1', description: 'Mail dans le volet' },
      { keys: '⌘ + 2', description: 'Agenda dans le volet' },
      { keys: '⌘ + 3', description: 'Clients dans le volet' },
      { keys: '⌘ + 4', description: 'Décision dans le volet' },
      { keys: '⌘ + 5', description: 'Fichiers dans le volet' },
      // Q3 des personas (05/12) : le bouton Agrandir l'annonce aussi.
      { keys: '⌘ + ⇧ + ↵', description: 'Agrandir ou réduire le volet' },
    ],
  },
  {
    title: 'Fichiers',
    shortcuts: [
      // Entrée 6 : ce groupe était déclaré VIDE, et le raccourci qu'il aurait
      // dû annoncer n'était branché nulle part. Les deux se répondaient.
      { keys: '⌘ + O', description: 'Ouvrir les Fichiers' },
    ],
  },
];

const tousLesRaccourcis = SHORTCUT_GROUPS.flatMap((g) => g.shortcuts);

/** Les raccourcis qui marchent aussi pendant la saisie, dans l'ordre de la fiche. */
export const RACCOURCIS_PENDANT_LA_SAISIE: string[] = tousLesRaccourcis
  .filter((s) => s.pendantLaSaisie)
  .map((s) => s.keys);

/** Le nom d'un raccourci tel que la fiche l'annonce. */
export function descriptionDuRaccourci(keys: string): string {
  const trouve = tousLesRaccourcis.find((s) => s.keys === keys);
  if (!trouve) throw new Error(`Raccourci non annoncé : ${keys}`);
  return trouve.description;
}
