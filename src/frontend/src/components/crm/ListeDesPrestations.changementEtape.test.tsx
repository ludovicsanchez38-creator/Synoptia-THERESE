import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { changerLaPhase, listerLesPrestations, type Prestation } from '../../services/api/prestations';
import { ListeDesPrestations } from './ListeDesPrestations';

vi.mock('../../services/api/prestations', () => ({
  changerLaPhase: vi.fn(),
  creerUnePrestation: vi.fn(),
  listerLesPrestations: vi.fn(),
}));

const prestation: Prestation = {
  id: 'p1',
  contact_id: 'c1',
  intitule: 'Audit de décembre',
  montant_ht: 320,
  phase: 'discovery',
  created_at: '2026-11-29T10:00:00Z',
  updated_at: '2026-11-29T10:00:00Z',
};
const changement = vi.mocked(changerLaPhase);

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(listerLesPrestations).mockResolvedValue([prestation]);
});

describe('Changement d’étape d’une prestation', () => {
  it('protège l’écriture en cours et affiche ensuite l’étape confirmée', async () => {
    let confirmer!: (prestation: Prestation) => void;
    changement.mockReturnValue(new Promise((résoudre) => { confirmer = résoudre; }));
    render(<ListeDesPrestations contactId="c1" />);
    const sélection = await screen.findByRole<HTMLSelectElement>('combobox', { name: 'Étape de Audit de décembre' });

    fireEvent.change(sélection, { target: { value: 'signature' } });
    const étatPendant = { indisponible: sélection.disabled, phase: sélection.value };
    fireEvent.change(sélection, { target: { value: 'archive' } });

    const confirmée = { ...prestation, phase: 'signature' };
    vi.mocked(listerLesPrestations).mockResolvedValue([confirmée]);
    await act(async () => confirmer(confirmée));

    expect(changement.mock.calls).toEqual([['p1', 'signature']]);
    expect(étatPendant).toEqual({ indisponible: true, phase: 'discovery' });
    expect(screen.getByRole('combobox', { name: 'Étape de Audit de décembre' })).toHaveValue('signature');
  });

  it('annonce le refus sur la ligne et permet de renvoyer le même choix', async () => {
    changement.mockRejectedValueOnce(new Error('Le moteur est momentanément indisponible.'));
    render(<ListeDesPrestations contactId="c1" />);
    const ligne = within(await screen.findByRole('listitem'));
    const sélection = ligne.getByRole('combobox');

    fireEvent.change(sélection, { target: { value: 'delivery' } });

    expect(await ligne.findByRole('alert')).toHaveTextContent('L’étape de la prestation n’a pas été enregistrée.');
    expect(sélection).toHaveValue('discovery');
    expect(sélection).toBeEnabled();

    const confirmée = { ...prestation, phase: 'delivery' };
    changement.mockResolvedValueOnce(confirmée);
    vi.mocked(listerLesPrestations).mockResolvedValue([confirmée]);
    await act(async () => {
      fireEvent.change(sélection, { target: { value: 'delivery' } });
    });

    expect(changement.mock.calls).toEqual([['p1', 'delivery'], ['p1', 'delivery']]);
    const ligneActualisée = within(screen.getByRole('listitem'));
    expect(ligneActualisée.queryByRole('alert')).toBeNull();
    expect(ligneActualisée.getByRole('combobox')).toHaveValue('delivery');
  });
});
