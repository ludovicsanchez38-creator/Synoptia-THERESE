export function libelleCompteEmail(fournisseur: string): string {
  switch (fournisseur) {
    case 'gmail': return 'Gmail';
    case 'microsoft': return 'Microsoft';
    case 'imap': return 'IMAP';
    default: return fournisseur;
  }
}
