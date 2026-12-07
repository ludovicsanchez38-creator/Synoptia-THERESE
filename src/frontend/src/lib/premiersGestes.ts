const RAPPEL_HORAIRE = /^(?:rappelle[- ]moi|(?:peux[- ]tu|tu peux) me rappeler)(?:\s+(?:demain|aujourd[’']hui|ce soir|le \d{1,2} [a-zéû]+(?: \d{4})?))?\s+[àa]\s+(?:[01]?\d|2[0-3])(?:\s*h(?:\s*[0-5]\d)?|:[0-5]\d)\b(?:[ .?!,;].*)?$/iu;

// Jumeau de _DEMANDE_DOSSIER (src/backend/app/services/dossiers_du_chat.py), élargi en 0.91.
const DEMANDE_DOSSIER = /^(?:(?:tu peux|peux[- ]tu)\s+(?:me\s+)?)?(?:cr[ée][ée]r?|fais|faire)(?:[- ]moi)?\s+(?:(?:un|le)\s+)?(?:nouveau\s+)?dossier(?:\s+.+?)?\s+(?:sur\s+(?:mon|le)\s+bureau|dans\s+(?:(?:mes|les)\s+)?documents)(?:\s+(?:stp|svp|s['’]il te pla[iî]t))?[ .?!]*$/iu;
const NOM_EN_REPONSE = /^(?:(?:ok[, ]+)?dossier\s+.+|ok[, ]+.+|[-\p{L}\p{N}_]{1,120}|«[^»]+»|"[^"]+")$/iu;

export const DEMANDE_INITIALE_BUREAU = 'Crée un dossier sur mon bureau.';

export function demandeLocale(texte: string, dossierÀNommer = false): boolean {
  const message = texte.trim();
  return RAPPEL_HORAIRE.test(message) || DEMANDE_DOSSIER.test(message)
    || (dossierÀNommer && NOM_EN_REPONSE.test(message));
}
