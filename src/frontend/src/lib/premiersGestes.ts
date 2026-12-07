const RAPPEL_HORAIRE = /^(?:rappelle[- ]moi|(?:peux[- ]tu|tu peux) me rappeler)(?:\s+(?:demain|aujourd[’']hui|ce soir|le \d{1,2} [a-zéû]+(?: \d{4})?))?\s+[àa]\s+(?:[01]?\d|2[0-3])(?:\s*h(?:\s*[0-5]\d)?|:[0-5]\d)\b(?:[ .?!,;].*)?$/iu;

// Jumeau de _DEMANDE_DOSSIER (src/backend/app/services/dossiers_du_chat.py), élargi en 0.91.
const DEMANDE_DOSSIER = /^(?:(?:tu peux|peux[- ]tu)\s+(?:me\s+)?)?(?:cr[ée][ée]r?|fais|faire)(?:[- ]moi)?\s+(?:(?:un|le)\s+)?(?:nouveau\s+)?dossier(?:\s+.+?)?\s+(?:sur\s+(?:mon|le)\s+bureau|dans\s+(?:(?:mes|les)\s+)?documents)(?:\s+(?:stp|svp|s['’]il te pla[iî]t))?[ .?!]*$/iu;
// Jumeau de _NOM_EN_REPONSE et _PAS_UN_NOM (dossiers_du_chat.py), 0.91.
const NOM_EN_REPONSE = /^(?<annonce>(?:ok[, ]+)?(?:dossier|appelle[- ]l[ea]|nomme[- ]l[ea]|ce sera|son nom (?:sera|est))\s+|ok[, ]+)?(?<nom>.+?)[ .!]*$/iu;
const PAS_UN_NOM = /^(?:annule[rz]?|non(?:\s+merci)?|stop|laisse[rz]?\s+tomber|rien|pas maintenant)[ .!]*$/iu;

function nomEnReponse(message: string): boolean {
  if (message.includes('?') || PAS_UN_NOM.test(message)) return false;
  const reponse = NOM_EN_REPONSE.exec(message);
  const nom = reponse?.groups?.nom?.trim() ?? '';
  return Boolean(nom) && nom.length <= 120 && (Boolean(reponse?.groups?.annonce) || nom.split(/\s+/u).length <= 6);
}

export const DEMANDE_INITIALE_BUREAU = 'Crée un dossier sur mon bureau.';

export function demandeLocale(texte: string, dossierÀNommer = false): boolean {
  const message = texte.trim();
  return RAPPEL_HORAIRE.test(message) || DEMANDE_DOSSIER.test(message)
    || (dossierÀNommer && nomEnReponse(message));
}
