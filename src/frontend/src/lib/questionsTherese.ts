/**
 * 17 octies (0.91) : questions de Thérèse cliquables, « comme dans Claude ».
 *
 * Quand le modèle a besoin de précisions, le prompt système lui demande de
 * les poser dans un bloc ```questions contenant du JSON :
 *
 *   {"questions": [{"intitule": "Quel format ?", "choix": ["Word", "Excel"],
 *                   "multiple": false, "libre": true}]}
 *
 * (un tableau nu est aussi accepté). L'interface en fait une carte à boutons.
 * Pourquoi un bloc et pas un outil : il passe dans les tours sans outils
 * (reprise après recherche, `tools=None`), chez les modèles locaux qui
 * n'appellent pas d'outils, et il est gardé tel quel dans l'historique, donc
 * la carte se redessine au rechargement sans rien stocker de plus.
 *
 * Règle de prudence : si la lecture échoue, y compris après la reprise
 * ciblée de j-tour-102, le message s'affiche comme avant. Une liste
 * vide (0.91, Karim avec Kimi K3.1 Pro) retire le bloc sans carte : il ne
 * s'affiche plus en JSON brut.
 */

export interface QuestionTherese {
  intitule: string;
  choix: string[];
  /** Plusieurs choix possibles (cases) plutôt qu'un seul (boutons). */
  multiple: boolean;
  /** Champ de réponse libre sous les choix. */
  libre: boolean;
}

export interface ReponseQuestion {
  choix: string[];
  libre: string;
}

export interface QuestionsExtraites {
  /** Le message sans le bloc, à afficher en Markdown. */
  texte: string;
  questions: QuestionTherese[];
}

const BLOC_QUESTIONS = /```questions[^\S\n]*\n([\s\S]*?)\n?```[^\S\n]*/;
// j-lite-107 : Synthetic termine parfois le bilan des fichiers par une carte
// sous la balise json. Ne pas convertir les exemples de code du reste du fil.
const FIN_BILAN = /(?:^|\n)[*+-] [^\r\n]*\[[^[\]\r\n]+\.[a-zA-Z0-9]{1,10}\]$/;
const JSON_FINAL = /\n```json[ \t]*\r?\n([^`]*)```\s*$/;
const MAX_QUESTIONS = 7;
const MAX_CHOIX = 12;
const MAX_LONGUEUR = 300;
// j-tour-102 : Mistral ferme parfois le dernier choix par "}]} au lieu de "]}.
// Limiter la reprise à une seule accolade hors des libellés, comme à l'export.
const ACCOLADE_EN_TROP = /("choix"\s*:\s*\[\s*"(?:[^"\\]|\\.)*"(?:\s*,\s*"(?:[^"\\]|\\.)*")*\s*)\}(?=\s*\]\s*\})/u;

function lireQuestion(brute: unknown): QuestionTherese | null {
  if (!brute || typeof brute !== 'object') return null;
  const objet = brute as Record<string, unknown>;
  const intitule = typeof objet.intitule === 'string' ? objet.intitule.trim() : '';
  if (!intitule || intitule.length > MAX_LONGUEUR) return null;
  const choix: string[] = [];
  if (Array.isArray(objet.choix)) {
    for (const c of objet.choix) {
      if (typeof c !== 'string') continue;
      const propre = c.trim();
      if (propre && propre.length <= MAX_LONGUEUR && !choix.includes(propre)) choix.push(propre);
      if (choix.length >= MAX_CHOIX) break;
    }
  }
  // Sans choix, le champ libre est la seule façon de répondre : il reste.
  const libre = choix.length === 0 ? true : objet.libre !== false;
  return { intitule, choix, multiple: objet.multiple === true && choix.length > 0, libre };
}

export function extraireQuestions(contenu: string): QuestionsExtraites | null {
  if (!contenu || !contenu.includes('```')) return null;
  const explicite = BLOC_QUESTIONS.exec(contenu);
  const trouve = explicite ?? JSON_FINAL.exec(contenu);
  if (!trouve) return null;
  if (!explicite && (contenu.indexOf('```') !== trouve.index + 1
    || !FIN_BILAN.test(contenu.slice(0, trouve.index).trimEnd()))) return null;
  let donnees: unknown;
  let correction: 'virgule' | 'accolade' | null = null;
  try {
    donnees = JSON.parse(trouve[1]);
  } catch {
    if (!explicite) return null;
    // j-parite-055 : Qwen laisse une virgule après la dernière question.
    // Ne toucher qu'à la fermeture du bloc, jamais au texte d'un choix.
    const sansVirgule = trouve[1].replace(/\}\s*,(?=\s*\]\s*\}\s*$)/u, '}');
    correction = sansVirgule !== trouve[1] ? 'virgule' : 'accolade';
    const corrige = correction === 'virgule' ? sansVirgule : trouve[1].replace(ACCOLADE_EN_TROP, '$1');
    if (corrige === trouve[1]) return null;
    try {
      donnees = JSON.parse(corrige);
    } catch {
      return null;
    }
  }
  const liste = Array.isArray(donnees)
    ? donnees
    : (donnees && typeof donnees === 'object' ? (donnees as { questions?: unknown }).questions : null);
  if (!Array.isArray(liste) || liste.length > MAX_QUESTIONS) return null;
  // j-tour-155 : accepter la septième question de Camille uniquement dans
  // un bloc explicite complet, sans correction ni perte à la lecture.
  const auPlafond = liste.length === MAX_QUESTIONS;
  if (auPlafond && (!explicite || correction || Array.isArray(donnees)
    || Object.keys(donnees as object).length !== 1
    || !liste.every(q => q && typeof q === 'object' && 'intitule' in q
      && Object.keys(q).every(cle => cle === 'intitule' || cle === 'choix')))) return null;
  const lectureStricte = !explicite || correction === 'virgule';
  if (lectureStricte && (!liste.length || Array.isArray(donnees) || Object.keys(donnees as object).length !== 1)) return null;
  // j-tour-134 : Qwen a nommé tous les champs « intitue » chez Camille.
  // N'accepter que cette variante homogène, sans autre correction ni perte.
  const intituesSansL = explicite && !correction && !Array.isArray(donnees)
    && Object.keys(donnees as object).length === 1 && liste.length > 0
    && liste.every(q => q && typeof q === 'object' && 'intitue' in q
      && Object.keys(q).every(cle => cle === 'intitue' || cle === 'choix'));
  // j-parite-020 et 048 : Qwen écrit « intitute » pour une question à
  // choix, parfois suivie d'une demande de précision libre. Ne jamais
  // supprimer une option ni interpréter un autre champ comme une réponse.
  const [principale, suite] = liste;
  const avecPrecision = liste.length === 2 && !Array.isArray(donnees)
    && Object.keys(donnees as object).length === 1
    && suite && typeof suite === 'object' && Object.keys(suite).length === 1
    && typeof suite.intitute === 'string' && /^Si .+, précisez(?: quoi)?\.$/iu.test(suite.intitute.trim());
  const champCorrige = explicite && !correction && (liste.length === 1 || avecPrecision)
    && principale && typeof principale === 'object' && Object.keys(principale).length === 2
    && 'intitute' in principale && 'choix' in principale;
  if (champCorrige) {
    liste[0] = { intitule: principale.intitute, choix: principale.choix };
    if (avecPrecision) liste[1] = { intitule: suite.intitute };
  }
  // j-parite-003 : Qwen ajoute parfois un objet vide après les questions.
  // Une seule reprise, uniquement dans un bloc questions explicite.
  const fin = liste.at(-1);
  if (explicite && !correction && liste.length > 1 && fin && typeof fin === 'object'
    && !Array.isArray(fin) && Object.keys(fin).length === 0) {
    liste.pop();
  }
  const questions: QuestionTherese[] = [];
  for (const brute of liste) {
    const q = lireQuestion(intituesSansL ? { intitule: brute.intitue, choix: brute.choix } : brute);
    if (!q) return null;
    if (intituesSansL || auPlafond) {
      // La question sur le sujet finit par « ? (contenu, objectif) ».
      if (!/\?(?:\s*\([^()\n]+\))?$/.test(q.intitule)) return null;
      if ('choix' in brute && (!q.choix.length || q.choix.length !== brute.choix.length)) return null;
    }
    // Pour du JSON ordinaire ou une virgule ou un champ corrigés, ne perdre aucune donnée.
    if ((lectureStricte || (champCorrige && brute === liste[0])) && (Object.keys(brute).length !== 2 || !q.intitule.endsWith('?')
      || !q.choix.length || q.choix.length !== brute.choix.length)) return null;
    questions.push(q);
  }
  const texte = (contenu.slice(0, trouve.index) + contenu.slice(trouve.index + trouve[0].length))
    .replace(/\n{3,}/g, '\n\n')
    .trim();
  return { texte, questions };
}

function reponseEnTexte(reponse: ReponseQuestion | undefined): string {
  if (!reponse) return '';
  return [...reponse.choix, reponse.libre.trim()].filter(Boolean).join(', ');
}

/** Le message envoyé au clic, comme si l'utilisateur l'avait tapé. */
export function formaterReponses(questions: QuestionTherese[], reponses: ReponseQuestion[]): string {
  if (questions.length === 1) return reponseEnTexte(reponses[0]);
  const lignes: string[] = [];
  questions.forEach((q, i) => {
    const r = reponseEnTexte(reponses[i]);
    if (!r) return;
    const separateur = /[?:]$/.test(q.intitule) ? ' ' : ' : ';
    lignes.push(`${q.intitule}${separateur}${r}`);
  });
  return lignes.join('\n');
}

/** Événement écouté par ChatInput : la réponse part comme un message tapé. */
export const EVENEMENT_REPONDRE_QUESTIONS = 'therese:repondre-questions';

/**
 * Renvoie `false` quand le composeur a refusé la réponse (un brouillon est en
 * cours dans le champ : il n'est jamais écrasé), pour que la carte reste active.
 */
export function repondreAuxQuestions(texte: string): boolean {
  return window.dispatchEvent(new CustomEvent<string>(EVENEMENT_REPONDRE_QUESTIONS, { detail: texte, cancelable: true }));
}

/** Pendant le flux : le bloc questions en cours d'écriture ne s'affiche pas en JSON brut. */
export function masquerBlocQuestionsEnCours(contenu: string): string {
  const debut = contenu.indexOf('```questions');
  return debut < 0 ? contenu : contenu.slice(0, debut).trimEnd();
}

/**
 * Copie et export : les questions en texte lisible, jamais le JSON du bloc.
 * Même rendu côté moteur (`app/services/questions_cliquables.py`).
 */
export function questionsEnTexte(contenu: string): string {
  const extrait = extraireQuestions(contenu);
  if (!extrait) return contenu;
  const lignes = extrait.questions.map((q) => (q.choix.length ? `- ${q.intitule} (${q.choix.join(', ')})` : `- ${q.intitule}`));
  return [extrait.texte, lignes.join('\n')].filter(Boolean).join('\n\n');
}
