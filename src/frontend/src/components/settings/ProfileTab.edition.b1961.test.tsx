import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { ProfileTab, type ProfileFormData } from './ProfileTab';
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
  expect(await within(dialogue).findByRole('status')).toHaveTextContent('Consignes enregistrées.');
  expect(api.saveThereseMd).toHaveBeenCalledWith('# Profil modifié', 'active-1');
  fireEvent.click(within(dialogue).getByRole('button', { name: 'Fermer l’éditeur de consignes' }));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});
