import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import * as api from '../../services/api';
import { SettingsModal } from './SettingsModal';

vi.mock('../../services/api', async (original) => ({
  ...(await original<typeof import('../../services/api')>()),
  getProfile: vi.fn().mockResolvedValue({ name: 'Inès', display_name: 'Inès', logo_png: 'YWJj' }),
  setProfile: vi.fn(async ({ name, logo }) => ({ name, display_name: name, logo_png: logo })),
  getBillingProfileStatus: vi.fn().mockResolvedValue({ is_complete: false, missing: [] }),
}));

it('montre le logo, refuse un autre format, remplace et retire avec Enregistrer', async () => {
  render(<SettingsModal isOpen profileOnly onClose={vi.fn()} />);
  await screen.findByDisplayValue('Inès');
  const choisir = () => screen.getByLabelText('Logo de l’entreprise');
  const apercu = () => screen.getByRole('img', { name: 'Aperçu du logo' });
  expect(apercu()).toHaveAttribute('src', 'data:image/png;base64,YWJj');
  fireEvent.change(choisir(), { target: { files: [new File(['film'], 'film.gif', { type: 'image/gif' })] } });
  expect(await screen.findByText(/Choisis une image PNG ou JPEG/)).toBeVisible();
  expect(apercu()).toHaveAttribute('src', 'data:image/png;base64,YWJj');
  fireEvent.change(choisir(), { target: { files: [new File(['def'], 'mon-logo.png', { type: 'image/png' })] } });
  await waitFor(() => expect(apercu()).toHaveAttribute('src', 'data:image/png;base64,ZGVm'));
  expect(api.setProfile).not.toHaveBeenCalled();
  fireEvent.click(screen.getByTestId('settings-save-btn'));
  await waitFor(() => expect(api.setProfile).toHaveBeenCalledWith(expect.objectContaining({ name: 'Inès', logo: 'ZGVm' })));
  fireEvent.click(screen.getByRole('button', { name: 'Retirer le logo' }));
  expect(screen.queryByRole('img', { name: 'Aperçu du logo' })).toBeNull();
  fireEvent.click(screen.getByTestId('settings-save-btn'));
  await waitFor(() => expect(api.setProfile).toHaveBeenLastCalledWith(expect.objectContaining({ logo: '' })));
});
