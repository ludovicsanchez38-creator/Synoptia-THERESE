/** Le titre d'une conversation : la demande, sans la liste des fichiers joints qui la suit. */
export function titreDuFil(contenu: string): string {
  const demande = contenu.replace(/\s*\[Fichiers joints: ([^\]]*)\]\s*$/, '').trim()
    || contenu.replace(/^\s*\[Fichiers joints: ([^\]]*)\]\s*$/, '$1').trim();
  return demande.slice(0, 50) + (demande.length > 50 ? '...' : '');
}
