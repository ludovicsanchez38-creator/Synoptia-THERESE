import formats from '../../../backend/app/data/formats_iban.json';

// Registre SWIFT 103, format national partagé avec le moteur, après les quatre premiers signes.
const comptes: Record<string, string> = formats;

export function ibanCompact(saisie: string): string {
  return saisie.replace(/[ \t\r\n\u00a0\u202f]/g, '').toUpperCase();
}

export function ibanSurPapier(valeur?: string | null): string {
  return valeur?.match(/.{1,4}/g)?.join(' ') ?? '';
}

export function erreurIban(saisie?: string): string | undefined {
  if (!saisie) return undefined;
  // Contrôler avant la mise en majuscules, qui pourrait transformer une lettre en deux.
  if (saisie.length > 128 || /[^a-zA-Z0-9 \t\r\n\u00a0\u202f]/.test(saisie)) {
    return 'Recopie uniquement l’IBAN, avec ou sans espaces.';
  }
  const compact = ibanCompact(saisie);
  const compte = comptes[compact.slice(0, 2)];
  if (!/^[A-Z]{2}[0-9]{2}/.test(compact) || !compte || !new RegExp(`^${compte}$`).test(compact.slice(4))) {
    return 'Cet IBAN est incomplet ou son format est incorrect. Vérifie-le sur ton relevé.';
  }
  // MOD 97-10, sans convertir tout l’IBAN en un nombre arrondi par JavaScript.
  let reste = 0;
  for (const signe of compact.slice(4) + compact.slice(0, 4)) {
    const n = parseInt(signe, 36);
    reste = (reste * (n < 10 ? 10 : 100) + n) % 97;
  }
  const cle = Number(compact.slice(2, 4));
  if (cle < 2 || cle > 98 || reste !== 1) {
    return 'La clé de contrôle de cet IBAN est incorrecte. Vérifie chaque caractère sur ton relevé.';
  }
}
