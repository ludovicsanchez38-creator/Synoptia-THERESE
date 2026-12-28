import { libelleStatutPiece } from '../invoices/statutsFacture';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { auCentime, montantsDeLigne } from '../../lib/auCentime';
import { ajouterJoursCivils, joursCivilsEntre, localDateKey } from '../../lib/civilDate';
import { montantAvecDevise } from '../../lib/devise';
import { BoutonOuvrirLaVue } from './BoutonOuvrirLaVue';
import {
  AlertCircle,
  CheckCircle2,
  ChevronRight,
  FilePlus2,
  FileText,
  Plus,
  Receipt,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Users,
} from '../../lib/icones';
import type { Contact, CreateInvoiceRequest, Invoice } from '../../services/api';
import type { InvoiceWorkspaceData } from './usePrototypeInvoiceData';
import { numeroAffiche, resteAMontrer } from '../invoices/presentationFacture';
import { PLAFOND_CONTACTS } from '../../stores/contactsStore';
import type { ReadResource } from './usePrototypeReadData';
import { Spinner } from '../ui/Spinner';

const LIMITE_DOCUMENTS_ACCUEIL = 50;

function libelleDocumentsCharges(n: number, affiches: number): string {
  const apercu = n > affiches ? `, ${affiches} affichés ici` : '';
  if (n >= LIMITE_DOCUMENTS_ACCUEIL) {
    return `${n} documents chargés (total non mesuré)${apercu}`;
  }
  return `${n} document${n > 1 ? 's' : ''} enregistré${n > 1 ? 's' : ''}${apercu}`;
}

type InvoiceSelection = string | 'new-devis' | null;

interface DraftLine {
  description: string;
  quantity: string;
  unitPrice: string;
  tvaRate: number;
}

type FrozenDevisRequest = CreateInvoiceRequest & Required<Pick<CreateInvoiceRequest, 'currency' | 'issue_date' | 'due_date' | 'validite_jours'>>;

interface DevisDraftSnapshot {
  request: FrozenDevisRequest;
  recipient: string;
  totalTtc: number;
}

function validateDevisSnapshot(snapshot: DevisDraftSnapshot): string | null {
  const request = snapshot.request;
  if (!request.contact_id) return 'Le destinataire figé est introuvable.';
  if (!request.lines.length) return 'Le devis figé ne contient aucune ligne.';
  if (request.lines.some((line) => !line.description.trim())) return 'Une ligne figée n’a pas de description.';
  if (request.lines.some((line) => line.quantity <= 0 || line.unit_price_ht < 0)) return 'Un montant figé est invalide.';
  if (!request.issue_date || !request.due_date || request.due_date < request.issue_date) return 'Les dates figées sont incohérentes.';
  if (!request.validite_jours || request.validite_jours < 1) return 'La validité figée est invalide.';
  if (joursCivilsEntre(request.issue_date, request.due_date) !== request.validite_jours) return 'La durée et la fin de validité figées ne correspondent pas.';
  return null;
}


function StateShell({ children }: { children: ReactNode }) {
  return <div className="flex min-h-48 items-center justify-center px-5 py-8">{children}</div>;
}

function contactLabel(contact: Contact | undefined): string {
  if (!contact) return 'Contact introuvable';
  return [contact.first_name, contact.last_name].filter(Boolean).join(' ') || contact.company || contact.email || 'Contact sans nom';
}

/**
 * B-014 : le nom du client tel que le document le porte.
 *
 * L'API remplit `contact_name` sur chaque devis et facture. Résoudre le nom
 * en cherchant le contact dans la fenêtre de cent chargée par
 * `listContacts(0, 100)` faisait dire « Contact introuvable » pour un client
 * simplement plus loin dans le carnet, ou quand l'appel contacts échouait -
 * alors que le nom voyageait dans la facture. La liste reste le repli : le
 * champ est absent quand le contact a disparu côté serveur.
 */
/**
 * B-015 : « introuvable » est une affirmation sur la donnée, pas sur nous.
 *
 * Quand l'appel contacts a échoué, `contacts` vaut `[]` et la recherche par
 * `contact_id` ne rend rien - exactement comme pour un contact réellement
 * supprimé. Les deux cas sont indiscernables côté liste, mais pas côté
 * vérité : dire « Contact introuvable » parce qu'on n'a pas pu lire le
 * carnet, c'est inventer une absence. On ne le dit que quand la source a
 * répondu.
 */
function nomDuClient(
  invoice: Invoice,
  contact: Contact | undefined,
  contactsIndisponibles: boolean,
): string {
  const porte = invoice.contact_name?.trim();
  if (porte) return porte;
  if (!contact && contactsIndisponibles) return 'Client non chargé';
  return contactLabel(contact);
}

function formatMoney(value: number, currency: string): string {
  // B-328 : même formateur que le reste de l'application (lib/devise).
  return montantAvecDevise(value, currency);
}

function formatDate(value: string): string {
  const date = new Date(`${value.slice(0, 10)}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? 'Date inconnue' : date.toLocaleDateString('fr-FR', { timeZone: 'UTC' });
}

/**
 * Arrondi au centime, l'unité réelle de l'argent. B-1428 : l'arrondi
 * commercial partagé avec le moteur et le formulaire (l'ancien `Math.round`
 * divergeait du `round` de Python sur un demi-centime exact, 2,5 × 1,25 €).
 */
const arrondirCentimes = auCentime;

function parseDecimal(value: string): number | null {
  if (!value.trim()) return null;
  const parsed = Number(value.replace(',', '.'));
  return Number.isFinite(parsed) ? parsed : null;
}

function sortedInvoices(invoices: Invoice[]): Invoice[] {
  return [...invoices].sort((left, right) => (right.updated_at || '').localeCompare(left.updated_at || ''));
}

export function InvoiceWorkspaceCard({
  resource,
  onRetry,
  onOpenInvoice,
  onCreateDevis,
  onOpenClassic,
}: {
  resource: ReadResource<InvoiceWorkspaceData>;
  onRetry: () => void;
  onOpenInvoice: (invoiceId: string) => void;
  onCreateDevis: () => void;
  onOpenClassic: () => void;
}) {
  const invoices = resource.status === 'ready' ? sortedInvoices(resource.data.invoices).slice(0, 6) : [];

  return (
    <section
      aria-labelledby="invoice-workspace-title"
      className="overflow-hidden rounded-md border border-border bg-surface shadow-[0_12px_28px_-22px_rgba(16,28,54,0.45)]"
      data-testid="invoice-workspace-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div className="flex items-center gap-2.5">
          <span className="grid h-8 w-8 place-items-center rounded-md border border-text bg-[var(--color-warning-tint)] text-warning">
            <Receipt className="h-4 w-4" />
          </span>
          <div>
            <h2 id="invoice-workspace-title" className="text-base font-semibold text-text">Facturer un client</h2>
            <p className="text-xs text-text-muted">
              {resource.status === 'ready' ? libelleDocumentsCharges(resource.data.invoices.length, invoices.length) : 'Lecture de tes devis et factures'}
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={onCreateDevis} className="inline-flex items-center gap-1.5 rounded-sm bg-accent-fill px-2.5 py-1.5 text-sm font-semibold text-accent-ink">
            <Plus className="h-3.5 w-3.5" />
            Nouveau devis
          </button>
          <BoutonOuvrirLaVue vue="invoices" onOuvrir={onOpenClassic} />
        </div>
      </div>

      {resource.status === 'loading' ? (
        <StateShell>
          <div className="flex items-center gap-2 text-sm text-text-muted" role="status">
            <Spinner taille="bouton" className="text-warning" />
            Je consulte les documents…
          </div>
        </StateShell>
      ) : resource.status === 'error' ? (
        <StateShell>
          <div className="max-w-sm text-center" data-testid="invoice-workspace-error">
            <AlertCircle className="mx-auto h-5 w-5 text-warning" />
            <p className="mt-2 text-sm font-semibold text-text">Facturation indisponible</p>
            <p className="mt-1 text-xs leading-5 text-text-muted">{resource.error}</p>
            <div className="mt-4 flex justify-center gap-2">
              <button type="button" onClick={onRetry} className="inline-flex items-center gap-1.5 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink">
                <RefreshCw className="h-3.5 w-3.5" />
                Réessayer
              </button>
              <BoutonOuvrirLaVue vue="invoices" onOuvrir={onOpenClassic} />
            </div>
          </div>
        </StateShell>
      ) : invoices.length === 0 ? (
        <StateShell>
          <div className="text-center" data-testid="invoice-workspace-empty">
            <FileText className="mx-auto h-6 w-6 text-text-muted" />
            <p className="mt-2 text-sm font-semibold text-text">Aucun devis ni facture</p>
            <p className="mt-1 text-xs text-text-muted">Tu peux préparer un premier devis sans l’envoyer.</p>
            <button type="button" onClick={onCreateDevis} className="mt-4 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink">Préparer un devis</button>
          </div>
        </StateShell>
      ) : (
        <div className="divide-y divide-border">
          {invoices.map((invoice) => {
            const contact = resource.data.contacts.find((item) => item.id === invoice.contact_id);
            return (
              <button key={invoice.id} type="button" onClick={() => onOpenInvoice(invoice.id)} className="flex w-full items-center gap-3 px-4 py-3.5 text-left hover:bg-surface-2">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-md bg-[var(--color-warning-tint)] text-warning">
                  <FileText className="h-4 w-4" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <strong className="text-sm text-text">{numeroAffiche(invoice.invoice_number)}</strong>
                    <span className="rounded-full bg-bg px-2 py-0.5 text-xs font-semibold text-text-muted">{invoice.anomalie ? 'À vérifier' : libelleStatutPiece(invoice.status, invoice.document_type, invoice.envoi_non_confirme)}</span>
                  </span>
                  <span className="mt-0.5 block truncate text-xs text-text-muted">{nomDuClient(invoice, contact, resource.data.unavailableSources.includes('contacts'))} · {invoice.document_type}</span>
                </span>
                <span className="shrink-0 text-right text-sm font-bold text-text">
                  {formatMoney(invoice.total_ttc, invoice.currency)}
                  {resteAMontrer(invoice) && invoice.reste_du != null && (
                    <span className="block text-xs font-medium">Reste dû {formatMoney(invoice.reste_du, invoice.currency)}</span>
                  )}
                </span>
                <ChevronRight className="h-4 w-4 shrink-0 text-text-muted" />
              </button>
            );
          })}
        </div>
      )}

      {resource.status === 'ready' && resource.data.unavailableSources.length > 0 && (
        <div className="border-t border-border bg-[var(--color-warning-tint)] px-4 py-2 text-xs text-warning">
          Source{resource.data.unavailableSources.length > 1 ? 's' : ''} indisponible{resource.data.unavailableSources.length > 1 ? 's' : ''} : {resource.data.unavailableSources.join(', ')}.
        </div>
      )}
    </section>
  );
}

function ExistingInvoiceDetail({ data, invoice }: { data: InvoiceWorkspaceData; invoice: Invoice }) {
  const contact = data.contacts.find((item) => item.id === invoice.contact_id);
  return (
    <div className="space-y-4" data-testid="invoice-detail">
      <section className="rounded-md border border-border bg-surface p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">{invoice.document_type}</div>
            <h3 className="mt-1 text-lg font-bold text-text">{numeroAffiche(invoice.invoice_number)}</h3>
            <p className="mt-1 flex items-center gap-1.5 text-xs text-text-muted"><Users className="h-3.5 w-3.5" />{nomDuClient(invoice, contact, data.unavailableSources.includes('contacts'))}</p>
          </div>
          <div className="text-right">
            <span className="rounded-full bg-bg px-2.5 py-1 text-xs font-semibold text-text-muted">{invoice.anomalie ? 'À vérifier' : libelleStatutPiece(invoice.status, invoice.document_type, invoice.envoi_non_confirme)}</span>
            <div className="mt-2 text-xl font-bold text-text">{formatMoney(invoice.total_ttc, invoice.currency)}</div>
            {resteAMontrer(invoice) && invoice.reste_du != null && (
              <div className="text-sm font-semibold">Reste dû {formatMoney(invoice.reste_du, invoice.currency)}</div>
            )}
          </div>
        </div>
        {invoice.anomalie && <p className="mt-2 text-sm text-warning">{invoice.anomalie}</p>}
        <div className="mt-4 grid grid-cols-2 gap-2 text-xs">
          <div className="rounded-md bg-surface-2 p-2.5"><span className="block text-xs text-text-muted">Émission</span><strong>{formatDate(invoice.issue_date)}</strong></div>
          <div className="rounded-md bg-surface-2 p-2.5"><span className="block text-xs text-text-muted">{invoice.document_type === 'devis' ? 'Valable jusqu’au' : 'Échéance'}</span><strong>{formatDate(invoice.due_date)}</strong></div>
        </div>
      </section>

      <section className="overflow-hidden rounded-md border border-border bg-surface">
        <div className="border-b border-border px-4 py-3 text-sm font-bold text-text">Lignes</div>
        <div className="divide-y divide-border">
          {invoice.lines.map((line) => (
            <div key={line.id} className="grid grid-cols-[1fr_auto] gap-3 px-4 py-3 text-xs">
              <div><strong className="text-text">{line.description}</strong><p className="mt-0.5 text-text-muted">{line.quantity} × {formatMoney(line.unit_price_ht, invoice.currency)} · TVA {line.tva_rate.toLocaleString('fr-FR')} %</p></div>
              <strong className="text-text">{formatMoney(line.total_ttc, invoice.currency)}</strong>
            </div>
          ))}
        </div>
        <div className="border-t border-border bg-surface-2 px-4 py-3 text-right text-xs text-text-muted">
          Total HT {formatMoney(invoice.subtotal_ht, invoice.currency)} · TVA {formatMoney(invoice.total_tax, invoice.currency)}
        </div>
      </section>

      {data.billingProfile && !data.billingProfile.is_complete && (
        <div className="flex items-start gap-2 rounded-md border border-warning/40 bg-[var(--color-warning-tint)] p-3 text-xs text-warning">
          <AlertCircle className="h-4 w-4 shrink-0" />
          Infos de ta société incomplètes : {data.billingProfile.missing.join(', ')}. La génération PDF doit rester bloquée.
        </div>
      )}
      {!data.billingProfile && (
        <div className="flex items-start gap-2 rounded-md border border-warning/40 bg-[var(--color-warning-tint)] p-3 text-xs text-warning">
          <AlertCircle className="h-4 w-4 shrink-0" />
          Les infos de ta société n’ont pas pu être vérifiées. Aucune génération PDF n’est proposée ici.
        </div>
      )}
      <div className="flex items-start gap-2 rounded-md border border-accent-cyan/30 bg-accent-tint p-3 text-xs text-accent">
        <ShieldCheck className="h-4 w-4 shrink-0" />
        Lecture seule ici. L’envoi de facture n’est pas disponible et aucune action n’a été exécutée.
      </div>
    </div>
  );
}

function DevisDraftForm({
  contactInitial,
  data,
  onCreateDraft,
  onCreateContact,
}: {
  data: InvoiceWorkspaceData;
  /** B-1412 : `idExistant` met à jour le brouillon déjà enregistré au lieu d'en créer un second. */
  onCreateDraft: (request: CreateInvoiceRequest, idExistant?: string) => Promise<Invoice>;
  onCreateContact: (data: Partial<Contact>) => Promise<Contact>;
  /** Le contact que la coque a déjà à l'écran, s'il y en a un. */
  contactInitial?: string;
}) {
  /* Entrée 2 : le formulaire naissait vide alors que la coque tient le contact
     sélectionné, qui survit au passage de « Retrouver » à « Facturer ». La
     valeur héritée reste modifiable : préremplir n'est pas verrouiller. */
  const [contactId, setContactId] = useState(contactInitial ?? '');
  const [currency, setCurrency] = useState('EUR');
  const [issueDate, setIssueDate] = useState(() => localDateKey(new Date()));
  const [dueDate, setDueDate] = useState(() => ajouterJoursCivils(issueDate, 30));
  const [validity, setValidity] = useState('30');
  const [notes, setNotes] = useState('');
  // 0.93 : en franchise ou en exonération, « Facturer » proposait 20 % alors que le formulaire
  // complet partait déjà de 0 % ; un devis partait avec une TVA qui n'est pas due.
  const tauxParDefaut = data.billingProfile?.sans_tva === true ? 0 : 20;
  const [lines, setLines] = useState<DraftLine[]>([
    { description: '', quantity: '1', unitPrice: '0', tvaRate: tauxParDefaut },
  ]);
  useEffect(() => {
    // Le régime arrive après l'ouverture : seules les lignes encore vierges le suivent.
    if (tauxParDefaut === 0) {
      setLines((avant) => avant.map((ligne) => (!ligne.description && ligne.unitPrice === '0' && ligne.tvaRate === 20 ? { ...ligne, tvaRate: 0 } : ligne)));
    }
  }, [tauxParDefaut]);
  const [confirmationSnapshot, setConfirmationSnapshot] = useState<DevisDraftSnapshot | null>(null);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [errorFieldId, setErrorFieldId] = useState<string | null>(null);
  const [created, setCreated] = useState<Invoice | null>(null);
  // B-1412 : `created` porte le message de succès et tombe à la première
  // retouche (B-377) ; le brouillon enregistré, lui, reste celui que la
  // prochaine confirmation met à jour.
  const [brouillonEnregistre, setBrouillonEnregistre] = useState<Invoice | null>(null);
  const [hasUnsavedChanges, setHasUnsavedChanges] = useState(false);
  const [contactForm, setContactForm] = useState({ firstName: '', lastName: '', company: '', email: '', phone: '', address: '' });
  const [contactSaving, setContactSaving] = useState(false);
  const contactSavingRef = useRef(false);
  const [contactError, setContactError] = useState<string | null>(null);

  const totals = useMemo(() => {
    // B-017 : miroir exact de `routers/invoices.py::_montants_de_ligne` puis
    // `_calculate_invoice_totals`. L'argent n'a pas de troisième décimale : on
    // arrondit LÀ OÙ LE MONTANT NAÎT (la ligne), puis on somme des lignes déjà
    // arrondies. Sommer des montants bruts et n'arrondir qu'à l'affichage
    // faisait confirmer « Montant TTC : 119,99 € » pour un document que le
    // serveur créait à 120,00 € - trois lignes de 33,33 € à 20 %.
    const cumul = lines.reduce((result, line) => {
      const quantity = parseDecimal(line.quantity) || 0;
      const unitPrice = parseDecimal(line.unitPrice) || 0;
      const { ht: ligneHt, ttc: ligneTtc } = montantsDeLigne(quantity, unitPrice, line.tvaRate);
      return { ht: result.ht + ligneHt, ttc: result.ttc + ligneTtc };
    }, { ht: 0, ttc: 0 });
    const ht = arrondirCentimes(cumul.ht);
    const ttc = arrondirCentimes(cumul.ttc);
    // La TVA se DÉDUIT du TTC et du HT, comme côté serveur : la somme des
    // parts égale ainsi toujours le tout affiché.
    return { ht, tax: arrondirCentimes(ttc - ht), ttc };
  }, [lines]);

  function invalidateDraft() {
    setConfirmationSnapshot(null);
    if (created) setHasUnsavedChanges(true);
    setCreated(null);
  }

  function modifierEmission(date: string) {
    invalidateDraft();
    setIssueDate(date);
    const jours = Number(validity);
    if (Number.isSafeInteger(jours) && jours > 0) setDueDate(ajouterJoursCivils(date, jours));
  }

  function modifierEcheance(date: string) {
    invalidateDraft();
    setDueDate(date);
    const jours = joursCivilsEntre(issueDate, date);
    setValidity(jours === null ? '' : String(jours));
  }

  function modifierValidite(texte: string) {
    invalidateDraft();
    setValidity(texte);
    const jours = Number(texte);
    if (Number.isSafeInteger(jours) && jours > 0) setDueDate(ajouterJoursCivils(issueDate, jours));
  }

  function updateLine(index: number, updates: Partial<DraftLine>) {
    invalidateDraft();
    setLines((current) => current.map((line, lineIndex) => lineIndex === index ? { ...line, ...updates } : line));
  }

  function buildRequest(): FrozenDevisRequest {
    return {
      contact_id: contactId,
      document_type: 'devis',
      currency,
      issue_date: issueDate,
      due_date: dueDate,
      validite_jours: Number(validity),
      notes: notes.trim() || undefined,
      lines: lines.map((line) => ({
        description: line.description.trim(),
        quantity: parseDecimal(line.quantity) || 0,
        unit_price_ht: parseDecimal(line.unitPrice) || 0,
        tva_rate: line.tvaRate,
      })),
    };
  }

  function validate(): { message: string; fieldId: string } | null {
    if (!contactId) return { message: 'Sélectionne un contact.', fieldId: 'devis-contact' };
    if (lines.length === 0) return { message: 'Ajoute au moins une ligne.', fieldId: 'devis-add-line' };
    const descriptionIndex = lines.findIndex((line) => !line.description.trim());
    if (descriptionIndex >= 0) return { message: 'Chaque ligne doit avoir une description.', fieldId: `devis-description-${descriptionIndex}` };
    const quantityIndex = lines.findIndex((line) => (parseDecimal(line.quantity) || 0) <= 0);
    if (quantityIndex >= 0) return { message: 'Chaque quantité doit être strictement positive.', fieldId: `devis-quantity-${quantityIndex}` };
    const priceIndex = lines.findIndex((line) => parseDecimal(line.unitPrice) === null || (parseDecimal(line.unitPrice) || 0) < 0);
    if (priceIndex >= 0) return { message: 'Chaque prix HT doit être un nombre positif ou nul.', fieldId: `devis-price-${priceIndex}` };
    if (!issueDate) return { message: 'La date d’émission est obligatoire.', fieldId: 'devis-issue-date' };
    if (!dueDate || dueDate <= issueDate) return { message: dueDate ? 'La fin de validité doit être après la date d’émission.' : 'Indique une date de fin de validité.', fieldId: 'devis-due-date' };
    const validityDays = Number(validity);
    if (!Number.isSafeInteger(validityDays) || validityDays < 1) return { message: 'La durée de validité doit être un nombre entier positif.', fieldId: 'devis-validity' };
    return null;
  }

  function requestConfirmation() {
    const validationError = validate();
    if (validationError) {
      setError(validationError.message);
      setErrorFieldId(validationError.fieldId);
      requestAnimationFrame(() => document.getElementById(validationError.fieldId)?.focus());
      return;
    }
    setError(null);
    setErrorFieldId(null);
    setConfirmationSnapshot({
      request: buildRequest(),
      recipient: contactLabel(data.contacts.find((contact) => contact.id === contactId)),
      totalTtc: totals.ttc,
    });
  }

  async function confirmCreation() {
    if (savingRef.current) return;
    if (!confirmationSnapshot) return;
    const validationError = validateDevisSnapshot(confirmationSnapshot);
    if (validationError) {
      setError(validationError);
      setConfirmationSnapshot(null);
      return;
    }
    const snapshot = confirmationSnapshot;
    savingRef.current = true;
    setSaving(true);
    setError(null);
    try {
      // B-1412 : après un premier enregistrement, la retouche vise CE brouillon.
      const invoice = brouillonEnregistre
        ? await onCreateDraft(snapshot.request, brouillonEnregistre.id)
        : await onCreateDraft(snapshot.request);
      setCreated(invoice);
      setBrouillonEnregistre(invoice);
      setHasUnsavedChanges(false);
      setConfirmationSnapshot(null);
    } catch (err) {
      // D203 : la cause renvoyée par l'API arrive à l'écran, comme dans InvoicesPanel (B-218).
      setError(messageDeLApi(err, 'Impossible d’enregistrer le devis brouillon.'));
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  async function createFirstContact() {
    if (contactSavingRef.current) return;
    if (!contactForm.firstName.trim() && !contactForm.lastName.trim() && !contactForm.company.trim()) {
      setContactError('Renseigne au moins un prénom, un nom ou une entreprise.');
      requestAnimationFrame(() => document.getElementById('devis-contact-first-name')?.focus());
      return;
    }
    contactSavingRef.current = true;
    setContactSaving(true);
    setContactError(null);
    try {
      const contact = await onCreateContact({
        first_name: contactForm.firstName.trim() || null,
        last_name: contactForm.lastName.trim() || null,
        company: contactForm.company.trim() || null,
        email: contactForm.email.trim() || null,
        // B2 : le chemin du premier devis n'avait ni téléphone ni adresse.
        // « Moreau n'a pas que un mail. Mes clients, c'est le téléphone et la
        // maison. » Sans adresse, le PDF sort avec un destinataire vide.
        phone: contactForm.phone.trim() || null,
        address: contactForm.address.trim() || null,
      });
      setContactId(contact.id);
    } catch (err) {
      setContactError(messageDeLApi(err, 'Impossible de créer le contact pour le moment.'));
    } finally {
      contactSavingRef.current = false;
      setContactSaving(false);
    }
  }

  if (data.contacts.length === 0) {
    const contactsUnavailable = data.unavailableSources.includes('contacts');
    if (!contactsUnavailable) {
      return (
        <div className="space-y-4" data-testid="invoice-first-contact-form">
          <section className="rounded-md border border-border bg-surface p-4">
            <div className="flex items-start gap-3">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-md bg-accent-tint text-accent"><Users className="h-4 w-4" /></span>
              <div>
                <h3 className="text-sm font-bold text-text">Crée le client de ce premier devis</h3>
                <p className="mt-1 text-xs leading-5 text-text-muted">Le contact sera enregistré dans le CRM puis sélectionné automatiquement. Tu restes ici.</p>
              </div>
            </div>
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className="text-xs text-text-muted">Prénom
                <input id="devis-contact-first-name" aria-label="Prénom du nouveau contact" aria-invalid={Boolean(contactError)} aria-describedby={contactError ? 'devis-contact-error' : undefined} value={contactForm.firstName} onChange={(event) => { setContactForm((current) => ({ ...current, firstName: event.target.value })); setContactError(null); }} className="mt-1.5 w-full rounded-sm border border-border bg-surface px-2.5 py-2 text-sm text-text" />
              </label>
              <label htmlFor="invoiceconversationcard-nom" className="text-xs text-text-muted">Nom
                <input id="invoiceconversationcard-nom" aria-label="Nom du nouveau contact" value={contactForm.lastName} onChange={(event) => setContactForm((current) => ({ ...current, lastName: event.target.value }))} className="mt-1.5 w-full rounded-sm border border-border bg-surface px-2.5 py-2 text-sm text-text" />
              </label>
              <label htmlFor="invoiceconversationcard-entreprise" className="text-xs text-text-muted">Entreprise
                <input id="invoiceconversationcard-entreprise" aria-label="Entreprise du nouveau contact" value={contactForm.company} onChange={(event) => setContactForm((current) => ({ ...current, company: event.target.value }))} className="mt-1.5 w-full rounded-sm border border-border bg-surface px-2.5 py-2 text-sm text-text" />
              </label>
              <label htmlFor="invoiceconversationcard-email" className="text-xs text-text-muted">Email
                <input id="invoiceconversationcard-email" aria-label="Email du nouveau contact" type="email" value={contactForm.email} onChange={(event) => setContactForm((current) => ({ ...current, email: event.target.value }))} className="mt-1.5 w-full rounded-sm border border-border bg-surface px-2.5 py-2 text-sm text-text" />
              </label>
              <label htmlFor="invoiceconversationcard-telephone" className="text-xs text-text-muted">Téléphone
                <input id="invoiceconversationcard-telephone" aria-label="Téléphone du nouveau contact" type="tel" value={contactForm.phone} onChange={(event) => setContactForm((current) => ({ ...current, phone: event.target.value }))} placeholder="06 12 34 56 78" className="mt-1.5 w-full rounded-sm border border-border bg-surface px-2.5 py-2 text-sm text-text" />
              </label>
              <label htmlFor="invoiceconversationcard-adresse" className="text-xs text-text-muted sm:col-span-2">Adresse
                <input id="invoiceconversationcard-adresse" aria-label="Adresse du nouveau contact" value={contactForm.address} onChange={(event) => setContactForm((current) => ({ ...current, address: event.target.value }))} placeholder="14 chemin des Oliviers, 04300 Mane" className="mt-1.5 w-full rounded-sm border border-border bg-surface px-2.5 py-2 text-sm text-text" />
              </label>
            </div>
            {contactError && <p id="devis-contact-error" className="mt-3 text-sm font-semibold text-error" role="alert">{contactError}</p>}
            <div className="mt-4 flex justify-end">
              <button type="button" onClick={() => void createFirstContact()} disabled={contactSaving} className="inline-flex items-center gap-1.5 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink disabled:opacity-60">
                {contactSaving ? <Spinner taille="ligne" /> : <Plus className="h-3.5 w-3.5" />}
                {contactSaving ? 'Création du contact…' : 'Créer et continuer le devis'}
              </button>
            </div>
          </section>
        </div>
      );
    }
    return (
      <StateShell>
        <div className="text-center" data-testid="invoice-no-contact">
          <Users className="mx-auto h-6 w-6 text-text-muted" />
          <p className="mt-2 text-sm font-semibold text-text">{contactsUnavailable ? 'Contacts indisponibles' : 'Aucun contact disponible'}</p>
          <p className="mt-1 text-xs text-text-muted">{contactsUnavailable ? 'La liste de tes contacts n’a pas pu être chargée.' : 'Un devis doit être rattaché à un contact réel.'}</p>
        </div>
      </StateShell>
    );
  }

  return (
    <div className="space-y-4" data-testid="devis-draft-form">
      {data.billingProfile && !data.billingProfile.is_complete && (
        <div className="flex items-start gap-2 rounded-md border border-warning/40 bg-[var(--color-warning-tint)] p-3 text-xs text-warning">
          <AlertCircle className="h-4 w-4 shrink-0" />
          Infos de ta société incomplètes : {data.billingProfile.missing.join(', ')}. Tu peux enregistrer le brouillon, mais pas générer un PDF conforme.
        </div>
      )}
      {!data.billingProfile && (
        <div className="flex items-start gap-2 rounded-md border border-warning/40 bg-[var(--color-warning-tint)] p-3 text-xs text-warning">
          <AlertCircle className="h-4 w-4 shrink-0" />
          Les infos de ta société n’ont pas pu être vérifiées. Le brouillon reste possible, mais aucune génération PDF n’est proposée.
        </div>
      )}

      <fieldset
        disabled={confirmationSnapshot !== null}
        onChangeCapture={() => setConfirmationSnapshot(null)}
        className="contents [&:disabled>*]:opacity-70"
        data-testid="devis-recipient-fields"
      >
      <section className="rounded-md border border-border bg-surface p-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-xs text-text-muted sm:col-span-2">Client
            <select id="devis-contact" aria-label="Client du devis" aria-invalid={errorFieldId === 'devis-contact'} aria-describedby={errorFieldId === 'devis-contact' ? 'devis-form-error' : undefined} value={contactId} onChange={(event) => { invalidateDraft(); setContactId(event.target.value); }} className="mt-1.5 w-full rounded-sm border border-border bg-surface px-2.5 py-2 text-sm text-text">
              <option value="">Sélectionner un contact</option>
              {data.contacts.map((contact) => <option key={contact.id} value={contact.id}>{contactLabel(contact)}</option>)}
            </select>
            {data.contactsTronques && (
              <span role="alert" className="mt-1 block text-xs text-warning">
                Liste incomplète : seuls les {PLAFOND_CONTACTS} contacts les plus récents sont proposés.
              </span>
            )}
          </label>
          <label className="text-xs text-text-muted">Date d’émission
            <input id="devis-issue-date" aria-label="Date d’émission" aria-invalid={errorFieldId === 'devis-issue-date'} aria-describedby={errorFieldId === 'devis-issue-date' ? 'devis-form-error' : undefined} type="date" value={issueDate} onChange={(event) => modifierEmission(event.target.value)} className="mt-1.5 w-full rounded-sm border border-border px-2.5 py-2 text-sm text-text" />
          </label>
          <label className="text-xs text-text-muted">Valable jusqu’au
            <input id="devis-due-date" aria-invalid={errorFieldId === 'devis-due-date'} aria-describedby={errorFieldId === 'devis-due-date' ? 'devis-form-error' : undefined} type="date" value={dueDate} onChange={(event) => modifierEcheance(event.target.value)} className="mt-1.5 w-full rounded-sm border border-border px-2.5 py-2 text-sm text-text" />
          </label>
          <label htmlFor="invoiceconversationcard-devise" className="text-xs text-text-muted">Devise
            <select id="invoiceconversationcard-devise" aria-label="Devise du devis" value={currency} onChange={(event) => { invalidateDraft(); setCurrency(event.target.value); }} className="mt-1.5 w-full rounded-sm border border-border bg-surface px-2.5 py-2 text-sm text-text">
              {['EUR', 'CHF', 'USD', 'GBP', 'CAD'].map((item) => <option key={item}>{item}</option>)}
            </select>
          </label>
          <label className="text-xs text-text-muted">Validité en jours
            <input id="devis-validity" aria-label="Validité du devis" aria-invalid={errorFieldId === 'devis-validity'} aria-describedby={errorFieldId === 'devis-validity' ? 'devis-form-error' : undefined} inputMode="numeric" value={validity} onChange={(event) => modifierValidite(event.target.value)} className="mt-1.5 w-full rounded-sm border border-border px-2.5 py-2 text-sm text-text" />
          </label>
        </div>
      </section>
      </fieldset>

      <section className="rounded-md border border-border bg-surface p-4">
        <fieldset
          disabled={confirmationSnapshot !== null}
          onChangeCapture={() => setConfirmationSnapshot(null)}
          className="contents [&:disabled>*]:opacity-70"
          data-testid="devis-line-fields"
        >
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-text">Lignes du devis</h3>
          <button id="devis-add-line" type="button" aria-invalid={errorFieldId === 'devis-add-line'} aria-describedby={errorFieldId === 'devis-add-line' ? 'devis-form-error' : undefined} onClick={() => { invalidateDraft(); setLines((current) => [...current, { description: '', quantity: '1', unitPrice: '0', tvaRate: tauxParDefaut }]); }} className="inline-flex min-h-11 items-center gap-1 rounded-sm border border-border px-2.5 py-1.5 text-sm font-semibold text-text"><Plus className="h-3.5 w-3.5" />Ajouter</button>
        </div>
        {/* B-1355 : quantité et prix n'avaient pas d'étiquette visible (« 1 »,
            « 0 ») ; les champs gardent leur nom accessible, l'intitulé est visuel. */}
        {lines.length > 0 && (
          <div data-testid="devis-lignes-entete" aria-hidden="true" className="mt-3 hidden gap-2 px-3 text-xs text-text-muted sm:grid sm:grid-cols-[1fr_70px_100px_86px_32px]">
            <span>Description</span><span>Qté</span><span>Prix HT</span><span>TVA</span><span />
          </div>
        )}
        <div className="mt-3 space-y-3">
          {lines.map((line, index) => (
            <div key={index} className="grid gap-2 rounded-md bg-surface-2 p-3 sm:grid-cols-[1fr_70px_100px_86px_32px]">
              <input id={`devis-description-${index}`} aria-label={`Description ligne ${index + 1}`} aria-invalid={errorFieldId === `devis-description-${index}`} aria-describedby={errorFieldId === `devis-description-${index}` ? 'devis-form-error' : undefined} placeholder="Description" value={line.description} onChange={(event) => updateLine(index, { description: event.target.value })} className="min-w-0 rounded-sm border border-border px-2.5 py-2 text-sm" />
              <span className="min-w-0 text-xs text-text-muted sm:hidden">Qté</span>
              <input id={`devis-quantity-${index}`} aria-label={`Quantité ligne ${index + 1}`} aria-invalid={errorFieldId === `devis-quantity-${index}`} aria-describedby={errorFieldId === `devis-quantity-${index}` ? 'devis-form-error' : undefined} inputMode="decimal" value={line.quantity} onChange={(event) => updateLine(index, { quantity: event.target.value })} className="min-w-0 rounded-sm border border-border px-2.5 py-2 text-sm" />
              <span className="min-w-0 text-xs text-text-muted sm:hidden">Prix HT</span>
              <input id={`devis-price-${index}`} aria-label={`Prix HT ligne ${index + 1}`} aria-invalid={errorFieldId === `devis-price-${index}`} aria-describedby={errorFieldId === `devis-price-${index}` ? 'devis-form-error' : undefined} inputMode="decimal" value={line.unitPrice} onChange={(event) => updateLine(index, { unitPrice: event.target.value })} className="min-w-0 rounded-sm border border-border px-2.5 py-2 text-sm" />
              <select aria-label={`TVA ligne ${index + 1}`} value={line.tvaRate} onChange={(event) => updateLine(index, { tvaRate: Number(event.target.value) })} className="min-w-0 rounded-sm border border-border bg-surface px-2 py-2 text-sm">
                {[20, 10, 5.5, 2.1, 0].map((rate) => <option key={rate} value={rate}>{rate.toLocaleString('fr-FR')} %</option>)}
              </select>
              <button type="button" aria-label={`Supprimer la ligne ${index + 1}`} onClick={() => { invalidateDraft(); setLines((current) => current.filter((_, lineIndex) => lineIndex !== index)); }} className="grid h-8 w-8 min-w-0 place-items-center rounded-sm text-error hover:bg-surface"><Trash2 className="h-3.5 w-3.5" /></button>
            </div>
          ))}
        </div>
        <label htmlFor="invoiceconversationcard-notes" className="mt-3 block text-xs text-text-muted">Notes
          <textarea id="invoiceconversationcard-notes" aria-label="Notes du devis" value={notes} onChange={(event) => { invalidateDraft(); setNotes(event.target.value); }} className="mt-1.5 h-20 w-full resize-y rounded-sm border border-border p-2.5 text-sm text-text" />
        </label>
        <div className="mt-3 rounded-md bg-bg p-3 text-right text-xs text-text-muted">
          HT {formatMoney(totals.ht, currency)} · TVA {formatMoney(totals.tax, currency)}
          <strong className="ml-3 text-sm text-text">TTC {formatMoney(totals.ttc, currency)}</strong>
        </div>
        </fieldset>

        {error && <p id="devis-form-error" className="mt-3 text-sm font-semibold text-error" role="alert">{error}</p>}
        {/* B-377 : succès et avertissement ne cohabitent pas ; la première retouche efface le succès. */}
        {hasUnsavedChanges && <p role="status" className="mt-3 rounded-md border border-warning/40 bg-[var(--color-warning-tint)] p-3 text-sm text-warning">Modifications non enregistrées depuis le dernier brouillon.</p>}
        {created && !hasUnsavedChanges && (
          <div role="status" className="mt-3 flex items-start gap-2 rounded-md border border-success/40 bg-[var(--color-success-tint)] p-3 text-sm text-success" data-testid="devis-draft-saved">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span><strong>{numeroAffiche(created.invoice_number)} enregistré comme brouillon.</strong> Aucun PDF n’a été généré et aucun email n’a été envoyé.</span>
          </div>
        )}

        {confirmationSnapshot && (
          <div className="mt-3 rounded-md border border-accent-cyan/30 bg-accent-tint p-3" data-testid="devis-draft-confirmation">
            <div className="flex items-start gap-2 text-xs text-accent">
              <ShieldCheck className="h-4 w-4 shrink-0" />
              <div>
                <strong>{brouillonEnregistre ? `Confirmer la mise à jour de ${numeroAffiche(brouillonEnregistre.invoice_number)}` : 'Confirmer la création du devis brouillon'}</strong>
                <p className="mt-1">Destinataire : {confirmationSnapshot.recipient}</p>
                <p>Montant TTC : {formatMoney(confirmationSnapshot.totalTtc, confirmationSnapshot.request.currency)}</p>
                <p>Valable jusqu’au {formatDate(confirmationSnapshot.request.due_date)}</p>
                <p className="mt-1 font-semibold">{brouillonEnregistre
                  ? 'Cette action met à jour le brouillon. Elle ne génère aucun PDF et n’envoie rien.'
                  : 'Cette action crée un document local. Elle ne génère aucun PDF et n’envoie rien.'}</p>
              </div>
            </div>
            <div className="mt-3 flex justify-end gap-2">
              <button type="button" onClick={() => setConfirmationSnapshot(null)} className="rounded-sm border border-border bg-surface px-3 py-2 text-sm font-semibold text-text">Annuler</button>
              <button type="button" disabled={saving} onClick={() => void confirmCreation()} className="rounded-sm bg-success-fill px-3 py-2 text-sm font-semibold text-success-ink disabled:opacity-60">{saving ? (brouillonEnregistre ? 'Mise à jour…' : 'Création…') : (brouillonEnregistre ? 'Confirmer la mise à jour' : 'Confirmer le brouillon')}</button>
            </div>
          </div>
        )}

        {!confirmationSnapshot && <div className="mt-4 flex justify-end">
          <button type="button" onClick={requestConfirmation} disabled={saving || (created !== null && !hasUnsavedChanges)} className="inline-flex items-center gap-1.5 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink disabled:opacity-60"><FilePlus2 className="h-3.5 w-3.5" />Enregistrer le brouillon</button>
        </div>}
      </section>
    </div>
  );
}

/** D203 : le message du serveur quand il en donne un, sinon le repli. */
function messageDeLApi(err: unknown, repli: string): string {
  return err instanceof Error && err.message.trim() ? err.message : repli;
}

export function InvoiceWorkspaceCanvas({
  contactInitial,
  resource,
  invoiceResource,
  selection,
  onRetry,
  onRetryInvoice,
  onCreateDraft,
  onCreateContact,
  onOpenClassic,
}: {
  resource: ReadResource<InvoiceWorkspaceData>;
  invoiceResource: ReadResource<Invoice> | null;
  selection: InvoiceSelection;
  onRetry: () => void;
  onRetryInvoice: () => void;
  /** B-1412 : `idExistant` met à jour le brouillon déjà enregistré au lieu d'en créer un second. */
  onCreateDraft: (request: CreateInvoiceRequest, idExistant?: string) => Promise<Invoice>;
  onCreateContact: (data: Partial<Contact>) => Promise<Contact>;
  /** Le contact que la coque a déjà à l'écran, s'il y en a un. */
  contactInitial?: string;
  onOpenClassic: () => void;
}) {
  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-border px-5 py-4 pr-16">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-text-muted"><Receipt className="h-3.5 w-3.5" />Devis et factures</div>
        <h2 className="mt-2 text-xl font-bold tracking-[-0.02em] text-text">{selection === 'new-devis' ? 'Nouveau devis brouillon' : 'Détail du document'}</h2>
        {/* B-1390 : la phrase de développeur (« module Facturation existant ») disait d'où venaient les données, pas ce qui se passe. */}
        <p className="mt-1 text-sm text-text-muted">
          {selection === 'new-devis'
            ? 'Le devis reste un brouillon : rien n’est envoyé sans ta confirmation.'
            : 'Le document tel qu’il est enregistré dans Devis et factures.'}
        </p>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        {resource.status === 'loading' ? (
          <StateShell><div className="flex items-center gap-2 text-sm text-text-muted"><Spinner taille="bouton" />Chargement de la facturation…</div></StateShell>
        ) : resource.status === 'error' ? (
          <StateShell><div className="text-center"><AlertCircle className="mx-auto h-5 w-5 text-warning" /><p className="mt-2 text-sm font-semibold text-text">{resource.error}</p><button type="button" onClick={onRetry} className="mt-4 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink">Réessayer</button></div></StateShell>
        ) : selection === 'new-devis' ? (
          <DevisDraftForm data={resource.data} contactInitial={contactInitial} onCreateDraft={onCreateDraft} onCreateContact={onCreateContact} />
        ) : !invoiceResource || invoiceResource.status === 'loading' ? (
          <StateShell><div className="flex items-center gap-2 text-sm text-text-muted"><Spinner taille="bouton" />Chargement du document…</div></StateShell>
        ) : invoiceResource.status === 'error' ? (
          <StateShell><div className="text-center"><AlertCircle className="mx-auto h-5 w-5 text-warning" /><p className="mt-2 text-sm font-semibold text-text">{invoiceResource.error}</p><button type="button" onClick={onRetryInvoice} className="mt-4 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink">Réessayer</button></div></StateShell>
        ) : invoiceResource.status === 'ready' ? (
          <ExistingInvoiceDetail data={resource.data} invoice={invoiceResource.data} />
        ) : (
          <StateShell><div className="text-center"><AlertCircle className="mx-auto h-5 w-5 text-warning" /><p className="mt-2 text-sm font-semibold text-text">Document introuvable</p></div></StateShell>
        )}
      </div>

      <div className="border-t border-border bg-surface p-4">
        <BoutonOuvrirLaVue vue="invoices" onOuvrir={onOpenClassic} />
      </div>
    </div>
  );
}
