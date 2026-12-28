import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { chargerCatalogue } from '../../lib/catalogueModeles';
import { SelecteurModele } from './SelecteurModele';

it('retrouve les modèles après enregistrement de la clé dans la même session', async () => {
  const charger = vi.fn()
    .mockResolvedValueOnce({ models: ['premier'] })
    .mockResolvedValueOnce({ models: ['premier', 'autre/leger:free'] });
  await chargerCatalogue('openrouter', charger);
  expect(await chargerCatalogue('openrouter', charger)).toHaveLength(2);
});

it('cherche par nom ou identifiant et garde le choix tant que la personne ne valide rien', () => {
  const choisir = vi.fn();
  const modeles = [...Array.from({ length: 60 }, (_, i) => 'marque/' + i), 'mistralai/petit-bleu:free'];
  render(<SelecteurModele modeles={modeles} modele={modeles[0]} fournisseur="openrouter" onChange={choisir} />);
  const bouton = screen.getByRole('button', { name: 'Modèle de conversation' });
  fireEvent.click(bouton);
  const recherche = screen.getByRole('searchbox');
  expect(screen.getAllByRole('option')).toHaveLength(61);
  fireEvent.change(recherche, { target: { value: 'absent' } });
  expect(screen.getByText(/Aucun résultat/)).toBeInTheDocument();
  fireEvent.keyDown(recherche, { key: 'Enter' });
  expect(choisir).not.toHaveBeenCalled();
  for (const value of ['Mistral', 'petit bleu', ':free', 'mistralai/petit-bleu:free']) {
    fireEvent.change(recherche, { target: { value } });
    expect(screen.getByText(/1 sur 61/)).toBeInTheDocument();
    expect(screen.getByRole('option')).toHaveValue(modeles[60]);
  }
  expect(choisir).not.toHaveBeenCalled();
  fireEvent.keyDown(recherche, { key: 'ArrowDown' });
  expect(screen.getByRole('listbox')).toHaveFocus();
  fireEvent.keyDown(screen.getByRole('listbox'), { key: 'Enter' });
  expect(choisir).toHaveBeenCalledWith(modeles[60]);
  expect(bouton).toHaveFocus();
  fireEvent.click(bouton);
  expect(screen.getByRole('searchbox')).toHaveValue('');
});
