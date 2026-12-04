const RAPPEL_HORAIRE = /^(?:rappelle[- ]moi|(?:peux[- ]tu|tu peux) me rappeler)(?:\s+(?:demain|aujourd[’']hui|ce soir|le \d{1,2} [a-zéû]+(?: \d{4})?))?\s+[àa]\s+(?:[01]?\d|2[0-3])(?:\s*h(?:\s*[0-5]\d)?|:[0-5]\d)\b(?:[ .?!,;].*)?$/iu;

export function demandeLocale(texte: string): boolean {
  return RAPPEL_HORAIRE.test(texte.trim());
}
