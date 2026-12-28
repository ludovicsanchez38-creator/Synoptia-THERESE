import { demandeProgrammee, HEURE, JOUR, MOIS, POLITESSE } from './demandesProgrammees';

// Jumeau de _RAPPEL_HORAIRE et de note_du_rappel (premiers_gestes.py, demandes_programmees.py). Après l'heure ne viennent que
// le jour, le moment de la journée, puis la note : « en huit » ou « tous les jours » se lisent avec le modèle.
const JOUR_DIT = "(?:[\\s,]*(?:aujourd[’']hui|ce\\s+(?:soir|matin|midi)|cet\\s+apr[èe]s[- ]midi"
  + `|(?:le\\s+)?(?:demain|apr[èe]s[- ]demain|(?:(?:${JOUR})\\s+)?\\d{1,2}(?:er)?\\s+(?:${MOIS})(?:\\s+\\d{4})?`
  + `|(?:${JOUR})(?:\\s+prochain)?|dans\\s+(?:une|deux|\\d{1,2})\\s+(?:jours?|semaines?))(?:\\s+(?:matin|midi|soir|apr[èe]s[- ]midi))?)(?![\\p{L}\\p{N}_-]))`;
const MOMENT_DIT = "(?:\\s*(?:du\\s+(?:matin|soir)|de\\s+l['’]\\s*apr[èe]s[- ]midi)(?![\\p{L}\\p{N}_-]))";
// Le moteur consomme « de l'après-midi » avant de lire la note. Si la suite ne se lit pas,
// le « de » du moment ne peut pas servir une seconde fois de début de note.
const NOTE = "(?!" + MOMENT_DIT + ")\\s*(?:|[.?!;:].*|,?\\s*(?:de|que|pour)\\s.*|,?\\s*(?:d|qu)['’].*)";
const HEURE_DITE = "\\s+[àa]\\s+(?:[01]?\\d|2[0-3])(?:\\s*h(?:\\s*[0-5]\\d)?|:[0-5]\\d)(?![\\p{L}\\p{N}_])";
const DEBUT_DU_RAPPEL = '^(?:rappelle[- ]moi|(?:peux[- ]tu|tu peux) me rappeler)';
const RAPPEL_JOUR_AVANT = new RegExp(
  `${DEBUT_DU_RAPPEL}\\s+(?:demain|aujourd[’']hui|ce soir|le \\d{1,2} [a-zéû]+(?: \\d{4})?)${HEURE_DITE}${MOMENT_DIT}?${NOTE}$`, 'iu');
const RAPPEL_JOUR_APRES = new RegExp(
  `${DEBUT_DU_RAPPEL}${HEURE_DITE}(?:${MOMENT_DIT}?${JOUR_DIT}?|${JOUR_DIT}${MOMENT_DIT})${NOTE}$`, 'iu');
// « À 9 h d'appeler Karim et jeudi à 9 h d'appeler Paul » : deux heures, deux rappels, une demande pour le modèle.
const UNE_HEURE = /(?<![\p{L}\p{N}_])[àa]\s+\d{1,2}\s*(?:h|:)/giu;
const HEURE_DU_RDV = /(?<![\p{L}\p{N}_])que\s+j['’]ai\s+(?:un\s+)?(?:rendez[- ]vous|rdv)\s+[àa]\s+\d{1,2}\s*(?:h|:)/iu;
const rappelHoraire = (message: string) => (RAPPEL_JOUR_AVANT.test(message) || RAPPEL_JOUR_APRES.test(message))
  && (message.replace(HEURE_DU_RDV, '').match(UNE_HEURE) ?? []).length < 2;

// Même limite que _BRIEFING_RECURRENCE dans premiers_gestes.py. En JavaScript,
// la frontière de mot ASCII couperait « journée » après « jour ».
const BRIEFING_RECURRENT = new RegExp(
  '^(?:(?:peux[- ]tu|tu peux)\\s+)?(?:programm|planifi|automatis)[\\p{L}\\p{N}_]*\\s+(?:ce|mon|un|le)\\s+briefing\\s+'
  + '(?:tous les (?:matins|soirs|jours)|chaque (?:matin|soir|jour|semaine)|quotidiennement|hebdomadairement)(?![\\p{L}\\p{N}_])'
  + `(?:\\s+${HEURE})?${POLITESSE}\\s*[.!?]?$`, 'iu');

// Sous-ensemble de _DESTINATION_EXPLICITE dans dossiers_du_chat.py.
// En cas de doute (suite de la demande, chemin relatif…), garder l’accord.
export function cibleEcritureAbsolue(texte: string): string | null {
  const match = /^(?:écris|écrivez|écrire|enregistre[rz]?) (?:.*? )?dans le fichier (.+?)[.!?]?$/iu.exec(texte.trim());
  if (!match) return null;
  const cible = match[1].match(/^(?:"([^"]+)"|« *([^«»]+?) *»|“([^“”]+)”|`([^`]+)`|([^\s"«»“”`]+))$/u);
  const chemin = cible?.slice(1).find(Boolean);
  return chemin && /^(?:\/(?!\/)|[a-z]:[\\/])./iu.test(chemin) ? chemin : null;
}

// Aucune ouverture de la cible. Le moteur vérifie à nouveau le périmètre
// et locale_seulement lui interdit tout repli sur le fournisseur.
export function cibleHorsDossier(cible: string, dossier: string): boolean {
  const windows = /^[a-z]:[\\/]/iu;
  const unix = /^\/(?!\/)/u;
  if (!(windows.test(dossier) && windows.test(cible)) && !(unix.test(dossier) && unix.test(cible))) return false;
  function parties(chemin: string) {
    const normalise = windows.test(chemin) ? chemin.replaceAll('\\', '/').toLowerCase() : chemin;
    return normalise.split('/').filter((nom) => nom && nom !== '.');
  }
  const racine = parties(dossier);
  const destination = parties(cible);
  return !racine.includes('..')
    && (destination.includes('..') || racine.some((nom, i) => nom !== destination[i]));
}

// Jumeau de _DEMANDE_DOSSIER et _DOSSIER_DOCUMENT (src/backend/app/services/dossiers_du_chat.py).
// 0.91 (lot cartes) : « ouvre-moi un dossier », « merci de me créer », virgule
// avant le lieu (Hélène). « Prépare » ne vaut qu'avec « un nouveau dossier ».
// 0.91 (lot dossier2) : les mots d'une gérante (« tu me fais un dossier pour le
// chantier Martin sur le bureau ? »). L'écran ne doit jamais reconnaître plus
// que le moteur : une demande locale refusée par le moteur finit en 422.
const DEMANDE_DOSSIER = new RegExp(
  "^(?:est[- ]ce\\s+que\\s+)?(?:"
  + "(?:(?:tu\\s+(?:peux|pourrais)|peux[- ]tu|pourrais[- ]tu|vous\\s+(?:pouvez|pourriez)"
  + "|pouvez[- ]vous|pourriez[- ]vous|merci\\s+de)\\s+(?:me\\s+|m['’]\\s*)?)?"
  + "(?:cr[ée]{2}[rz]?(?:[- ]moi)?\\s+(?:(?:un|le)\\s+)?|(?:fais|faire|faites)(?:[- ]moi)?\\s+un\\s+"
  + "|(?:ouvre|ouvrir|ouvrez)(?:[- ]moi)?\\s+un\\s+|pr[ée]pare[rz]?(?:[- ]moi)?\\s+un\\s+)"
  + "|(?:tu|vous)\\s+me\\s+(?:fais|faites|cr[ée]{2}[sz]?)\\s+un\\s+"
  + "|(?:il\\s+me\\s+(?:faut|faudrait)|j['’]\\s*(?:ai|aurais)\\s+besoin\\s+d['’]\\s*"
  + "|je\\s+(?:voudrais|veux|souhaite|souhaiterais))\\s*un\\s+"
  + ")(?:nouveau\\s+)?dossier(?:[\\s,:;]+(?<nom>.+?))?[\\s,;:]+"
  + "(?:sur\\s+(?:mon|le)\\s+bureau|dans\\s+(?:(?:mes|les)\\s+)?documents)"
  + "(?:[\\s,]+(?:stp|svp|s['’]il\\s+(?:te|vous)\\s+pla[iî]t|merci(?:\\s+(?:beaucoup|bien))?))?[\\s.,;:?!…]*$",
  'iu',
);
const DOSSIER_DOCUMENT = /(?:^|\s)sur\s|(?<![\p{L}\p{N}_])(?:presse|candidature|word|excel|pdf|powerpoint|docx|xlsx|pptx|document|r[ée]sum[ée]|synth[èe]se|pr[ée]sentation|existant)(?![\p{L}\p{N}_])/iu;

// Jumeau de _SOUS_DOSSIERS (dossiers_du_chat.py), 0.93 : « avec deux sous-dossiers Volx et Tilleuls ».
const SOUS_DOSSIERS = new RegExp(
  "[\\s,;.]*(?:[,;.]\\s*|\\s)(?:(?:et\\s+)?(?:avec|contenant|qui\\s+contient|dedans|mets[- ]y|à\\s+l['’]int[ée]rieur)[\\s,:]+){0,2}"
  + "(?:(?:un|une|deux|trois|quatre|cinq|six|sept|huit|des|les|\\d{1,2})\\s+)?sous[- ]?dossiers?(?![\\p{L}\\p{N}_])[\\s,:]*(?:.+?)"
  + "(?<fin>[\\s,]+(?:sur\\s+(?:mon|le)\\s+bureau|dans\\s+(?:(?:mes|les)\\s+)?documents|ici|dans\\s+ce\\s+(?:r[ée]pertoire|dossier)))?[\\s.,;:?!…]*$",
  'iu',
);

function demandeDeDossier(texte: string): boolean {
  const sous = texte.length <= 600 && /dossier/iu.test(texte) ? SOUS_DOSSIERS.exec(texte) : null;
  const message = sous ? texte.slice(0, sous.index) + (sous.groups?.fin ?? '') : texte;
  const demande = DEMANDE_DOSSIER.exec(message);
  return demande !== null && !DOSSIER_DOCUMENT.test(demande.groups?.nom ?? '');
}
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

// Jumeaux de DEMANDE_LIEU et _LIEU_EN_REPONSE (dossiers_du_chat.py), 0.90.2 :
// « ici » sans dossier ouvert, le logiciel demande où.
export const DEMANDE_LIEU = 'Où veux-tu créer ce dossier ? Ouvre le dossier voulu dans le volet Fichiers '
  + 'puis redemande, ou réponds « Bureau » ou « Documents ».';
const LIEU_EN_REPONSE = /^(?:(?:ok|oui)[\s,]+)?(?:(?:sur|dans)\s+(?:(?:mon|le|mes|les)\s+)?)?(?:bureau|documents)[\s.!]*$/iu;

// Questions entières sur l’application, comme dans chemin_du_reglage.
// Une pièce, un autre objet ou une seconde demande gardent le parcours habituel.
const SAUVEGARDE = new RegExp(
  '^(?:(?:comment (?:je |puis-je )?|peux-tu |tu peux )?(?:fais|faire|créer|crée|lancer|lance) '
  + '(?:une|la) sauvegarde(?: complète| de tout| de (?:mes données|thérèse))?'
  + '|comment (?:je )?sauvegarder (?:mes données|thérèse|tout))$', 'u',
);
const RETRAIT_ACCORD = new RegExp(
  "^(?:où|comment) (?:je |puis-je )?(?:retirer?|révoquer?|annuler?) (?:l'|mon )(?:accord|consentement)"
  + "(?: donné| que j'ai donné)? à [\\p{L}\\d-]+(?: ai)?$", 'u',
);
const BILAN = new RegExp(
  "^(?:qu'est-ce que tu as fait|qu'as-tu fait|tu as fait quoi|(?:où|comment) "
  + "(?:je vois|voir|retrouver|je retrouve) ce que tu as fait)"
  + "(?: pour moi)?(?: aujourd'hui| hier| cette semaine| ce mois-ci)$", 'u',
);

function cheminDuReglage(texte: string): boolean {
  if (texte.length > 300) return false;
  const question = texte.toLowerCase().replaceAll('’', "'").replace(/\s+/gu, ' ').replace(/[ .?!]+$/u, '');
  return SAUVEGARDE.test(question) || RETRAIT_ACCORD.test(question) || BILAN.test(question);
}

export function demandeLocale(texte: string, dossierÀNommer = false, dossierÀPlacer = false): boolean {
  const message = texte.trim();
  return cheminDuReglage(message) || rappelHoraire(message) || BRIEFING_RECURRENT.test(message) || demandeProgrammee(message) || demandeDeDossier(message)
    || (dossierÀNommer && nomEnReponse(message))
    || (dossierÀPlacer && LIEU_EN_REPONSE.test(message));
}
