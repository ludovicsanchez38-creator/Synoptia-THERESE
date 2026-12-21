/** 0.93 : ce que les messageries françaises demandent, dit avant d'essayer. */
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import * as api from '../../../services/api';
import { conseilMotDePasse, fournisseurDuDomaine } from './fournisseurDuDomaine';
import { SmtpConfigStep } from './SmtpConfigStep';

vi.mock('../../../services/api', () => ({ getEmailProviders: vi.fn(), setupSmtpAccount: vi.fn(), testSmtpConnection: vi.fn() }));

it.each(['sfr.fr', 'neuf.fr', 'cegetel.net', '9online.fr'])('une adresse en %s se règle comme SFR', (domaine) => {
  expect(fournisseurDuDomaine(`atelier@${domaine}`)).toBe('sfr');
  expect(conseilMotDePasse('sfr')).toBeNull();
});

it.each(['orange.fr', 'wanadoo.fr'])('une adresse en %s annonce le mot de passe dédié et où le créer', async (domaine) => {
  vi.mocked(api.getEmailProviders).mockResolvedValue([
    { name: 'orange', imap_host: 'imap.orange.fr', imap_port: 993, smtp_host: 'smtp.orange.fr', smtp_port: 465, smtp_use_tls: false },
  ] as api.EmailProviderConfig[]);
  render(<SmtpConfigStep onBack={vi.fn()} onSuccess={vi.fn()} />);
  await screen.findByLabelText('Fournisseur email');
  fireEvent.change(screen.getByLabelText('Adresse email *'), { target: { value: `atelier@${domaine}` } });
  const conseil = screen.getByText(/mot de passe dédié/);
  await vi.waitFor(() => expect(conseil).toBeVisible());
  expect(conseil).toHaveTextContent('espace-client.orange.fr/compte/securite#logiciels');
});
