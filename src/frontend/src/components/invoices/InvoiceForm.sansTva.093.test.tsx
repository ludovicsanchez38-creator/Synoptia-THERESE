/**
 * 0.93 (Plateau, passe 2) : en franchise de TVA, une ligne neuve partait à 20 %.
 * Et le champ « Notes internes » s'imprimait sur le PDF remis au client.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { InvoiceForm } from './InvoiceForm';
import { useBillingProfileStore } from '../../stores/billingProfileStore';

const { profilMock } = vi.hoisted(() => ({ profilMock: vi.fn() }));
vi.mock('../../services/api', async () => ({
  ...(await vi.importActual<typeof import('../../services/api')>('../../services/api')),
  listContacts: vi.fn().mockResolvedValue([{ id: 'c1', first_name: 'Claire', last_name: 'Lopez' }]),
  getBillingProfileStatus: profilMock,
}));

const ouvrir = () => render(<InvoiceForm invoice={null} onClose={vi.fn()} onSave={vi.fn()} />);

describe('une pièce neuve suit le régime de TVA déclaré', () => {
  beforeEach(() => {
    useBillingProfileStore.setState({ missing: null, sansTva: false, statutLecture: 'jamais_lu' });
  });

  it('en franchise, la première ligne et les suivantes sont à 0 %', async () => {
    profilMock.mockResolvedValue({ is_complete: true, missing: [], sans_tva: true });
    ouvrir();
    await waitFor(() => expect(screen.getByLabelText(/TVA ligne 1/)).toHaveValue('0'));
    fireEvent.click(screen.getByRole('button', { name: 'Ajouter une ligne' }));
    expect(screen.getByLabelText(/TVA ligne 2/)).toHaveValue('0');
  });

  it('assujettie, la ligne commence à 20 %', async () => {
    profilMock.mockResolvedValue({ is_complete: true, missing: [], sans_tva: false });
    ouvrir();
    await waitFor(() => expect(useBillingProfileStore.getState().statutLecture).toBe('lu'));
    expect(screen.getByLabelText(/TVA ligne 1/)).toHaveValue('20');
  });

  it('les notes disent qu’elles s’impriment chez le client', async () => {
    profilMock.mockResolvedValue({ is_complete: true, missing: [] });
    ouvrir();
    expect(await screen.findByText(/Imprimées sur le PDF que reçoit ton client/)).toBeInTheDocument();
    expect(screen.getByLabelText('Notes').getAttribute('placeholder')).not.toMatch(/interne/i);
  });
});
