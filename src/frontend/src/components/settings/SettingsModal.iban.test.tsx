import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import * as api from '../../services/api';
import { useDemoStore } from '../../stores/demoStore';
import { SettingsModal } from './SettingsModal';

const profil = vi.hoisted(() => ({ name: 'Inès', display_name: 'Inès', iban: 'BE68539007547034' }));
vi.mock('../../services/api', async (original) => ({
  ...(await original<typeof import('../../services/api')>()),
  getProfile: vi.fn().mockResolvedValue(profil),
  setProfile: vi.fn(async form => ({ ...profil, ...form })),
  getBillingProfileStatus: vi.fn().mockResolvedValue({ is_complete: false, missing: [] }),
}));

async function afficher() {
  render(<SettingsModal isOpen profileOnly onClose={vi.fn()} />);
  await screen.findByDisplayValue('Inès');
  return screen.getByLabelText(/IBAN/);
}

beforeEach(() => {
  vi.clearAllMocks();
  useDemoStore.setState({ enabled: false });
});

it('relit, corrige et retire le compte depuis la carte de facturation', async () => {
  const champ = await afficher();
  expect(champ.closest('section')).toHaveTextContent('Profil émetteur des factures');
  expect(champ).toHaveValue('BE68 5390 0754 7034');
  expect(champ).toHaveAccessibleDescription(/factures.*devis/);
  const enregistrer = screen.getByTestId('settings-save-btn');
  fireEvent.change(champ, { target: { value: 'FR14 2004 1010 0505 0001 3M02 607' } });
  fireEvent.blur(champ);
  expect(champ).toHaveAttribute('aria-invalid', 'true');
  expect(screen.getByRole('alert')).toHaveTextContent(/IBAN/);
  expect(enregistrer).toBeDisabled();
  fireEvent.click(enregistrer);
  expect(api.setProfile).not.toHaveBeenCalled();
  fireEvent.change(champ, { target: { value: 'fr14\u202f2004 1010 0505 0001 3m02 606' } });
  fireEvent.blur(champ);
  expect(champ).toHaveValue('FR14 2004 1010 0505 0001 3M02 606');
  expect(screen.queryByRole('alert')).toBeNull();
  fireEvent.click(enregistrer);
  await waitFor(() => expect(api.setProfile).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ iban: 'FR1420041010050500013M02606' })));
  await waitFor(() => expect(enregistrer).toBeEnabled());
  fireEvent.change(champ, { target: { value: '' } });
  fireEvent.click(enregistrer);
  await waitFor(() => expect(api.setProfile).toHaveBeenLastCalledWith(expect.objectContaining({ iban: '' })));
});

it('une autre correction du profil ne réécrit pas le compte', async () => {
  await afficher();
  fireEvent.change(screen.getByLabelText('Surnom'), { target: { value: 'Nina' } });
  fireEvent.click(screen.getByTestId('settings-save-btn'));
  await waitFor(() => expect(api.setProfile).toHaveBeenCalledOnce());
  expect(vi.mocked(api.setProfile).mock.calls[0][0].iban).toBeUndefined();
});

it('ne montre pas le compte pendant une démonstration', async () => {
  useDemoStore.setState({ enabled: true });
  const champ = await afficher();
  expect(champ).toBeDisabled();
  expect(champ).toHaveValue('');
  expect(screen.getByTestId('settings-save-btn')).toBeEnabled();
});
