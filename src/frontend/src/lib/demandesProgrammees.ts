/**
 * Jumeau de `services/demandes_programmees.py` (0.93) : « un point tous les
 * matins à 8 h » reste local. Un suivi peut se régler sur le poste, ou passer
 * par le modèle pour retrouver le mail quand la boîte est branchée.
 * L'écran ne doit jamais reconnaître plus que le moteur (une demande
 * locale refusée finit en 422). Table d'essais commune :
 * tests/donnees/demandes_programmees.json.
 */
export const JOUR = 'lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche';
export const MOIS = 'janvier|février|fevrier|mars|avril|mai|juin|juillet|août|aout|septembre|octobre|novembre|décembre|decembre';
export const HEURE = '(?:[àa]|vers)\\s+(?:[01]?\\d|2[0-3])(?:\\s*(?:heures?|h)(?:\\s*[0-5]\\d)?|:[0-5]\\d)';
const FREQUENCE = '(?:tous\\s+les\\s+(?:matins|soirs|jours(?:\\s+(?:ouvr[ée]s|ouvrables|de\\s+la\\s+semaine))?|'
  + `(?:${JOUR})s)|chaque\\s+(?:matin|soir|jour|${JOUR})|du\\s+lundi\\s+au\\s+vendredi|quotidiennement)`;
export const POLITESSE = "(?:\\s*,?\\s*(?:stp|svp|s['’]il\\s+te\\s+pla[iî]t|merci))?";
const OBJET = '(?:un(?:\\s+autre)?|le|mon)\\s+(?:petit\\s+)?(?:point|briefing|brief|r[ée]cap(?:itulatif)?)'
  + '(?<nature>\\s+(?:du\\s+matin|du\\s+soir|du\\s+jour|quotidien|de\\s+(?:la|ma)\\s+journ[ée]e))?';
const VERBE = '(?:(?:pr[ée]pare|fais|donne|envoie|programme|ajoute)(?:[- ]moi)?|(?:peux[- ]tu|tu\\s+peux|pourrais[- ]tu)\\s+me\\s+'
  + '(?:pr[ée]parer|faire|donner|envoyer|programmer)|je\\s+(?:veux|voudrais|souhaite|souhaiterais))';
const FIN = '\\s*[.!?]*$';
const POINT_APRES = new RegExp(`^${VERBE}\\s+${OBJET}(?<frequence>\\s+${FREQUENCE})?(?:\\s+${HEURE})?${POLITESSE}${FIN}`, 'iu');
const POINT_AVANT = new RegExp(`^${FREQUENCE}(?:\\s+${HEURE})?\\s*,?\\s+${VERBE}\\s+${OBJET}${POLITESSE}${FIN}`, 'iu');
const POINT_AVANT_HEURE_APRES = new RegExp(`^${FREQUENCE}\\s*,?\\s+${VERBE}\\s+${OBJET}\\s+${HEURE}${POLITESSE}${FIN}`, 'iu');

const DATE = `(?:(?:d['’]ici|avant|pour|le|au\\s+plus\\s+tard)\\s+)*(?:demain|apr[èe]s[- ]demain|(?:${JOUR})(?:\\s+prochain)?`
  + `|dans\\s+(?:une|deux|\\d{1,2})\\s+(?:jours?|semaines?)|\\d{1,2}(?:er)?\\s+(?:${MOIS})(?:\\s+\\d{4})?)`;
/** Un nom propre ou une adresse : seule partie sensible aux majuscules, vérifiée à part. */
const QUI = "(?:(?:M\\.|Mme|Mlle|Monsieur|Madame)\\s+)?\\p{L}[\\p{L}\\p{N}_'’-]*(?:\\s+\\p{L}[\\p{L}\\p{N}_'’-]*){0,2}|[^\\s@]+@[^\\s@]+\\.[^\\s@]+";
const SUIVI = new RegExp(
  "^(?:(?:pr[ée]viens|alerte|avertis|dis)[- ]moi|(?:peux[- ]tu|tu\\s+peux|pourrais[- ]tu)\\s+(?:me\\s+pr[ée]venir|m['’]alerter|m['’]avertir))"
  + '\\s+si\\s+(?:'
  + `je\\s+n['’]ai\\s+(?:toujours\\s+)?pas\\s+(?:eu\\s+|re[çc]u\\s+)?(?:de\\s+)?r[ée]ponse(?:\\s+de\\s+(?<qui1>${QUI}))?`
  + "|personne\\s+(?:ne\\s+(?:me\\s+)?r[ée]pond|ne\\s+m['’]a\\s+r[ée]pondu|n['’]a\\s+r[ée]pondu)"
  + `|(?<qui2>${QUI})\\s+(?:ne\\s+(?:me\\s+)?r[ée]pond\\s+(?:toujours\\s+)?pas|(?:ne\\s+m['’]|n['’])a\\s+(?:toujours\\s+)?pas\\s+r[ée]pondu)`
  + `)(?:\\s+${DATE})?${POLITESSE}${FIN}`, 'iu');
const NOM_PROPRE = /^(?:(?:M\.|Mme|Mlle|Monsieur|Madame)\s+)?[A-ZÀ-Ý][\p{L}\p{N}_'’-]*(?:\s+[A-ZÀ-Ý][\p{L}\p{N}_'’-]*){0,2}$|^[^\s@]+@[^\s@]+\.[^\s@]+$/u;

/** Même borne que LONGUEUR_MAXIMALE dans le moteur. */
const LONGUEUR_MAXIMALE = 300;

export function demandeProgrammee(message: string): boolean {
  if (message.length > LONGUEUR_MAXIMALE) return false;
  const texte = message.replace(/[\u00a0\u202f\s]+/gu, ' ').trim();
  const point = POINT_APRES.exec(texte);
  if (point) return Boolean(point.groups?.frequence) || /quotidien/iu.test(point.groups?.nature ?? '');
  if (POINT_AVANT.test(texte) || POINT_AVANT_HEURE_APRES.test(texte)) return true;
  return demandeDeSuivi(texte);
}

export function demandeDeSuivi(message: string): boolean {
  if (message.length > LONGUEUR_MAXIMALE) return false;
  const suivi = SUIVI.exec(message.replace(/\s+/gu, ' ').trim());
  const qui = suivi?.groups?.qui1 ?? suivi?.groups?.qui2;
  return suivi !== null && (qui === undefined || NOM_PROPRE.test(qui));
}
