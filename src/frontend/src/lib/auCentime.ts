/**
 * B-1428 (décision du 25/09, RFC P-121 question 26) : arrondi commercial au
 * centime, demi-centime vers le haut en valeur absolue, identique au moteur
 * (`_au_centime`, Decimal ROUND_HALF_UP sur `repr`). `Math.round(x * 100)`
 * se trompait sur 1,005 (100,49999… en binaire) et divergeait du `round` de
 * Python sur 3,125. On arrondit la représentation décimale courte du nombre.
 */
export function auCentime(valeur: number): number {
  if (!Number.isFinite(valeur)) return valeur;
  const signe = valeur < 0 ? -1 : 1;
  const centimes = Math.round(Number(`${Math.abs(valeur)}e2`));
  return (signe * centimes) / 100 || 0;
}

/**
 * HT et TTC d'une ligne, miroir de `_montants_de_ligne` (moteur). Un prix à plus de
 * quatre décimales vient d'un prix TTC : le TTC se calcule alors sur lui, sinon
 * « 9,99 € TTC » s'affiche 10,00 € (aucun HT au centime n'y mène à 20 %). Un prix HT
 * saisi, même au millième (10,625 €), garde la règle de B-1428.
 */
export function montantsDeLigne(quantite: number, prixHt: number, taux: number, tvaApplicable = true): { ht: number; ttc: number } {
  const exact = quantite * prixHt;
  const ht = auCentime(exact);
  if (!tvaApplicable) return { ht, ttc: ht };
  const vientDuTtc = Number(prixHt.toFixed(4)) !== prixHt && Math.abs(exact - ht) > 1e-6;
  return { ht, ttc: auCentime((vientDuTtc ? exact : ht) * (1 + taux / 100)) };
}
