import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { request } from '../../services/api/core';
import { listCalendars } from '../../services/api/calendar';
import { PrivacyTab } from './PrivacyTab';

vi.mock('./VoiceLocalSection', () => ({ VoiceLocalSection: () => null }));
vi.mock('../../services/api/rgpd', () => ({
  getPurgeSettings: vi.fn().mockResolvedValue({ enabled: true, months: 36 }),
}));
vi.mock('../../services/api/data', () => ({ listBackups: vi.fn().mockResolvedValue([]) }));
vi.mock('../../services/api/core', () => ({ request: vi.fn() }));
vi.mock('../../services/api/calendar', () => ({ listCalendars: vi.fn() }));

it('permet d’accorder, renouveler et révoquer l’accès local depuis Confidentialité', async () => {
  vi.mocked(request)
    .mockResolvedValueOnce({ actif: false, portees: [] })
    .mockResolvedValueOnce({ actif: true, portees: ['contacts:lire'], jeton: 'jeton-fictif-numero-un' })
    .mockResolvedValueOnce({ actif: true, portees: ['contacts:lire'], jeton: 'jeton-fictif-numero-deux' })
    .mockResolvedValueOnce({ actif: false, portees: [] });
  render(<PrivacyTab />);

  fireEvent.click(await screen.findByRole('button', { name: 'Gérer l’accès du Bot' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Autoriser la lecture des contacts' }));
  expect(await screen.findByLabelText('Jeton affiché une seule fois')).toHaveValue('jeton-fictif-numero-un');
  expect(request).toHaveBeenCalledWith('/api/config/integration-bot', {
    method: 'POST', body: JSON.stringify({ portees: ['contacts:lire'] }),
  });

  fireEvent.click(screen.getByRole('button', { name: 'Masquer le jeton' }));
  expect(screen.queryByLabelText('Jeton affiché une seule fois')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Renouveler le jeton' }));
  expect(await screen.findByLabelText('Jeton affiché une seule fois')).toHaveValue('jeton-fictif-numero-deux');
  fireEvent.click(screen.getByRole('button', { name: 'Révoquer l’accès' }));
  expect(await screen.findByText('Accès désactivé')).toBeInTheDocument();
  expect(screen.queryByLabelText('Jeton affiché une seule fois')).not.toBeInTheDocument();
});

it('demande un accord distinct pour la création de tâches', async () => {
  vi.mocked(request)
    .mockResolvedValueOnce({ actif: false, portees: [] })
    .mockResolvedValueOnce({ actif: true, portees: ['contacts:lire', 'taches:creer'], jeton: 'jeton-fictif' });
  render(<PrivacyTab />);

  fireEvent.click(await screen.findByRole('button', { name: 'Gérer l’accès du Bot' }));
  const consentement = await screen.findByRole('checkbox', { name: 'Créer des tâches' });
  expect(consentement).not.toBeChecked();
  fireEvent.click(consentement);
  fireEvent.click(screen.getByRole('button', { name: 'Autoriser les accès sélectionnés' }));
  expect(await screen.findByLabelText('Jeton affiché une seule fois')).toHaveValue('jeton-fictif');
  expect(request).toHaveBeenLastCalledWith('/api/config/integration-bot', {
    method: 'POST', body: JSON.stringify({ portees: ['contacts:lire', 'taches:creer'] }),
  });
  expect(screen.getByText('Créer des tâches')).toBeVisible();
});

it('remet les deux jetons Hermes dans des champs distincts et les masque ensemble', async () => {
  const acces = { actif: true, portees: ['contacts:lire', 'notes:creer'], jetons_separes: true };
  vi.mocked(request)
    .mockResolvedValueOnce({ actif: false, portees: [] })
    .mockResolvedValueOnce({ ...acces, jeton: 'ecriture-fictive', jeton_lecture: 'lecture-fictive' })
    .mockResolvedValueOnce({ ...acces, jeton: 'nouvelle-ecriture', jeton_lecture: 'nouvelle-lecture' });
  render(<PrivacyTab />);

  fireEvent.click(await screen.findByRole('button', { name: 'Gérer l’accès du Bot' }));
  fireEvent.click(await screen.findByRole('checkbox', { name: 'Créer des notes datées sur les fiches' }));
  fireEvent.click(screen.getByRole('checkbox', { name: 'Séparer les jetons de lecture et d’écriture pour Hermes' }));
  fireEvent.click(screen.getByRole('button', { name: 'Autoriser les accès sélectionnés' }));
  expect(request).toHaveBeenLastCalledWith('/api/config/integration-bot', {
    method: 'POST', body: JSON.stringify({ portees: ['contacts:lire', 'notes:creer'], separer_jetons: true }),
  });
  expect(await screen.findByLabelText('Jeton de lecture')).toHaveValue('lecture-fictive');
  expect(screen.getByLabelText('Jeton d’écriture')).toHaveValue('ecriture-fictive');

  fireEvent.click(screen.getByRole('button', { name: 'Masquer les jetons' }));
  expect(screen.queryByLabelText('Jeton de lecture')).not.toBeInTheDocument();
  expect(screen.queryByLabelText('Jeton d’écriture')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Renouveler les jetons' }));
  expect(await screen.findByLabelText('Jeton de lecture')).toHaveValue('nouvelle-lecture');
  expect(screen.getByLabelText('Jeton d’écriture')).toHaveValue('nouvelle-ecriture');
});

it('autorise uniquement le calendrier sélectionné depuis Confidentialité', async () => {
  vi.mocked(request)
    .mockResolvedValueOnce({ actif: false, portees: [] })
    .mockResolvedValueOnce({ actif: true, portees: ['agenda:lire'], calendriers: ['equipe'], jeton: 'jeton-fictif' });
  vi.mocked(listCalendars).mockResolvedValue([
    { id: 'equipe', summary: 'Agenda équipe', provider: 'local', primary: true, timezone: 'Europe/Paris', account_id: null, description: null, synced_at: null },
    { id: 'perso', summary: 'Agenda personnel', provider: 'local', primary: false, timezone: 'Europe/Paris', account_id: null, description: null, synced_at: null },
  ]);
  render(<PrivacyTab />);

  fireEvent.click(await screen.findByRole('button', { name: 'Gérer l’accès du Bot' }));
  const agenda = await screen.findByRole('checkbox', { name: 'Consulter l’agenda en cache' });
  expect(agenda).not.toBeChecked();
  fireEvent.click(agenda);
  fireEvent.click(screen.getByRole('checkbox', { name: 'Consulter les fiches du carnet général' }));
  const autoriser = screen.getByRole('button', { name: 'Autoriser les accès sélectionnés' });
  expect(autoriser).toBeDisabled();
  expect(await screen.findByRole('checkbox', { name: 'Agenda personnel' })).not.toBeChecked();
  fireEvent.click(screen.getByRole('checkbox', { name: 'Agenda équipe' }));
  fireEvent.click(autoriser);
  expect(await screen.findByLabelText('Jeton affiché une seule fois')).toHaveValue('jeton-fictif');
  expect(listCalendars).toHaveBeenCalledWith(undefined, { createDefault: false });
  expect(request).toHaveBeenLastCalledWith('/api/config/integration-bot', {
    method: 'POST', body: JSON.stringify({ portees: ['agenda:lire'], calendriers: ['equipe'] }),
  });
});
