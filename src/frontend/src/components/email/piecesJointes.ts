import type { EmailAttachment } from '../../services/api/email';

export const LIMITE_PIECES_JOINTES = 25_000_000;

export function poidsLisible(octets: number): string {
  const [valeur, unité] = octets >= 1_000_000
    ? [octets / 1_000_000, 'Mo']
    : octets >= 1_000 ? [octets / 1_000, 'ko'] : [octets, 'o'];
  return `${valeur.toLocaleString('fr-FR', { maximumFractionDigits: 2 })} ${unité}`;
}

export function lirePiecesJointes(fichiers: File[]): Promise<EmailAttachment[]> {
  return Promise.all(fichiers.map(fichier => new Promise<EmailAttachment>((resolve, reject) => {
    const lecteur = new FileReader();
    lecteur.onload = () => {
      const données = String(lecteur.result);
      resolve({
        filename: fichier.name,
        content_type: fichier.type || 'application/octet-stream',
        content_base64: données.slice(données.indexOf(',') + 1),
      });
    };
    lecteur.onerror = lecteur.onabort = () => reject(new Error(`Impossible de lire « ${fichier.name} ». Retire le fichier puis ajoute-le à nouveau.`));
    lecteur.readAsDataURL(fichier);
  })));
}

export function fichierDuBrouillon(piece: EmailAttachment): File {
  const octets = Uint8Array.from(atob(piece.content_base64), caractère => caractère.charCodeAt(0));
  return new File([octets], piece.filename, { type: piece.content_type });
}
