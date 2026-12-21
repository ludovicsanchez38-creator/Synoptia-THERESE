/** 0.93 : l'adresse suffit pour une messagerie courante, deux champs au lieu de huit. */
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '../../../services/api';
import { fournisseurDuDomaine } from './fournisseurDuDomaine';
import { SmtpConfigStep } from './SmtpConfigStep';

const config = (name: string, domaine: string, port: number) => ({
  name, imap_host: `imap.${domaine}`, imap_port: 993, smtp_host: `smtp.${domaine}`, smtp_port: port, smtp_use_tls: port === 587,
});
vi.mock('../../../services/api', () => ({ getEmailProviders: vi.fn(), setupSmtpAccount: vi.fn(), testSmtpConnection: vi.fn() }));

beforeEach(() => {
  vi.mocked(api.getEmailProviders).mockResolvedValue([
    config('gmail', 'gmail.com', 587), config('orange', 'orange.fr', 465), config('ovh', 'ovh.net', 587),
  ] as api.EmailProviderConfig[]);
  vi.mocked(api.setupSmtpAccount).mockReset().mockResolvedValue({} as never);
});

const saisir = (libelle: string, value: string) => fireEvent.change(screen.getByLabelText(libelle), { target: { value } });

describe('Brancher une boîte avec son adresse', () => {
  it('une adresse Orange règle les serveurs et replie les réglages', async () => {
    const fini = vi.fn();
    render(<SmtpConfigStep onBack={vi.fn()} onSuccess={fini} />);
    await screen.findByLabelText('Fournisseur email');
    saisir('Adresse email *', 'atelier@orange.fr');
    saisir('Mot de passe / App password *', 'secret-fictif');
    // L'étape s'ouvre en fondu : sous charge, l'opacité n'est pas encore à 1.
    await vi.waitFor(() => expect(screen.getByText('Serveurs réglés pour Orange.')).toBeVisible());
    for (const libelle of ['Serveur IMAP *', 'Port SMTP', 'Fournisseur email']) expect(screen.queryByLabelText(libelle)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));
    await vi.waitFor(() => expect(fini).toHaveBeenCalled());
    expect(api.setupSmtpAccount).toHaveBeenCalledWith({
      email: 'atelier@orange.fr', password: 'secret-fictif', imap_host: 'imap.orange.fr', imap_port: 993,
      smtp_host: 'smtp.orange.fr', smtp_port: 465, smtp_use_tls: false,
    });
  });

  it('Gmail explique le mot de passe d’application, et les serveurs restent consultables', async () => {
    render(<SmtpConfigStep onBack={vi.fn()} onSuccess={vi.fn()} />);
    await screen.findByLabelText('Fournisseur email');
    saisir('Adresse email *', 'atelier@gmail.com');
    await vi.waitFor(() => expect(screen.getByText(/mot de passe d’application/)).toBeVisible());
    fireEvent.click(screen.getByRole('button', { name: 'Voir les serveurs' }));
    expect(screen.getByLabelText('Serveur IMAP *')).toHaveValue('imap.gmail.com');
  });

  it('une adresse à son domaine garde la liste des hébergeurs, sans garder les serveurs d’une saisie intermédiaire', async () => {
    render(<SmtpConfigStep onBack={vi.fn()} onSuccess={vi.fn()} />);
    await screen.findByLabelText('Fournisseur email');
    const adresse = screen.getByLabelText('Adresse email *');
    saisir('Adresse email *', 'contact@orange.fr');
    saisir('Adresse email *', 'contact@orange.fraise-et-cie.fr');
    expect(screen.getByLabelText('Adresse email *')).toBe(adresse);
    expect(screen.getByLabelText('Serveur IMAP *')).toHaveValue('');
    fireEvent.change(screen.getByLabelText('Fournisseur email'), { target: { value: 'ovh' } });
    saisir('Adresse email *', 'contact@orange.fr');
    expect(screen.getByLabelText('Serveur IMAP *')).toHaveValue('imap.ovh.net');
  });

  it('une adresse Hotmail mène à la connexion Microsoft sans vider la saisie', async () => {
    const microsoft = vi.fn();
    render(<SmtpConfigStep onBack={vi.fn()} onSuccess={vi.fn()} onMicrosoft={microsoft} />);
    await screen.findByLabelText('Fournisseur email');
    saisir('Adresse email *', 'atelier@hotmail.fr');
    expect(screen.getByLabelText('Adresse email *')).toHaveValue('atelier@hotmail.fr');
    fireEvent.click(screen.getByRole('button', { name: 'Utiliser la connexion Microsoft' }));
    expect(microsoft).toHaveBeenCalled();
  });

  it('ne devine rien d’une adresse incomplète', () => {
    for (const adresse of ['', 'orange.fr', 'a@orange', '@orange.fr', 'a@b@orange.fr']) expect(fournisseurDuDomaine(adresse)).toBeNull();
  });
});
