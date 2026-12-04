import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { ProfileTab, type ProfileFormData } from './ProfileTab';
import { ConsignesDialog } from './ConsignesDialog';
import * as api from '../../services/api';

const vue = vi.hoisted(() => ({
  content: '# Profil de test', path: '/profil-fictif/THERESE.md', exists: true,
  mode: 'historique', revision: 'active-1', conflit: false, invalide: false,
  historique_disponible: true, agent_disponible: false, apercu_agent: null,
  cible_retour_modifiee: false,
}));

vi.mock('../../services/api', async (original) => ({
  ...(await original<typeof import('../../services/api')>()),
  getThereseMd: vi.fn().mockResolvedValue(vue),
  saveThereseMd: vi.fn().mockResolvedValue({ ...vue, content: '# Profil modifié', revision: 'active-2' }),
}));

const vide: ProfileFormData = {
  name: '', nickname: '', company: '', role: '', email: '', location: '', address: '',
  siren: '', tva_intra: '', siret: '', code_ape: '', nda: '', context: '', regime_tva: 'normal',
};

it('B-1961 : le dialogue annonce la modification et sauvegarde le texte saisi', async () => {
  render(<ProfileTab profileForm={vide} setProfileForm={vi.fn()} profile={null}
    saving={false} setError={vi.fn()} onSave={vi.fn()} onImport={vi.fn()} />);
  fireEvent.click(screen.getByRole('button', { name: 'Consignes de Thérèse' }));
  const champ = await screen.findByRole('textbox', { name: 'Tes consignes' });
  const dialogue = screen.getByRole('dialog');
  expect(dialogue).toHaveAccessibleName('Consignes de Thérèse');
  expect(within(dialogue).getByText('/profil-fictif/THERESE.md', { exact: false })).not.toBeVisible();
  expect(within(dialogue).getByText('Détails du fichier')).toBeVisible();
  fireEvent.change(champ, { target: { value: '# Profil modifié' } });
  fireEvent.click(within(dialogue).getByRole('button', { name: 'Enregistrer' }));
  await waitFor(() => expect(within(dialogue).getByRole('status')).toHaveTextContent('Consignes enregistrées.'));
  expect(api.saveThereseMd).toHaveBeenCalledWith('# Profil modifié', 'active-1');
  fireEvent.click(within(dialogue).getByRole('button', { name: 'Fermer l’éditeur de consignes' }));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

it('garde le focus et ignore un second appui pendant l’enregistrement des consignes', async () => {
  const sauvegarder = vi.mocked(api.saveThereseMd);
  const reponse = { ...vue, content: 'Employer le vouvoiement.', revision: 'active-2' } as const;
  let terminer!: (valeur: Awaited<ReturnType<typeof api.saveThereseMd>>) => void;
  sauvegarder.mockClear().mockImplementationOnce(() => new Promise(resolve => { terminer = resolve; }));
  render(<ConsignesDialog onClose={vi.fn()} />);
  const champ = await screen.findByRole('textbox', { name: 'Tes consignes' });
  fireEvent.change(champ, { target: { value: reponse.content } });

  const bouton = screen.getByRole('button', { name: 'Enregistrer' });
  bouton.focus();
  fireEvent.click(bouton);
  expect(bouton).toHaveAttribute('aria-disabled', 'true');
  expect(bouton).toBeEnabled();
  expect(bouton).toHaveFocus();
  fireEvent.click(bouton);
  expect(sauvegarder).toHaveBeenCalledExactlyOnceWith(reponse.content, 'active-1');

  terminer({ ...reponse, mode: 'historique' });
  await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Consignes enregistrées.'));
  expect(bouton).toHaveFocus();
  expect(bouton).not.toHaveAttribute('aria-disabled', 'true');
});

it('annonce le refus puis la réussite dans les régions présentes à l’ouverture de l’éditeur', async () => {
  const sauvegarder = vi.mocked(api.saveThereseMd);
  const texte = '# Profil de reprise';
  const refus = 'La consigne a changé. Vérifie le fichier avant de réessayer.';
  sauvegarder.mockClear()
    .mockRejectedValueOnce(new Error(refus))
    .mockResolvedValueOnce({ ...vue, content: texte, revision: 'active-2', mode: 'historique' });
  render(<ConsignesDialog onClose={vi.fn()} />);

  const champ = await screen.findByRole('textbox', { name: 'Tes consignes' });
  const statut = screen.queryByRole('status');
  const alerte = screen.queryByRole('alert');
  expect(statut).toBeEmptyDOMElement();
  expect(alerte).toBeEmptyDOMElement();
  expect(statut).toHaveAttribute('aria-atomic', 'true');
  expect(alerte).toHaveAttribute('aria-atomic', 'true');

  const bouton = screen.getByRole('button', { name: 'Enregistrer' });
  fireEvent.change(champ, { target: { value: texte } });
  bouton.focus();
  fireEvent.click(bouton);
  await waitFor(() => expect(alerte).toHaveTextContent(refus));
  expect(screen.getByRole('alert')).toBe(alerte);
  expect(statut).toBeEmptyDOMElement();
  expect(champ).toHaveValue(texte);
  expect(bouton).toHaveFocus();

  fireEvent.click(bouton);
  await waitFor(() => expect(statut).toHaveTextContent('Consignes enregistrées.'));
  expect(screen.getByRole('status')).toBe(statut);
  expect(alerte).toBeEmptyDOMElement();
  expect(bouton).toHaveFocus();
  expect(sauvegarder).toHaveBeenCalledTimes(2);
});
