import type { EmailMessage } from '../services/api';
import { texteDuCorps } from './texteDuCorpsEmail';

export function formatDateCourriel(instant: string): string {
  return new Date(instant).toLocaleString('fr-FR', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function destinatairesDeReponse(message: EmailMessage): string[] {
  return message.reply_to_emails?.length ? message.reply_to_emails : [message.from_email];
}

export function citerPourReponse(message: EmailMessage): string {
  const texte = texteDuCorps(message);
  if (!texte.trim()) return '';
  const citation = texte.split('\n').map((ligne) => `> ${ligne}`).join('\n');
  return `\n\n\nLe ${formatDateCourriel(message.date)}, ${message.from_name || message.from_email} a écrit :\n${citation}`;
}

/** « Re: Devis » : un seul préfixe, même quand on répond à une réponse. */
export function objetDeReponse(objet: string | null | undefined): string {
  const propre = (objet ?? '').trim();
  return /^re\s*:/i.test(propre) ? propre : `Re: ${propre}`;
}
