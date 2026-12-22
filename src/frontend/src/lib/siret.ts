/** Un SIRET recopié avec une faute s'imprime sur chaque facture : la clé de
 *  contrôle le voit. Une remarque sous le champ, jamais un refus. */
export function remarqueSiret(valeur: string): string | undefined {
  const chiffres = valeur.replace(/[\s.\u00a0\u202f-]/g, '');
  if (!chiffres) return undefined;
  if (!/^\d+$/.test(chiffres)) return 'Un SIRET ne contient que des chiffres. Vérifie-le.';
  if (chiffres.length !== 14) {
    return `Un SIRET a 14 chiffres, celui-ci en a ${chiffres.length}. Vérifie-le avant de facturer.`;
  }
  // La Poste : ses établissements suivent une autre règle (somme multiple de 5).
  if (chiffres.startsWith('356000000')) return undefined;
  const somme = [...chiffres].reverse().reduce((total, c, rang) => {
    const n = Number(c) * (rang % 2 ? 2 : 1);
    return total + (n > 9 ? n - 9 : n);
  }, 0);
  return somme % 10 === 0 ? undefined : 'Ce SIRET comporte sans doute une faute de frappe : sa clé de contrôle ne tombe pas juste.';
}
