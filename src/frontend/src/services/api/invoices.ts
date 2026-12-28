/**
 * THÉRÈSE v2 - Invoices API Module
 *
 * Facturation : factures, devis, avoirs et génération PDF.
 */

import { API_BASE, apiFetch } from './core';

export interface InvoiceLine {
  id: string;
  invoice_id: string;
  description: string;
  quantity: number;
  unit_price_ht: number;
  tva_rate: number;
  total_ht: number;
  total_ttc: number;
}

export type ApercuSolde = { erreur: string } | {
  empreinte: string;
  suivi_acomptes?: string;
  deductions: Omit<InvoiceLine, 'id' | 'invoice_id'>[];
  subtotal_ht: number;
  total_tax: number;
  total_ttc: number;
};

export interface Invoice {
  id: string;
  invoice_number: string;
  contact_id: string;
  // B4 : « je retiens Moreau, pas DEV-2026-001 ». Rempli par le join côté
  // API ; absent si le contact a disparu.
  contact_name?: string | null;
  /** L'entreprise facturée, quand ce n'est pas déjà le nom. */
  contact_company?: string | null;
  document_type: 'devis' | 'facture' | 'avoir';
  tva_applicable: boolean;
  currency: string;
  issue_date: string;
  due_date: string;
  /** Vrai : la personne a demandé cette date, l'envoi ne la déplace pas. */
  echeance_choisie?: boolean | null;
  status: 'draft' | 'sent' | 'partial' | 'paid' | 'overdue' | 'cancelled' | 'converted' | 'accepted' | 'refused' | 'expired';
  subtotal_ht: number;
  total_tax: number;
  total_ttc: number;
  notes: string | null;
  payment_terms: string | null;
  payment_method: string | null;
  late_penalty_rate: number | null;
  legal_mentions: string | null;
  converted_from_id: string | null;
  acompte_sur_id?: string | null;
  acomptes_deduits?: string[];
  solde?: ApercuSolde | null;
  validite_jours: number | null;
  payment_date: string | null;
  anomalie?: string | null;
  montant_regle?: number | null;
  reste_du?: number | null;
  /** Avoirs émis sur cette facture, déjà retirés de `reste_du`. */
  avoirs_deduits?: number | null;
  /** Sur un avoir émis : ce qui revient au client ; 0 s'il a seulement diminué une facture encore due. */
  a_rembourser?: number | null;
  en_retard?: boolean;
  versements?: { date: string; montant: number }[];
  /** P-139 : date du premier envoi ; absente sur les pièces anciennes. */
  sent_at?: string | null;
  envoi_non_confirme?: boolean;
  /** 0.93 : documents dont ce brouillon a été tiré. */
  documents_d_origine?: string[];
  created_at: string;
  updated_at: string;
  lines: InvoiceLine[];
  client_address?: string | null;
  client_billing_address?: string | null;
  service_date?: string | null;
  purchase_order?: string | null;
}

export interface InvoiceLineRequest {
  description: string;
  quantity: number;
  unit_price_ht: number;
  tva_rate: number;
}

export interface ConvertDevisRequest {
  solde_attendu?: string;
  payment_terms?: string;
  payment_method?: string;
}

export interface CreateInvoiceRequest {
  contact_id: string;
  echeance_choisie?: boolean;
  document_type?: 'devis' | 'facture' | 'avoir';
  tva_applicable?: boolean;
  currency?: string;
  issue_date?: string;
  due_date?: string;
  lines: InvoiceLineRequest[];
  notes?: string;
  validite_jours?: number;
  /** P-154 : la facture qu'un avoir corrige. */
  converted_from_id?: string | null;
  client_address?: string | null;
  client_billing_address?: string | null;
  service_date?: string | null;
  purchase_order?: string | null;
}

export interface UpdateInvoiceRequest {
  numero_attendu?: string;
  echeance_choisie?: boolean;
  contact_id?: string;
  currency?: string;
  issue_date?: string;
  due_date?: string;
  status?: string;
  lines?: InvoiceLineRequest[];
  notes?: string;
  validite_jours?: number;
  /** P-154 : la facture qu'un avoir corrige. */
  converted_from_id?: string | null;
  client_address?: string | null;
  client_billing_address?: string | null;
  service_date?: string | null;
  purchase_order?: string | null;
}

export async function listInvoices(params?: {
  status?: string;
  contact_id?: string;
  document_type?: 'devis' | 'facture' | 'avoir';
  skip?: number;
  limit?: number;
}): Promise<Invoice[]> {
  const queryParams = new URLSearchParams();
  if (params?.status) queryParams.set('status', params.status);
  if (params?.contact_id) queryParams.set('contact_id', params.contact_id);
  if (params?.document_type) queryParams.set('document_type', params.document_type);
  if (params?.skip) queryParams.set('skip', String(params.skip));
  if (params?.limit) queryParams.set('limit', String(params.limit));

  const response = await apiFetch(`${API_BASE}/api/invoices?${queryParams}`);
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function getInvoice(invoiceId: string): Promise<Invoice> {
  const response = await apiFetch(`${API_BASE}/api/invoices/${invoiceId}`);
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export interface Numerotation {
  annee: number;
  prochain: string;
  choix_possible: boolean;
  premiere_emission: boolean;
  dernier_conservable?: string | null;
}

export async function choisirPremierNumero(choix: { annee: number; rang: number }): Promise<Numerotation> {
  const response = await apiFetch(`${API_BASE}/api/invoices/billing/premier-numero`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(choix),
  });
  const retour = await response.json();
  if (!response.ok) throw new Error(typeof retour.detail === 'string' ? retour.detail : 'Vérifie le numéro de départ.');
  return retour;
}

// P0-PROD-2 : statut du profil émetteur (garde-fou avant 1re facture)
export async function getBillingProfileStatus(): Promise<{
  is_complete: boolean;
  missing: string[];
  pdf_missing?: string[];
  tva_intra_renseigne?: boolean;
  sans_tva?: boolean;
  numerotation?: Numerotation;
}> {
  const response = await apiFetch(`${API_BASE}/api/invoices/billing/profile-status`);
  if (!response.ok) throw new Error('Failed to get billing profile status');
  return response.json();
}

export async function createInvoice(req: CreateInvoiceRequest): Promise<Invoice> {
  const response = await apiFetch(`${API_BASE}/api/invoices`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function updateInvoice(invoiceId: string, req: UpdateInvoiceRequest): Promise<Invoice> {
  const response = await apiFetch(`${API_BASE}/api/invoices/${invoiceId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function deleteInvoice(invoiceId: string): Promise<any> {
  const response = await apiFetch(`${API_BASE}/api/invoices/${invoiceId}`, {
    method: 'DELETE',
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function markInvoicePaid(
  invoiceId: string, paymentDate?: string, versement?: { montant: number; reste_attendu: number } | { numero_attendu: string },
): Promise<Invoice> {
  const response = await apiFetch(`${API_BASE}/api/invoices/${invoiceId}/mark-paid`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ payment_date: paymentDate, ...versement }),
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

/** Retire le dernier versement noté, tel que l'écran le montre. */
export async function retirerVersement(invoiceId: string, versement: { date: string; montant: number }): Promise<Invoice> {
  const response = await apiFetch(`${API_BASE}/api/invoices/${invoiceId}/retirer-versement`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(versement),
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function generateInvoicePDF(invoiceId: string): Promise<{ pdf_path: string; invoice_number: string }> {
  const response = await apiFetch(`${API_BASE}/api/invoices/${invoiceId}/pdf`);
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function sendInvoiceByEmail(invoiceId: string): Promise<any> {
  const response = await apiFetch(`${API_BASE}/api/invoices/${invoiceId}/send`, {
    method: 'POST',
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}


export async function convertDevisToInvoice(
  invoiceId: string,
  req?: ConvertDevisRequest
): Promise<Invoice> {
  const response = await apiFetch(`${API_BASE}/api/invoices/${invoiceId}/convert-to-invoice`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req || {}),
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}


export async function updateDevisStatus(
  invoiceId: string,
  status: string
): Promise<Invoice> {
  const response = await apiFetch(`${API_BASE}/api/invoices/${invoiceId}/devis-status`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status }),
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}
