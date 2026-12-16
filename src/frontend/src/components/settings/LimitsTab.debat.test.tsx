import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

const lire = vi.hoisted(() => vi.fn());
const enregistrer = vi.hoisted(() => vi.fn());
const sauverBudgets = vi.hoisted(() => vi.fn());
vi.mock('../../services/api/escalation', () => ({
  lirePlafondsDebat: lire,
  enregistrerPlafondsDebat: enregistrer,
}));
vi.mock('../../services/api', () => ({
  getEscalationStatus: vi.fn().mockResolvedValue(null),
  getTokenLimits: vi.fn().mockResolvedValue(null),
  setTokenLimits: sauverBudgets,
}));

import { LimitsTab } from './LimitsTab';

const defauts = {
  cloud: { plafond_usd: 3, duree_s: 900, replique_s: 210 },
  local: { duree_s: 900, replique_s: 210 },
};

beforeEach(() => {
  vi.clearAllMocks();
  lire.mockResolvedValue(defauts);
  enregistrer.mockImplementation(async (choix) => choix);
});

async function ouvrir(standard = true) {
  render(<LimitsTab lectureSeule={standard} />);
  const commande = await screen.findByText('Plafonds du débat');
  expect(lire).not.toHaveBeenCalled();
  fireEvent.click(commande);
}

it.each([true, false])('règle les deux modes sans modifier le budget général (standard %s)', async (standard) => {
  await ouvrir(standard);
  const cout = await screen.findByLabelText('Coût maximal du débat Cloud ($)');
  expect(cout).toHaveValue('3');
  const duree = screen.getByLabelText('Durée du débat Cloud (s)');
  const replique = screen.getByLabelText('Durée par réplique en local (s)');
  expect(duree).toHaveValue(900);
  expect(replique).toHaveValue(210);
  expect(screen.getAllByText('3 min 30 s')).toHaveLength(2);
  expect(screen.getByText('Local, sans coût')).toBeVisible();
  fireEvent.change(cout, { target: { value: '0,05' } });
  fireEvent.change(duree, { target: { value: '300' } });
  fireEvent.change(replique, { target: { value: '270' } });
  expect(screen.getByText('5 min')).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Enregistrer les plafonds' }));
  expect(await screen.findByText('Plafonds enregistrés pour le prochain débat.')).toBeVisible();
  expect(enregistrer).toHaveBeenCalledWith({
    cloud: { plafond_usd: 0.05, duree_s: 300, replique_s: 210 },
    local: { duree_s: 900, replique_s: 270 },
  });
  expect(sauverBudgets).not.toHaveBeenCalled();
});

it('relit les durées après une erreur et conserve la saisie si la sauvegarde échoue', async () => {
  lire.mockRejectedValueOnce(new Error());
  enregistrer.mockRejectedValueOnce(new Error());
  await ouvrir();
  fireEvent.click(await screen.findByRole('button', { name: 'Relire les plafonds' }));
  const champ = await screen.findByLabelText('Durée du débat local (s)');
  fireEvent.change(champ, { target: { value: '1800' } });
  fireEvent.click(screen.getByRole('button', { name: 'Enregistrer les plafonds' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('enregistrement');
  expect(champ).toHaveValue(1800);
  fireEvent.click(screen.getByRole('button', { name: 'Enregistrer les plafonds' }));
  await waitFor(() => expect(enregistrer).toHaveBeenCalledTimes(2));
  expect(await screen.findByText('Plafonds enregistrés pour le prochain débat.')).toBeVisible();
});

it('refuse une durée trop courte et un prix vide avant tout envoi', async () => {
  await ouvrir();
  const champ = await screen.findByLabelText('Durée par réplique en local (s)');
  const sauver = screen.getByRole('button', { name: 'Enregistrer les plafonds' });
  fireEvent.change(champ, { target: { value: '19' } });
  fireEvent.click(sauver);
  expect(await screen.findByRole('alert')).toHaveTextContent('20 secondes');
  fireEvent.change(champ, { target: { value: '90' } });
  fireEvent.change(screen.getByLabelText('Coût maximal du débat Cloud ($)'), { target: { value: '' } });
  fireEvent.click(sauver);
  expect(await screen.findByRole('alert')).toHaveTextContent('montant');
  expect(enregistrer).not.toHaveBeenCalled();
});
