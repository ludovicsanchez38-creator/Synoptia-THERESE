import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Prestation } from '../../services/api/prestations';
import { ListeDesPrestations } from './ListeDesPrestations';

const { creerUnePrestation, listerLesPrestations } = vi.hoisted(() => ({
  creerUnePrestation: vi.fn(),
  listerLesPrestations: vi.fn(),
}));

vi.mock('../../services/api/prestations', () => ({
  creerUnePrestation,
  listerLesPrestations,
  changerLaPhase: vi.fn(),
}));

const demande = { contact_id: 'contact-1', intitule: 'Pose côté rue', montant_ht: 836.4, phase: 'delivery' };
const prestation = { ...demande, id: 'prestation-1', created_at: '2026-11-29', updated_at: '2026-11-29' };

async function remplirLaNouvellePrestation() {
  render(<ListeDesPrestations contactId={demande.contact_id} />);
  await screen.findByText(/Aucune prestation enregistrée/);
  const formulaire = within(screen.getByRole('group', { name: 'Nouvelle prestation' }));
  const intitule = formulaire.getByRole('textbox', { name: 'Intitulé' });
  const montant = formulaire.getByRole('textbox', { name: 'Montant HT (facultatif)' });
  const phase = formulaire.getByLabelText('Étape de la nouvelle prestation');
  const ajouter = formulaire.getByRole('button', { name: 'Ajouter' });
  fireEvent.change(intitule, { target: { value: demande.intitule } });
  fireEvent.change(montant, { target: { value: '836,40' } });
  fireEvent.change(phase, { target: { value: 'delivery' } });
  return { ajouter, formulaire, intitule, montant, phase };
}

describe('Enregistrement d’une prestation du Pipeline', () => {
  beforeEach(() => {
    creerUnePrestation.mockReset();
    listerLesPrestations.mockReset().mockResolvedValue([]);
  });

  it('protège la saisie pendant l’ajout et ignore un second clic', async () => {
    let résoudre!: (valeur: Prestation) => void;
    const écriture = new Promise<Prestation>((resolve) => { résoudre = resolve; });
    creerUnePrestation.mockReturnValue(écriture);
    const { ajouter, intitule, montant, phase } = await remplirLaNouvellePrestation();

    fireEvent.click(ajouter);
    fireEvent.click(ajouter);

    try {
      expect(creerUnePrestation.mock.calls).toEqual([[demande]]);
      for (const champ of [ajouter, intitule, montant, phase]) {
        expect(champ).toBeDisabled();
      }
    } finally {
      listerLesPrestations.mockResolvedValue([prestation]);
      await act(async () => { résoudre(prestation); });
    }

    expect(await screen.findAllByText(prestation.intitule)).toHaveLength(1);
    expect(intitule).toHaveValue('');
    expect(montant).toHaveValue('');
    expect(phase).toHaveValue('discovery');
  });

  it('annonce le refus près des champs et permet de réessayer avec les mêmes valeurs', async () => {
    creerUnePrestation.mockRejectedValueOnce(new Error('Refus fictif')).mockResolvedValueOnce(prestation);
    const { ajouter, formulaire, intitule, montant, phase } = await remplirLaNouvellePrestation();

    fireEvent.click(ajouter);

    expect(await formulaire.findByRole('alert')).toHaveTextContent('La prestation n’a pas été enregistrée.');
    expect(intitule).toHaveValue(demande.intitule);
    expect(montant).toHaveValue('836,40');
    expect(phase).toHaveValue('delivery');
    expect(ajouter).toBeEnabled();

    listerLesPrestations.mockResolvedValue([prestation]);
    fireEvent.click(ajouter);
    expect(await screen.findByText(prestation.intitule)).toBeVisible();
    expect(creerUnePrestation.mock.calls).toEqual([[demande], [demande]]);
    expect(formulaire.queryByRole('alert')).toBeNull();
  });
});
