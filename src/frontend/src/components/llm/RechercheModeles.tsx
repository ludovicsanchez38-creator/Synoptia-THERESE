import { useState } from 'react';
import { type ModeleDecore } from '../../lib/catalogueModeles';
import catalogue from '../../lib/modelesCatalogue.generated.json';

function normaliser(texte: string) {
  return texte.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
}

/** Un filtre ne change jamais le modèle enregistré. Les menus fermés doivent
 * garder son option, sinon le navigateur affiche le premier résultat à sa place. */
export function useRechercheModeles<T extends ModeleDecore>(
  fournisseur: string | undefined, modeles: T[], garder?: string,
) {
  const [recherche, saisir] = useState('');
  if (fournisseur !== 'openrouter') return { champ: null, visibles: modeles, saisir };

  const mots = normaliser(recherche).split(' ').filter(Boolean);
  const trouves = mots.length ? modeles.filter(({ id, name }) => {
    if (recherche.trim().startsWith(':')) return id.toLowerCase().includes(recherche.trim().toLowerCase());
    const texte = normaliser(id + ' ' + name);
    return mots.every((mot) => texte.includes(mot));
  }) : modeles;
  const actif = garder && modeles.find((m) => m.id === garder);
  const visibles = actif && !trouves.includes(actif) ? [actif, ...trouves] : trouves;
  const repli = catalogue.openrouter.every((m, i) => modeles[i]?.id === m.id);
  const champ = (
    <div className="col-span-full min-w-0 space-y-1">
      <input type="search" aria-label="Rechercher un modèle OpenRouter"
        placeholder="Nom ou identifiant du modèle" value={recherche}
        onChange={(e) => saisir(e.target.value)}
        className="w-full min-h-9 rounded-sm border border-bordure-champ bg-surface px-3 text-sm text-text" />
      <p role="status" className="text-sm text-text-muted">
        {repli && 'Liste de secours. '}
        {trouves.length ? trouves.length : 'Aucun résultat'} sur {modeles.length}
      </p>
    </div>
  );
  return { champ, visibles, saisir };
}
