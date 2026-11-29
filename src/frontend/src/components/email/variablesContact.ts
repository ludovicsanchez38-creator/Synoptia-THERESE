import type { Contact } from '../../services/api';

const champs = {
  email: ['email', 'adresse e-mail'],
  prenom: ['first_name', 'prénom'],
  prénom: ['first_name', 'prénom'],
  nom: ['last_name', 'nom'],
  entreprise: ['company', 'entreprise'],
} as const;

const variable = /\{\{[ \t]*(email|prénom|prenom|nom|entreprise)[ \t]*\}\}/g;

type ChampsDuMessage = { destinataires: string; sujet: string; corps: string };

export function contientVariablesContact(message: ChampsDuMessage): boolean {
  return Object.values(message).some(champ => champ.search(variable) !== -1);
}

export function resoudreVariablesContact(
  message: ChampsDuMessage,
  contact: Contact | undefined,
  html: boolean,
): ChampsDuMessage | { erreur: string } {
  let erreur = '';
  function remplacer(texte: string, champ: keyof ChampsDuMessage) {
    return texte.replace(variable, (jeton, cle: keyof typeof champs) => {
      const [source, libelle] = champs[cle];
      const valeur = contact?.[source]?.trim();
      if (!contact) {
        erreur ||= 'Choisis une fiche pour remplacer les variables de contact.';
      } else if (!valeur) {
        erreur ||= `La fiche choisie ne renseigne pas le champ « ${libelle} ». Remplace la variable ou choisis une autre fiche.`;
      } else if (champ === 'destinataires' && /[,\r\n]/.test(valeur)) {
        erreur ||= `La valeur du champ « ${libelle} » ne forme pas une adresse unique.`;
      } else {
        return champ === 'sujet' ? valeur.replace(/[\r\n]+/g, ' ') : valeur;
      }
      return jeton;
    });
  }

  const destinataires = remplacer(message.destinataires, 'destinataires');
  const sujet = remplacer(message.sujet, 'sujet');
  let corps = message.corps;
  if (html && corps.search(variable) !== -1) {
    // Dans un brouillon HTML, les valeurs de la fiche restent du texte.
    const fragment = document.createElement('template');
    fragment.innerHTML = corps;
    const textes = document.createTreeWalker(fragment.content, NodeFilter.SHOW_TEXT);
    let modifie = false;
    for (let noeud = textes.nextNode() as Text | null; noeud; noeud = textes.nextNode() as Text | null) {
      if (noeud.parentElement?.closest('script, style')) continue;
      const resolu = remplacer(noeud.data, 'corps');
      if (resolu === noeud.data) continue;
      noeud.data = resolu;
      modifie = true;
    }
    if (modifie) corps = fragment.innerHTML;
  } else if (!html) {
    corps = remplacer(corps, 'corps');
  }
  return erreur ? { erreur } : { destinataires, sujet, corps };
}
