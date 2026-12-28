import { libelleStatutPiece } from './statutsFacture';
/**
 * THERESE v2 - Invoice Form
 *
 * Formulaire de creation/edition de facture.
 * Phase 4 - Invoicing
 * US-018 : Conversion devis -> facture + conditions de paiement
 */

import { auCentime, montantsDeLigne } from '../../lib/auCentime';
import { useState, useEffect, useRef, type FormEvent } from 'react';
import { motion } from 'framer-motion';
import { X, Plus, Trash2, Save, FileCheck, AlertTriangle } from '../../lib/icones';
import { createInvoice, updateInvoice, convertDevisToInvoice, updateDevisStatus, type Invoice, type InvoiceLineRequest, listContacts, getContact, type Contact, markInvoicePaid, retirerVersement, listInvoices } from '../../services/api';
import { rangerParNom, toutLeCarnet } from '../../lib/toutLeCarnet';
import { useStatusStore } from '../../stores/statusStore';
import { useBillingProfileStore } from '../../stores/billingProfileStore';
import { montantAvecDevise } from '../../lib/devise';
import { cn } from '../../lib/utils';
import { Z_LAYER } from '../../styles/z-layers';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { useQuestionDAbandonDeModale } from '../../hooks/useQuestionDAbandonDeModale';
import { libellesDeLaPiece } from './libellesPiece';
import { numeroAffiche, pieceEstEmise } from './presentationFacture';
import { useExternalActionConfirmation } from '../app/useExternalActionConfirmation';
import { Button } from '../ui/Button';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { Segments } from '../ui/Segments';
import { Textarea } from '../ui/Textarea';
import { MentionDOrigine } from '../ui/OrigineDocument';
import { ajouterJoursCivils, joursCivilsEntre, localDateKey } from '../../lib/civilDate';

interface InvoiceFormProps {
  invoice: Invoice | null;
  /** Création depuis une facture émise. Seules ses références sont reprises. */
  factureACorriger?: Invoice | null;
  /** B-388 : type ouvert depuis une liste filtrée (devis) */
  defaultDocumentType?: 'devis' | 'facture' | 'avoir';
  onClose: () => void;
  onSave: (invoice: Invoice) => void;
}

interface InvoiceLineInputState {
  quantity: string;
  unit_price_ht: string;
}

/** B-1411 puis B-1428 : arrondi commercial partagé avec le moteur. */
const arrondirAuCentime = auCentime;

const TVA_RATES = [
  { value: 20.0, label: '20 %' },
  { value: 10.0, label: '10 %' },
  { value: 5.5, label: '5,5 %' },
  { value: 2.1, label: '2,1 %' },
  { value: 0.0, label: '0 %' },
  { value: 13, label: '13 %' },
  { value: 8.5, label: '8,5 %' },
  { value: 1.75, label: '1,75 %' },
  { value: 1.05, label: '1,05 %' },
  { value: 0.9, label: '0,9 %' },
];

const CURRENCIES = [
  { value: 'EUR', label: 'EUR (€)' },
  { value: 'CHF', label: 'CHF' },
  { value: 'USD', label: 'USD ($)' },
  { value: 'GBP', label: 'GBP (£)' },
  { value: 'CAD', label: 'CAD (CA$)' },
];

const OPTIONS_TYPE_DOCUMENT = [
  { id: 'devis', label: 'Devis' },
  { id: 'facture', label: 'Facture' },
  { id: 'avoir', label: 'Avoir' },
];

// B-1390 : un devis est masculin, une facture féminine.
const OPTIONS_STATUT_DEVIS = [
  { value: 'draft', label: 'Brouillon' },
  { value: 'sent', label: 'Envoyé' },
  { value: 'accepted', label: 'Accepté' },
  { value: 'refused', label: 'Refusé' },
  { value: 'expired', label: 'Expiré' },
  { value: 'converted', label: 'Converti en facture' },
  { value: 'cancelled', label: 'Annulé' },
];

const OPTIONS_STATUT_FACTURE = [
  { value: 'draft', label: 'Brouillon' },
  { value: 'sent', label: 'Envoyée' },
  { value: 'paid', label: 'Payée' },
  { value: 'overdue', label: 'En retard' },
  { value: 'cancelled', label: 'Annulée' },
];

/** Rattache le bouton d'envoi, rendu hors du bloc défilant, à son formulaire. */
const ID_FORMULAIRE = 'invoice-form';

/** B-1456 : un décimal enregistré se relit avec la virgule (« 33,33 »). */
function formatDecimalInput(value: number) {
  return String(value).replace('.', ',');
}

function isValidDecimalDraft(value: string) {
  return /^\d*([.,]\d*)?$/.test(value);
}

/**
 * B-1400 : « 1 000,50 € » collé dans un prix était refusé en bloc. Espaces
 * (y compris insécables) et symbole euro sont retirés avant validation.
 */
function nettoyerSaisieDecimale(value: string) {
  return value.replace(/[\s\u00a0\u202f€]/g, '');
}

function parseDecimalDraft(value: string) {
  if (!value.trim()) return null;
  const normalized = value.replace(',', '.').trim();
  if (!/^\d*(\.\d*)?$/.test(normalized)) return null;
  const parsed = Number.parseFloat(normalized);
  return Number.isFinite(parsed) ? parsed : null;
}

export function InvoiceForm({ invoice, factureACorriger, onClose, onSave, defaultDocumentType }: InvoiceFormProps) {
  const requestExternalAction = useExternalActionConfirmation();
  const addNotification = useStatusStore((s) => s.addNotification);

  const [contacts, setContacts] = useState<Contact[]>([]);
  const [contactsTronques, setContactsTronques] = useState(false);
  // P0-PROD-2 : garde-fou profil émetteur (raison sociale + SIRET + adresse).
  // État dans un store partagé (pas un useState local) : le formulaire de facture
  // et les Réglages sont deux modales indépendantes qui peuvent rester montées
  // simultanément, donc compléter le profil doit se refléter ici sans remontage.
  const billingMissing = useBillingProfileStore((s) => s.missing);
  const statutLectureProfil = useBillingProfileStore((s) => s.statutLecture);
  const tvaIntraRenseigne = useBillingProfileStore((s) => s.tvaIntraRenseigne);
  const refreshBillingStatus = useBillingProfileStore((s) => s.refresh);
  // En franchise ou en exonération, une ligne neuve commence à 0 % : 20 % serait une TVA due à tort.
  const tauxParDefaut = useBillingProfileStore((s) => (s.sansTva ? 0 : 20.0));
  useEffect(() => {
    void refreshBillingStatus();
  }, [refreshBillingStatus]);
  const [documentType, setDocumentType] = useState<'devis' | 'facture' | 'avoir'>(
    factureACorriger ? 'avoir' : invoice?.document_type || defaultDocumentType || 'facture'
  );
  const source = invoice ?? factureACorriger;
  const [contactId, setContactId] = useState(source?.contact_id || '');
  // P-154 : la facture qu'un avoir corrige, choisie parmi celles du client.
  const [factureOrigineId, setFactureOrigineId] = useState(factureACorriger?.id || invoice?.converted_from_id || '');
  const [facturesDuClient, setFacturesDuClient] = useState<Invoice[]>(factureACorriger ? [factureACorriger] : []);
  const [facturesIncompletes, setFacturesIncompletes] = useState(false);
  useEffect(() => {
    if (factureACorriger) return;
    setFacturesIncompletes(false);
    if (documentType !== 'avoir' || !contactId) { setFacturesDuClient([]); return; }
    let vivant = true;
    async function lireFactures() {
      const filtre = { contact_id: contactId, document_type: 'facture' } as const;
      const factures = new Map<string, Invoice>();
      // La première lecture de /api/invoices rend au plus 50 pièces.
      const taillePage = 50;
      let skip = 0;
      try {
        while (vivant) {
          const page = await listInvoices(skip ? { ...filtre, skip, limit: taillePage } : filtre);
          if (!vivant) return;
          const avant = factures.size;
          for (const piece of page) factures.set(piece.id, piece);
          if (page.length < taillePage) break;
          if (factures.size === avant) {
            setFacturesIncompletes(true);
            break;
          }
          skip += page.length;
        }
      } catch {
        if (vivant) setFacturesIncompletes(true);
      }
      if (vivant) setFacturesDuClient([...factures.values()]);
    }
    void lireFactures();
    return () => { vivant = false; };
  }, [documentType, contactId, factureACorriger]);
  const [currency, setCurrency] = useState(source?.currency || 'EUR');
  const [issueDate, setIssueDate] = useState(
    // B-1413 : date civile locale ; `toISOString()` donnait la veille entre
    // minuit et 2 h à Paris.
    invoice?.issue_date.split('T')[0] || localDateKey(new Date())
  );
  const [dueDate, setDueDate] = useState(() => {
    if (invoice?.due_date) {
      return invoice.due_date.split('T')[0];
    }
    const date = new Date();
    date.setDate(date.getDate() + 30);
    return localDateKey(date);
  });
  // Des dates que la personne a touchées restent à l'envoi ; celles du formulaire sont un délai, qui repart alors du jour même.
  const [datesPosees, setDatesPosees] = useState(false);
  const [status, setStatus] = useState(invoice?.status || 'draft');
  // B-1537 : une facture ou un avoir émis ne repasse pas en brouillon (B-1506,
  // numérotation continue) ; le moteur le refuse, la modale ne le propose plus.
  const pieceEmise = Boolean(invoice && pieceEstEmise(invoice));
  const serie = useBillingProfileStore((s) => s.numerotation);
  // Capturé à l’ouverture de la carte. Une autre fenêtre peut émettre entre-temps.
  const numeroPrevu = invoice && !pieceEmise && documentType !== 'devis' && serie
    ? (invoice.invoice_number === serie.dernier_conservable ? invoice.invoice_number : serie.prochain)
    : null;
  const estSolde = Boolean(invoice?.acomptes_deduits?.length);
  const solde = invoice?.solde && 'empreinte' in invoice.solde ? invoice.solde : null;
  const refusSolde = invoice?.solde && 'erreur' in invoice.solde ? invoice.solde.erreur : null;
  const deductions = estSolde && invoice ? invoice.lines.filter(l => l.total_ttc < 0).map((l, i) => ({
    label: `Déduction ${i + 1}`,
    value: [l.description, invoice.tva_applicable && `TVA ${String(l.tva_rate).replace('.', ',')} %`,
      montantAvecDevise(l.total_ttc, invoice.currency)].filter(Boolean).join(' · '),
  })) : [];
  const [notes, setNotes] = useState(invoice?.notes || '');
  const [clientAddress, setClientAddress] = useState(source?.client_address || '');
  const [clientBillingAddress, setClientBillingAddress] = useState(source?.client_billing_address || '');
  const [serviceDate, setServiceDate] = useState(invoice?.service_date?.split('T')[0] || '');
  const [purchaseOrder, setPurchaseOrder] = useState(invoice?.purchase_order || '');
  const [validiteJours, setValiditeJours] = useState<number | ''>(
    invoice?.validite_jours ?? 30
  );
  const [lines, setLines] = useState<InvoiceLineRequest[]>(
    invoice?.lines.map((line) => ({
      description: line.description,
      quantity: line.quantity,
      unit_price_ht: line.unit_price_ht,
      tva_rate: line.tva_rate,
    })) || [
      { description: '', quantity: 1, unit_price_ht: 0, tva_rate: tauxParDefaut },
    ]
  );
  const [lineInputs, setLineInputs] = useState<InvoiceLineInputState[]>(
    invoice?.lines.map((line) => ({
      quantity: formatDecimalInput(line.quantity),
      unit_price_ht: formatDecimalInput(line.unit_price_ht),
    })) || [
      { quantity: '1', unit_price_ht: '0' },
    ]
  );

  // Le régime arrive après l'ouverture : il corrige seulement les lignes encore vierges.
  const nouvellePiece = !invoice;
  useEffect(() => {
    if (nouvellePiece && tauxParDefaut === 0) {
      setLines((avant) => avant.map((ligne) => (
        !ligne.description && !ligne.unit_price_ht && ligne.tva_rate === 20 ? { ...ligne, tva_rate: 0 } : ligne)));
    }
  }, [nouvellePiece, tauxParDefaut]);

  const [isSaving, setIsSaving] = useState(false);
  const [isConverting, setIsConverting] = useState(false);
  const [showConvertDialog, setShowConvertDialog] = useState(false);
  const [lignesSansDescription, setLignesSansDescription] = useState<number[]>([]);
  // B-1039 : un champ requis manquant se dit dans le pied de la modale. Une
  // notification, en bas à droite, recouvrait entièrement le bouton « Créer ».
  const [erreurValidation, setErreurValidation] = useState<string | null>(null);
  const [montantRecu, setMontantRecu] = useState('');
  const resteDu = invoice?.reste_du ?? invoice?.total_ttc ?? 0;
  const fractionne = invoice?.status === 'partial' || (invoice?.versements?.length ?? 0) > 1;
  const avoirsDeduits = invoice?.avoirs_deduits ?? 0;
  // Dès qu'un versement ou un avoir a compté, la somme à recevoir n'est plus le TTC : la confirmation le détaille.
  const detaillePaiement = fractionne || avoirsDeduits > 0;
  const saisiePaiement = documentType === 'facture' && pieceEmise && invoice?.status !== 'paid' && invoice?.status !== 'cancelled';
  // B-1147 : reprendre la date enregistrée lors d'un aller-retour de statut.
  const [datePaiement, setDatePaiement] = useState(
    () => invoice?.payment_date?.split('T')[0] || localDateKey(new Date()),
  );
  // Lecteur C de la carte c12 : le message restait affiché une fois la saisie
  // corrigée. Il s'efface dès que le client ou une ligne change.
  useEffect(() => {
    setErreurValidation(null);
  }, [contactId, lines, lineInputs]);

  // B-1031 et B-1036 : la modale prend le focus, le retient au Tab, et le rend
  // au déclencheur à la fermeture (création comprise). Échap reste à la pile
  // (B-228) : le piège ne le traite pas.
  const dialogueRef = useRef<HTMLDivElement>(null);
  useDialogFocusTrap(dialogueRef, { active: true });
  // B-1981 : la confirmation est dans le même dialogue. Sans piège propre,
  // Tab depuis « Convertir » revient aux champs masqués par le voile.
  const conversionRef = useRef<HTMLDivElement>(null);
  useDialogFocusTrap(conversionRef, { active: showConvertDialog });

  // B-228 : la modale n'était inscrite NI dans la pile Échap NI dans le
  // panelStore. `consommeEchapUnifie` rendait donc false, la cascade de la coque
  // tombait sur `collapseEmbeddedView()` et démontait le panneau Devis et
  // factures AVEC son enfant — brouillon compris, en une seule pression.
  // Le ref suit le pattern de SignatureEditorModal : sans lui, une identité de
  // `onClose` recréée à chaque rendu réinscrirait un handler par rendu.
  // B-1392 : une saisie modifiée n'est plus jetée sans question (Échap, croix,
  // fond, Annuler) ; intacte, Échap ferme la modale seule, comme avant.
  const saisieCourante = JSON.stringify({
    documentType, contactId, currency, issueDate, dueDate, status, notes, validiteJours, lines, lineInputs,
    clientAddress, clientBillingAddress, serviceDate, purchaseOrder, factureOrigineId,
  });
  const saisieInitiale = useRef(saisieCourante);
  const { abandonDemande, demanderFermeture, continuerSaisie, abandonner } = useQuestionDAbandonDeModale({
    actif: true,
    modifie: saisieCourante !== saisieInitiale.current,
    fermer: onClose,
    // B-1538 : la vue Devis et factures peut être démontée par le store.
    surfaceDuRegistre: true,
    fermerSiIntact: true,
  });
  const continuerSaisieRef = useRef<HTMLButtonElement>(null);
  const annulerRef = useRef<HTMLButtonElement>(null);
  const questionAffichee = useRef(false);
  useEffect(() => {
    if (abandonDemande) {
      questionAffichee.current = true;
      continuerSaisieRef.current?.focus();
    } else if (questionAffichee.current) {
      questionAffichee.current = false;
      annulerRef.current?.focus();
    }
  }, [abandonDemande]);

  // Le dialogue de conversion est une couche AU-DESSUS : la pile étant LIFO, il
  // se ferme le premier et laisse le formulaire ouvert.
  useEffect(() => {
    if (!showConvertDialog) return;
    return pushEscapeHandler(() => setShowConvertDialog(false));
  }, [showConvertDialog]);

  // B-1397 : le focus entre dans la confirmation (sur « Annuler », le choix
  // sûr) et revient au bouton qui l'a ouverte à sa fermeture.
  const annulerConversionRef = useRef<HTMLButtonElement>(null);
  const declencheurConversionRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!showConvertDialog) return;
    declencheurConversionRef.current = document.activeElement as HTMLElement | null;
    annulerConversionRef.current?.focus();
    return () => {
      const declencheur = declencheurConversionRef.current;
      if (declencheur && document.contains(declencheur)) declencheur.focus();
    };
  }, [showConvertDialog]);

  // Charger les contacts
  useEffect(() => {
    void loadContacts(source?.contact_id);
  }, [source?.contact_id]);

  async function loadContacts(clientDeLaPiece?: string) {
    try {
      const carnet = await toutLeCarnet(listContacts);
      const data = rangerParNom(carnet.contacts);
      setContacts(data);
      // Lot F : le devis n'offrait que 50 contacts, puis 200. 0.94 : tout le
      // carnet, par ordre alphabétique ; ce qui manquerait se dit.
      setContactsTronques(carnet.incomplet);
      // B-568 : le client de la pièce en cours d'édition peut être hors de la
      // fenêtre des contacts récents ; on le charge à part pour le proposer,
      // sinon le sélecteur retombait sur « Sélectionner un contact ».
      if (clientDeLaPiece && !data.some((c) => c.id === clientDeLaPiece)) {
        try {
          const client = await getContact(clientDeLaPiece);
          setContacts([client, ...data]);
        } catch (error) {
          console.error('Failed to load invoice contact:', error);
        }
      }
    } catch (error) {
      console.error('Failed to load contacts:', error);
    }
  }

  function addLine() {
    setLines([...lines, { description: '', quantity: 1, unit_price_ht: 0, tva_rate: tauxParDefaut }]);
    setLineInputs([...lineInputs, { quantity: '1', unit_price_ht: '0' }]);
  }

  function removeLine(index: number) {
    setLines(lines.filter((_, i) => i !== index));
    setLineInputs(lineInputs.filter((_, i) => i !== index));
    setLignesSansDescription((prev) =>
      prev.filter((i) => i !== index).map((i) => (i > index ? i - 1 : i)),
    );
  }

  function updateLine(index: number, field: keyof InvoiceLineRequest, value: any) {
    const newLines = [...lines];
    newLines[index] = { ...newLines[index], [field]: value };
    setLines(newLines);
  }

  // B-1393 : la sélection de chaque champ montant, relevée à chaque changement.
  // Une touche refusée laissait le curseur en fin de champ : « 1 » sélectionné
  // puis « -2 » donnait 12. On rend la sélection d'avant.
  const selectionsRef = useRef(new Map<HTMLInputElement, [number, number]>());
  function releverSelection(e: React.SyntheticEvent<HTMLInputElement>) {
    const champ = e.currentTarget;
    selectionsRef.current.set(champ, [champ.selectionStart ?? 0, champ.selectionEnd ?? 0]);
  }

  function updateDecimalLineInput(
    index: number,
    field: keyof InvoiceLineInputState,
    rawValue: string,
    champ?: HTMLInputElement,
  ) {
    const value = nettoyerSaisieDecimale(rawValue);
    if (!isValidDecimalDraft(value)) {
      const avant = champ ? selectionsRef.current.get(champ) : undefined;
      if (champ && avant) {
        requestAnimationFrame(() => champ.setSelectionRange(avant[0], avant[1]));
      }
      return;
    }

    const newInputs = [...lineInputs];
    newInputs[index] = { ...newInputs[index], [field]: value };
    setLineInputs(newInputs);
  }

  function getLineNumericValues(index: number) {
    const quantity = parseDecimalDraft(lineInputs[index]?.quantity ?? '') ?? 0;
    const unitPrice = parseDecimalDraft(lineInputs[index]?.unit_price_ht ?? '') ?? 0;
    return { quantity, unitPrice };
  }

  // B-1411 : l'argent n'a pas de troisième décimale. On arrondit là où le
  // montant naît (la ligne), comme le serveur (`_montants_de_ligne`) et le
  // panneau Facturer (B-017) ; trois lignes de 33,33 € à 20 % affichaient
  // 119,99 € pour une pièce enregistrée à 120,00 €.
  function calculateLineTotals(line: InvoiceLineRequest, index: number) {
    const { quantity, unitPrice } = getLineNumericValues(index);
    // B-1518 : une pièce sans TVA applicable a TTC = HT, comme le moteur et
    // le PDF ; appliquer le taux des lignes affichait un TTC inexistant.
    const { ht, ttc } = montantsDeLigne(quantity, unitPrice, line.tva_rate, invoice?.tva_applicable !== false);
    return { totalHT: ht, totalTTC: ttc };
  }

  function calculateInvoiceTotals() {
    if (estSolde && invoice) {
      return { subtotalHT: invoice.subtotal_ht, totalTax: invoice.total_tax, totalTTC: invoice.total_ttc };
    }
    let subtotalHT = 0;
    let sommeTTC = 0;

    for (const [index, line] of lines.entries()) {
      const { totalHT, totalTTC } = calculateLineTotals(line, index);
      subtotalHT += totalHT;
      sommeTTC += totalTTC;
    }

    subtotalHT = arrondirAuCentime(subtotalHT);
    const totalTTC = arrondirAuCentime(sommeTTC);
    // La TVA se déduit du TTC et du HT, comme côté serveur.
    const totalTax = arrondirAuCentime(totalTTC - subtotalHT);

    return { subtotalHT, totalTax, totalTTC };
  }

  function lignesValidees() {
      if (!contactId) {
        setErreurValidation('Sélectionne un contact.');
        dialogueRef.current?.querySelector<HTMLElement>('#contact')?.focus();
        return null;
      }

      if (estSolde) return [];
      if (lines.length === 0) {
        setErreurValidation('Ajoute au moins une ligne de facturation.');
        return null;
      }

      // B-1493 : la borne ne vaut que pour une validité saisie. Les attributs
      // natifs min/max bloquaient aussi un devis existant hors bornes (reçu du
      // moteur, qui les accepte) quand on ne changeait que ses notes.
      if (documentType === 'devis') {
        const validiteSaisie = validiteJours !== (invoice?.validite_jours ?? 30);
        const datesModifiees = issueDate !== invoice?.issue_date.split('T')[0] || dueDate !== invoice?.due_date.split('T')[0];
        if (datesModifiees && dueDate <= issueDate) {
          setErreurValidation('La fin de validité doit être après la date d’émission.');
          dialogueRef.current?.querySelector<HTMLElement>('#dueDate')?.focus();
          return null;
        }
        if (validiteSaisie && (validiteJours === '' || validiteJours < 1 || validiteJours > 365)) {
          setErreurValidation('Choisis une validité entre 1 et 365 jours.');
          dialogueRef.current?.querySelector<HTMLElement>('#validiteJours')?.focus();
          return null;
        }
      }

      // BUG-132 : une ligne par défaut existe mais sans description -> ne pas
      // afficher « ajoute une ligne » (trompeur), viser le vrai champ manquant.
      // Chaque ligne vide est marquée ; la notification ne part que si toutes
      // le sont (état maquette `nouveau` : ligne remplie + ligne vide).
      const vides = lines
        .map((line, index) => (line.description.trim() ? -1 : index))
        .filter((index) => index >= 0);
      if (vides.length > 0) {
        setLignesSansDescription(vides);
        if (vides.length === lines.length) {
          setErreurValidation('Renseigne la description d’au moins une ligne.');
        }
        document.getElementById(`invoiceform-description-${vides[0]}`)?.focus();
        return null;
      }
      setLignesSansDescription([]);
      setErreurValidation(null);

      const normalizedLines = lines.map((line, index) => {
        const quantity = parseDecimalDraft(lineInputs[index]?.quantity ?? '');
        const unitPrice = parseDecimalDraft(lineInputs[index]?.unit_price_ht ?? '');
        return {
          ...line,
          quantity,
          unit_price_ht: unitPrice,
        };
      });

      // B-1068 : même règle que « Champ requis » (B-1039), le message vit dans le pied.
      if (normalizedLines.some((line) => line.quantity === null || line.unit_price_ht === null)) {
        setErreurValidation('Saisis des nombres valides pour les quantités et montants.');
        return null;
      }

      if (normalizedLines.some((line) => line.quantity! <= 0 || line.unit_price_ht! < 0)) {
        setErreurValidation('Saisis une quantité strictement positive et un prix positif ou nul.');
        return null;
      }

      // À ce stade, null est exclu par les guards ci-dessus
      return normalizedLines.map((line) => ({
        ...line,
        quantity: line.quantity as number,
        unit_price_ht: line.unit_price_ht as number,
      }));
    }

    function donneesDuFormulaire(validLines: InvoiceLineRequest[], statut?: string) {
      return {
        contact_id: contactId,
        document_type: documentType,
        currency,
        issue_date: issueDate,
        due_date: dueDate,
        echeance_choisie: documentType !== 'facture' ? undefined : datesPosees || (invoice ? undefined : false),
        client_address: clientAddress || contacts.find((c) => c.id === contactId)?.address || null,
        client_billing_address: clientBillingAddress || null,
        service_date: serviceDate || null,
        purchase_order: purchaseOrder || null,
        ...(estSolde ? {} : { lines: validLines }),
        notes: notes || undefined,
        status: statut,
        validite_jours: documentType === 'devis' && validiteJours !== '' ? validiteJours : undefined,
        converted_from_id: documentType === 'avoir' ? (factureOrigineId || null) : undefined,
      };
    }

    // B-1864 : les actions rapides portaient sur la pièce stockée. Comme
    // « Mettre à jour » avant un paiement, les retouches partent d'abord.
    const formulaireModifie = Boolean(invoice) && !pieceEmise && saisieCourante !== saisieInitiale.current;

    function montantDesActions() {
      if (!invoice) return montantAvecDevise(0, currency);
      if (formulaireModifie) return montantAvecDevise(calculateInvoiceTotals().totalTTC, currency);
      return montantAvecDevise(invoice.total_ttc, invoice.currency);
    }

    function retouchesPretes() {
      if (!formulaireModifie) return true;
      return lignesValidees() !== null;
    }

    async function enregistrerRetouchesAvantAction() {
      if (!invoice || !formulaireModifie) return true;
      const validLines = lignesValidees();
      if (!validLines) return false;
      try {
        await updateInvoice(invoice.id, donneesDuFormulaire(validLines, undefined));
        return true;
      } catch (error) {
        const msg = error instanceof Error ? error.message : 'Erreur lors de la sauvegarde';
        addNotification({ type: 'error', title: 'Erreur', message: msg });
        return false;
      }
    }

  function numeroIndisponible() {
    if (numeroPrevu || statutLectureProfil === 'lu') return false;
    setErreurValidation('Impossible de vérifier le numéro de facture. Réessaie avant de confirmer l’émission.');
    void refreshBillingStatus();
    return true;
  }

  /** L'échéance qui sera imprimée : une date choisie reste, un délai repart du jour de l'envoi (même règle que le moteur). */
  function echeanceALEnvoi() {
    const aujourdhui = localDateKey(new Date());
    const delai = joursCivilsEntre(issueDate, dueDate) ?? 0;
    const choisie = datesPosees || Boolean(invoice?.echeance_choisie);
    if (choisie) return dueDate > aujourdhui ? dueDate : aujourdhui;
    return ajouterJoursCivils(aujourdhui, delai);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (abandonDemande || invoice?.anomalie) return;

    // B-1677 : une pièce émise est figée (B-1614) ; seul son statut part,
    // ses lignes désactivées ne se valident plus (une ligne héritée à
    // 0,5 jour ou sans description bloquait tout changement de statut).
    const validLines = pieceEmise ? [] : lignesValidees();
    if (validLines === null) return;

    const passagePaye = invoice && invoice.status !== 'paid' && status === 'paid';
    if (saisiePaiement && (montantRecu || (passagePaye && detaillePaiement))) {
      handleMarkPaid();
      return;
    }
    if (passagePaye && (!datePaiement || datePaiement > localDateKey(new Date()))) {
      setErreurValidation('Indique une date passée ou celle d’aujourd’hui.');
      return;
    }

    // B-1492 : en modification, le statut part dès qu'il a changé, brouillon
    // compris (« draft » n'était jamais envoyé : le retour au brouillon était
    // ignoré en silence) ; à la création, le moteur pose déjà le brouillon.
    const data = donneesDuFormulaire(
      validLines,
      (invoice ? status !== invoice.status : status !== 'draft') ? status : undefined,
    );

    const persistInvoice = async () => {
      setIsSaving(true);

      try {
        let savedInvoice: Invoice;

        if (invoice) {
          // Mise a jour
          if (passagePaye) {
            // B-1147 : la commande de paiement conserve la date saisie.
            // Les retouches du brouillon sont sauvées avant son émission.
            if (!pieceEmise) await updateInvoice(invoice.id, { ...data, status: undefined });
            savedInvoice = numeroPrevu
              ? await markInvoicePaid(invoice.id, datePaiement, { numero_attendu: numeroPrevu })
              : await markInvoicePaid(invoice.id, datePaiement);
          } else {
            // B-1614 : une pièce émise est figée ; seul son statut part.
            savedInvoice = await updateInvoice(
              invoice.id,
              pieceEmise ? { status: status !== invoice.status ? status : undefined }
                : premiereEmission && numeroPrevu ? { ...data, numero_attendu: numeroPrevu } : data,
            );
          }
          addNotification({ type: 'success', title: libellesDeLaPiece(documentType).misAJour, message: numeroAffiche(savedInvoice.invoice_number) });
        } else {
          // Creation
          savedInvoice = await createInvoice({ ...data, lines: validLines });
          addNotification({ type: 'success', title: libellesDeLaPiece(documentType).cree, message: numeroAffiche(savedInvoice.invoice_number) });
        }

        onSave(savedInvoice);
      } catch (error) {
        if (numeroPrevu) void refreshBillingStatus();
        console.error('Failed to save invoice:', error);
        const msg = error instanceof Error ? error.message : 'Erreur lors de la sauvegarde';
        addNotification({ type: 'error', title: 'Erreur', message: msg });
      } finally {
        setIsSaving(false);
      }
    };

    const premiereEmission = documentType !== 'devis' && !pieceEmise
      && (status === 'sent' || status === 'overdue' || status === 'paid');
    const sensitiveStatusChange = invoice
      && invoice.status !== status
      && (premiereEmission || status === 'paid' || status === 'accepted' || status === 'refused');
    if (sensitiveStatusChange) {
      if (premiereEmission && numeroIndisponible()) return;
      const statusLabel = libelleStatutPiece(status, documentType, invoice.envoi_non_confirme);
      requestExternalAction({
        title: `Confirmer le passage au statut « ${statusLabel} »`,
        description: premiereEmission
          ? 'Après confirmation, la pièce sera émise avec son numéro définitif. Aucun mail ne sera envoyé.'
          : 'La mise à jour du document ne sera enregistrée qu’après ta confirmation.',
        confirmLabel: 'Confirmer le changement de statut',
        details: [
          { label: 'Document', value: premiereEmission && numeroPrevu ? numeroPrevu : numeroAffiche(invoice.invoice_number) },
          { label: 'Statut actuel', value: libelleStatutPiece(invoice.status, invoice.document_type, invoice.envoi_non_confirme) },
          { label: 'Nouveau statut', value: statusLabel },
          ...(passagePaye ? [{
            label: documentType === 'avoir' ? 'Date du remboursement' : 'Date du paiement',
            value: datePaiement.split('-').reverse().join('/'),
          }] : []),
          ...(premiereEmission && documentType === 'facture' && !passagePaye
            ? [{ label: 'Échéance', value: echeanceALEnvoi().split('-').reverse().join('/') }] : []),
          ...deductions,
          { label: 'Montant TTC', value: montantAvecDevise(totalTTC, currency) },
        ],
      }, persistInvoice);
      return;
    }

    await persistInvoice();
  }

  function handleMarkPaid() {
    if (!invoice) return;
    const estAvoir = invoice.document_type === 'avoir';
    const aujourdhui = localDateKey(new Date());
    if (!datePaiement || datePaiement > aujourdhui) {
      addNotification({ type: 'error', title: estAvoir ? 'Date du remboursement' : 'Date du paiement', message: 'Indique une date passée ou celle d’aujourd’hui.' });
      return;
    }
    if (!retouchesPretes() || (!pieceEmise && numeroIndisponible())) return;
    const saisi = montantRecu.trim().replace(',', '.');
    const montant = saisi ? Number(saisi) : resteDu;
    if (saisiePaiement && montantRecu && (!/^\d+(?:\.\d{1,2})?$/.test(saisi) || montant <= 0 || montant > resteDu)) {
      setErreurValidation(`Indique un montant positif de ${montantAvecDevise(resteDu, currency)} au maximum, au centime près.`);
      return;
    }
    const versement = saisiePaiement && (montantRecu || detaillePaiement)
      ? { montant, reste_attendu: resteDu } : null;
    const apres = arrondirAuCentime(resteDu - montant);
    const partiel = Boolean(versement && apres > 0);
    const [annee, mois, jour] = datePaiement.split('-');
    // P-138 : un brouillon n'a jamais été émis ; le marquer payé se signale.
    const brouillon = invoice.status === 'draft';

    requestExternalAction({
      title: estAvoir ? 'Confirmer le remboursement de l’avoir' : 'Confirmer le paiement de la facture',
      description: estAvoir
        ? brouillon
          ? 'Cet avoir est encore un brouillon : il n’a jamais été émis. La confirmation le marque remboursé à la date indiquée.'
          : 'Cette action changera le statut de l’avoir et enregistrera sa date de remboursement.'
        : brouillon
          ? 'Cette facture est encore un brouillon : elle n’a jamais été émise. La confirmation la marque payée à la date indiquée.'
          : 'Le paiement sera enregistré sur cette facture. Aucun virement ne sera effectué.',
      confirmLabel: estAvoir ? 'Confirmer le remboursement' : 'Confirmer le paiement',
      details: [
        { label: estAvoir ? 'Avoir' : 'Facture', value: numeroPrevu ?? numeroAffiche(invoice.invoice_number) },
        ...deductions,
        { label: 'Montant TTC', value: montantDesActions() },
        { label: estAvoir ? 'Date du remboursement' : 'Date du paiement', value: `${jour}/${mois}/${annee}` },
        ...(versement ? [
          ...(avoirsDeduits > 0 ? [{ label: 'Avoir déduit', value: montantAvecDevise(avoirsDeduits, currency) }] : []),
          { label: 'Reste dû avant', value: montantAvecDevise(resteDu, currency) },
          { label: 'Montant reçu', value: montantAvecDevise(montant, currency) },
          { label: 'Reste dû après', value: montantAvecDevise(apres, currency) },
        ] : []),
        { label: 'Nouveau statut', value: libelleStatutPiece(partiel ? 'partial' : 'paid', invoice.document_type) },
      ],
    }, async () => {
      if (!(await enregistrerRetouchesAvantAction())) return;
      try {
        const precision = versement ?? (numeroPrevu ? { numero_attendu: numeroPrevu } : null);
        const updatedInvoice = precision
          ? await markInvoicePaid(invoice.id, datePaiement, precision)
          : await markInvoicePaid(invoice.id, datePaiement);
        if (updatedInvoice.status === 'partial' && updatedInvoice.reste_du != null) {
          addNotification({ type: 'success', title: 'Paiement enregistré',
            message: `Reste dû sur ${numeroAffiche(updatedInvoice.invoice_number)} : ${montantAvecDevise(updatedInvoice.reste_du, currency)}` });
          onSave(updatedInvoice);
          return;
        }
        addNotification({ type: 'success', title: estAvoir ? 'Avoir remboursé' : 'Facture payée', message: estAvoir
          ? `L’avoir ${numeroAffiche(updatedInvoice.invoice_number)} est marqué remboursé.`
          : `La facture ${numeroAffiche(updatedInvoice.invoice_number)} est marquée payée.` });
        onSave(updatedInvoice);
      } catch (error) {
        if (numeroPrevu) void refreshBillingStatus();
        console.error('Failed to mark paid:', error);
        addNotification({
          type: 'error',
          title: estAvoir ? 'Impossible de marquer comme remboursé' : 'Impossible de marquer comme payée',
          message: error instanceof Error ? error.message : undefined,
        });
      }
    });
  }

  // Une erreur de saisie, un chèque revenu impayé : seul le dernier paiement noté se retire.
  function handleRetirerVersement() {
    const versements = invoice?.versements ?? [];
    const dernier = versements.at(-1);
    if (!invoice || !dernier) return;
    const recus = versements.slice(0, -1).reduce((somme, v) => somme + v.montant, 0);
    const apres = Math.max(0, arrondirAuCentime(invoice.total_ttc - avoirsDeduits - recus));
    requestExternalAction({
      title: 'Retirer ce paiement ?',
      description: 'Aucun argent ne bouge : seul ce qui est noté ici change.',
      confirmLabel: 'Retirer le paiement',
      details: [
        { label: 'Facture', value: numeroAffiche(invoice.invoice_number) },
        { label: 'Paiement noté', value: `${montantAvecDevise(dernier.montant, invoice.currency)} le ${dernier.date.split('-').reverse().join('/')}` },
        { label: 'Reste dû avant', value: montantAvecDevise(resteDu, invoice.currency) },
        { label: 'Reste dû après', value: montantAvecDevise(apres, invoice.currency) },
      ],
    }, async () => {
      try {
        const modifiee = await retirerVersement(invoice.id, dernier);
        addNotification({ type: 'success', title: 'Paiement retiré',
          message: `Reste dû sur ${numeroAffiche(modifiee.invoice_number)} : ${montantAvecDevise(modifiee.reste_du ?? apres, invoice.currency)}` });
        onSave(modifiee);
      } catch (error) {
        addNotification({ type: 'error', title: 'Impossible de retirer ce paiement', message: error instanceof Error ? error.message : undefined });
      }
    });
  }

  function handleDevisStatus(nextStatus: 'accepted' | 'refused') {
    if (!invoice || !retouchesPretes()) return;

    const accepted = nextStatus === 'accepted';
    requestExternalAction({
      title: accepted ? 'Confirmer l’acceptation du devis' : 'Confirmer le refus du devis',
      description: `Cette action changera le statut du devis en « ${accepted ? 'Accepté' : 'Refusé'} ».`,
      confirmLabel: accepted ? 'Confirmer l’acceptation' : 'Confirmer le refus',
      details: [
        { label: 'Devis', value: numeroAffiche(invoice.invoice_number) },
        { label: 'Montant TTC', value: montantDesActions() },
        { label: 'Nouveau statut', value: accepted ? 'Accepté' : 'Refusé' },
      ],
    }, async () => {
      if (!(await enregistrerRetouchesAvantAction())) return;
      try {
        const updated = await updateDevisStatus(invoice.id, nextStatus);
        addNotification({
          type: 'success',
          title: accepted ? 'Devis accepté' : 'Devis refusé',
          message: numeroAffiche(invoice.invoice_number),
        });
        onSave(updated);
      } catch (err) {
        addNotification({ type: 'error', title: 'Erreur', message: String(err) });
      }
    });
  }

  async function handleConvertToInvoice() {
    if (!invoice) return;
    setIsConverting(true);
    setShowConvertDialog(false);

    try {
      if (!(await enregistrerRetouchesAvantAction())) return;
      const newInvoice = await convertDevisToInvoice(invoice.id, {
        payment_terms: '30 jours',
        payment_method: 'Virement bancaire',
        ...(solde ? { solde_attendu: solde.empreinte } : {}),
      });
      addNotification({
        type: 'success',
        title: 'Devis converti en facture',
        message: `Facture ${numeroAffiche(newInvoice.invoice_number)} créée à partir du devis ${numeroAffiche(invoice.invoice_number)}`,
      });
      onSave(newInvoice);
    } catch (error) {
      console.error('Failed to convert devis:', error);
      const msg = error instanceof Error ? error.message : 'Erreur lors de la conversion';
      addNotification({ type: 'error', title: 'Conversion échouée', message: msg });
    } finally {
      setIsConverting(false);
    }
  }

  // Peut-on convertir ce devis ?
  const canConvert = invoice
    && invoice.document_type === 'devis'
    && invoice.status !== 'converted'
    && invoice.status !== 'cancelled';

  const { subtotalHT, totalTax, totalTTC } = calculateInvoiceTotals();

  const nomContact = (contact: Contact) =>
    [contact.first_name, contact.last_name].filter(Boolean).join(' ')
    || contact.company
    || contact.email
    || contact.id;

  const titreFormulaire = invoice
    ? `${invoice.anomalie ? 'Consulter' : 'Modifier'} ${numeroAffiche(invoice.invoice_number)}`
    : documentType === 'devis'
      ? 'Nouveau devis'
      : documentType === 'avoir'
        ? 'Nouvel avoir'
        : 'Nouvelle facture';

  const bandeauProfil = 'flex items-start gap-3 p-3 rounded-md bg-[var(--color-warning-tint)] border border-warning/30 text-warning';

  return (
    <div
      className={`fixed inset-0 ${Z_LAYER.MODAL_NESTED} flex items-center justify-center`}
      onClick={demanderFermeture}
    >
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="absolute inset-0 bg-black/60"
      />

      <motion.div
        ref={dialogueRef}
        role="dialog"
        aria-modal="true"
        aria-label={titreFormulaire}
        initial={{ opacity: 0, scale: 0.95 }}
        animate={{ opacity: 1, scale: 1 }}
        exit={{ opacity: 0, scale: 0.95 }}
        transition={{ duration: 0.2 }}
        className={cn(
          'relative w-full max-w-4xl max-h-[90vh] mx-4',
          'bg-surface border border-border rounded-md shadow-sm',
          'overflow-hidden flex flex-col',
        )}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-6 py-4 border-b border-border">
          <h2 className="font-editorial text-lg font-semibold text-text">{titreFormulaire}</h2>
          <Button variant="ghost" size="icon" type="button" aria-label="Fermer" onClick={demanderFermeture}>
            <X className="h-[18px] w-[18px]" />
          </Button>
        </div>

        {/* B-011 : la barre d'actions vit HORS du bloc défilant, à dessein. Le
            bouton d'envoi était donc orphelin (`.form === null`) : Entrée ne
            soumettait rien, les six champs `required` n'étaient jamais évalués
            et `onSubmit` était du code mort. L'attribut `form` rattache le
            bouton sans rien déplacer à l'écran. */}
        <form id={ID_FORMULAIRE} onSubmit={handleSubmit} className="flex-1 overflow-y-auto p-6 space-y-6">
          <MentionDOrigine documents={invoice?.documents_d_origine} />
          {billingMissing && billingMissing.length > 0 && (
            <div className={bandeauProfil}>
              <AlertTriangle className="h-[18px] w-[18px] shrink-0 mt-0.5" />
              <p className="text-sm">
                Infos de ta société incomplètes ({billingMissing.join(', ')}). Une facture sans ces
                informations n'est pas conforme. Complète-les dans Réglages &gt; Profil avant de
                générer le PDF.
              </p>
            </div>
          )}

          {/* P-136 : service-public.fr F31808 (vérifié le 11 août 2026) : le numéro
              de TVA du vendeur figure sur la facture, sauf montant total HT
              inférieur ou égal à 150 €. Avertissement, pas blocage. */}
          {tvaIntraRenseigne === false
            && (documentType === 'facture' || documentType === 'avoir')
            && lines.some((l) => Number(l.tva_rate) > 0)
            && calculateInvoiceTotals().subtotalHT > 150 && (
            <div className={bandeauProfil} data-testid="invoiceform-tva-intra">
              <AlertTriangle className="h-[18px] w-[18px] shrink-0 mt-0.5" />
              <p className="text-sm">
                Ton numéro de TVA intracommunautaire n’est pas renseigné (Réglages &gt; Profil). Il
                doit figurer sur une facture avec TVA de plus de 150 € HT.
              </p>
            </div>
          )}

          {statutLectureProfil === 'illisible' && (
            <div role="alert" className={bandeauProfil}>
              <AlertTriangle className="h-[18px] w-[18px] shrink-0 mt-0.5" />
              <p className="text-sm">
                Impossible de vérifier les infos de ta société pour le moment. Elles ne sont
                peut-être pas complètes : ouvre Réglages &gt; Profil avant de générer le PDF.
              </p>
            </div>
          )}

          {invoice?.anomalie && (
            <p role="alert" className={bandeauProfil}>
              {invoice.anomalie} Cette facture reste en lecture seule.
            </p>
          )}
          {pieceEmise && !invoice?.anomalie && (
            <p className="rounded-md border border-border bg-surface-2 p-3 text-sm text-text">
              Pièce émise : son contenu est figé (numérotation continue). Seul son statut change ;
              {' '}{documentType === 'avoir'
                ? 'Demande à ton expert-comptable comment établir le document rectificatif adapté.'
                : 'Pour la corriger, émets un avoir.'}
            </p>
          )}

          {factureACorriger ? (
            <p tabIndex={-1} data-dialog-autofocus className="text-sm text-text">
              Avoir pour la facture {numeroAffiche(factureACorriger.invoice_number)} de {factureACorriger.contact_name || 'ce client'}.
              Indique les lignes à corriger. Seul un brouillon sera créé.
            </p>
          ) : !invoice && (
            <div className="space-y-1.5">
              {/* `Segments` n'expose son `label` qu'en `aria-label` : sans ce
                  <span>, Devis / Facture / Avoir restaient le seul champ du
                  formulaire sans intitulé lisible. Motif du § 2 du design. */}
              <span className="block text-sm font-semibold text-text">Type de document</span>
              <Segments
                label="Type de document"
                valeur={documentType}
                // B-1370 (Zoé, cycle 13) : le premier champ, pas la croix.
                focusInitial
                options={OPTIONS_TYPE_DOCUMENT}
                onChange={(id) => {
                  setDocumentType(id as 'devis' | 'facture' | 'avoir');
                  if (id === 'devis' && validiteJours !== '') setDueDate(ajouterJoursCivils(issueDate, validiteJours));
                }}
              />
            </div>
          )}

          <div className="grid grid-cols-2 gap-4">
            <div>
              <FormField label="Client *" htmlFor="contact">
                <Select
                  id="contact"
                  // B-1370 : en modification, le client est le premier champ ;
                  // B-1614 : sur une pièce émise (figée), c'est le statut.
                  data-dialog-autofocus={invoice && !pieceEmise ? true : undefined}
                  value={contactId}
                  onChange={(e) => {
                    setContactId(e.target.value);
                    setClientAddress(contacts.find((c) => c.id === e.target.value)?.address || '');
                    setClientBillingAddress('');
                    // B-1865 : la facture d'origine appartient au client choisi.
                    setFacturesDuClient([]);
                    setFactureOrigineId('');
                  }}
                  disabled={pieceEmise || !!factureACorriger || estSolde || Boolean(invoice?.acompte_sur_id)}
                  required
                  options={[
                    { value: '', label: 'Sélectionner un contact' },
                    ...contacts.map((contact) => ({ value: contact.id, label: nomContact(contact) })),
                  ]}
                />
              </FormField>
              {contactsTronques && (
                <p role="alert" className="mt-1 text-sm text-warning">
                  Liste incomplète : seuls les {contacts.length} contacts les plus récents
                  sont proposés.
                </p>
              )}
            </div>

            {/* B-1439 : le moteur crée toujours un brouillon. À la création, un
                sélecteur de statut promettait ce qu'il ignore. */}
            {invoice?.anomalie ? (
              <div>
                <p className="text-sm font-medium text-text">Statut</p>
                <p className="mt-1 text-sm text-warning">À vérifier</p>
              </div>
            ) : invoice ? (
              <FormField label="Statut" htmlFor="status">
                <Select
                  id="status"
                  data-dialog-autofocus={pieceEmise ? true : undefined}
                  value={status}
                  onChange={(e) => setStatus(e.target.value as typeof status)}
                  options={(fractionne
                    ? (invoice.status === 'partial' ? [{ value: 'partial' }, { value: 'paid' }] : [{ value: 'paid' }])
                    : documentType === 'devis' ? OPTIONS_STATUT_DEVIS : OPTIONS_STATUT_FACTURE).map(
                    (option) => ({
                      ...option,
                      label: libelleStatutPiece(option.value, documentType, invoice.envoi_non_confirme),
                    }),
                  ).filter(
                    (option) => {
                      if (pieceEmise && option.value === 'draft') return false;
                      // B-1671 : une facture ou un avoir émis ne propose plus Annulée.
                      // Une pièce déjà annulée garde cette valeur à l'écran, sans
                      // la proposer dès qu'on en sort.
                      if (pieceEmise && option.value === 'cancelled' && status !== 'cancelled') return false;
                      return true;
                    },
                  )}
                />
              </FormField>
            ) : (
              <div>
                <p className="text-sm font-medium text-text">Statut</p>
                <p className="mt-1 text-sm text-text-muted">
                  {documentType === 'devis' ? 'Le devis naît en brouillon' : 'La pièce naît en brouillon'} ;
                  son statut change quand tu l’envoies ou l’encaisses.
                </p>
              </div>
            )}

            <FormField label="Devise" htmlFor="currency">
              <Select
                id="currency"
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
                disabled={pieceEmise || !!factureACorriger || estSolde || Boolean(invoice?.acompte_sur_id)}
                options={CURRENCIES}
              />
            </FormField>

            <FormField label="Adresse du destinataire" htmlFor="invoice-client-address" description="Obligatoire pour générer le PDF. L’adresse de la fiche contact est reprise si ce champ reste vide.">
              <Textarea id="invoice-client-address" value={clientAddress} onChange={(e) => setClientAddress(e.target.value)} disabled={pieceEmise} />
            </FormField>
            <FormField label="Adresse de facturation distincte" htmlFor="invoice-client-billing-address" description="Seulement si elle est différente de l’adresse du client.">
              <Textarea id="invoice-client-billing-address" value={clientBillingAddress} onChange={(e) => setClientBillingAddress(e.target.value)} disabled={pieceEmise} />
            </FormField>
            <FormField label="Date de livraison ou de prestation" htmlFor="invoice-service-date" description="À renseigner si la date effective diffère de la date d’émission.">
              <Input type="date" id="invoice-service-date" value={serviceDate} onChange={(e) => setServiceDate(e.target.value)} disabled={pieceEmise} />
            </FormField>
            <FormField label="Numéro du bon de commande" htmlFor="invoice-purchase-order" description="À renseigner si le client en a établi un.">
              <Input id="invoice-purchase-order" value={purchaseOrder} onChange={(e) => setPurchaseOrder(e.target.value)} disabled={pieceEmise} />
            </FormField>
            <FormField label="Date d'émission *" htmlFor="issueDate">
              <Input
                type="date"
                id="issueDate"
                value={issueDate}
                onChange={(e) => {
                  const date = e.target.value;
                  setIssueDate(date);
                  setDatesPosees(true);
                  if (documentType === 'devis' && validiteJours !== '') setDueDate(ajouterJoursCivils(date, validiteJours));
                }}
                disabled={pieceEmise}
                required
              />
            </FormField>

            <FormField label={documentType === 'devis' ? 'Valable jusqu’au *' : "Date d'échéance *"} htmlFor="dueDate">
              <Input
                type="date"
                id="dueDate"
                value={dueDate}
                onChange={(e) => {
                  const date = e.target.value;
                  setDueDate(date);
                  setDatesPosees(true);
                  if (documentType === 'devis') setValiditeJours(joursCivilsEntre(issueDate, date) ?? '');
                }}
                disabled={pieceEmise}
                required
              />
            </FormField>

            {documentType === 'avoir' && (
              <FormField label="Facture d’origine" htmlFor="factureOrigine" description={factureACorriger
                ? 'Le PDF citera le numéro et la date de cette facture.'
                : 'Choisis la facture que cet avoir corrige avant de l’émettre ; le PDF cite son numéro et sa date.'}>
                <Select
                  id="factureOrigine"
                  value={factureOrigineId}
                  onChange={(e) => setFactureOrigineId(e.target.value)}
                  disabled={pieceEmise || !!factureACorriger}
                  options={[
                    { value: '', label: 'À choisir avant émission' },
                    ...facturesDuClient
                      .filter((f) => (
                        pieceEstEmise(f)
                        && !f.invoice_number.startsWith('PROV-')
                      ))
                      .map((f) => ({
                        value: f.id,
                        label: `${numeroAffiche(f.invoice_number)} du ${new Date(f.issue_date).toLocaleDateString('fr-FR')}`,
                      })),
                  ]}
                />
                {facturesIncompletes && (
                  <p role="alert" className="text-sm text-warning">Impossible de lire toutes les factures. La liste est incomplète.</p>
                )}
              </FormField>
            )}

            {documentType === 'devis' && (
              <FormField label="Validité (jours)" htmlFor="validiteJours">
                <Input
                  type="number"
                  id="validiteJours"
                  value={validiteJours}
                  onChange={(e) => {
                    const jours = e.target.valueAsNumber;
                    setValiditeJours(Number.isInteger(jours) ? jours : '');
                    if (Number.isInteger(jours) && jours > 0) setDueDate(ajouterJoursCivils(issueDate, jours));
                  }}
                  disabled={pieceEmise}
                />
              </FormField>
            )}
          </div>

          {/* B-1614 : lignes et notes d'une pièce émise sont figées. */}
          <fieldset disabled={pieceEmise} className="m-0 min-w-0 space-y-6 border-0 p-0">
          {estSolde && invoice ? (
            <div className="space-y-2 text-sm tabular-nums">
              <h3 className="font-semibold">Facture de solde</h3>
              {invoice.lines.map(l => (
                <div key={l.id} className="flex flex-wrap justify-between gap-2">
                  <span>{l.description}{invoice.tva_applicable && ` · TVA ${String(l.tva_rate).replace('.', ',')} %`}</span>
                  <span>{montantAvecDevise(l.total_ttc, invoice.currency)} TTC</span>
                </div>
              ))}
            </div>
          ) : <div>
            <p className="text-sm font-medium text-text mb-3">Lignes de facturation *</p>
            {/* B-1387 (Nathalie, cycle 13) : en disposition automatique, les
                champs numériques gardaient leur largeur naturelle et la
                description tombait à 61 px à 125 %. Colonnes numériques en
                rem (elles suivent la taille du texte), description au reste. */}
            <table className="w-full table-fixed border-collapse">
              <colgroup>
                <col />
                <col className="w-24" />
                <col className="w-28" />
                <col className="w-36" />
                <col className="w-28" />
                <col className="w-14" />
              </colgroup>
              <thead>
                <tr>
                  <th className="text-left text-xs font-semibold text-text-muted px-2 py-2 border-b border-border tracking-wide">Description</th>
                  <th className="text-left text-xs font-semibold text-text-muted px-2 py-2 border-b border-border tracking-wide">Quantité</th>
                  <th className="text-left text-xs font-semibold text-text-muted px-2 py-2 border-b border-border tracking-wide">Prix HT</th>
                  <th className="text-left text-xs font-semibold text-text-muted px-2 py-2 border-b border-border tracking-wide">TVA</th>
                  <th className="text-left text-xs font-semibold text-text-muted px-2 py-2 border-b border-border tracking-wide">Total HT</th>
                  <th className="sr-only">Actions</th>
                </tr>
              </thead>
              <tbody>
                {lines.map((line, index) => {
                  const { totalHT } = calculateLineTotals(line, index);
                  const erreurDescription = lignesSansDescription.includes(index);
                  return (
                    <tr key={index}>
                      <td className="px-2 py-2.5 border-b border-border align-middle">
                        <Input
                          id={`invoiceform-description-${index}`}
                          aria-label={`Description ligne ${index + 1}`}
                          placeholder="Description"
                          value={line.description}
                          onChange={(e) => {
                            const valeur = e.target.value;
                            updateLine(index, 'description', valeur);
                            if (valeur.trim()) {
                              setLignesSansDescription((prev) => prev.filter((i) => i !== index));
                            }
                          }}
                          error={erreurDescription}
                          aria-describedby={erreurDescription ? `invoiceform-description-${index}-erreur` : undefined}
                        />
                        {erreurDescription && (
                          <p
                            id={`invoiceform-description-${index}-erreur`}
                            role="alert"
                            className="mt-1 font-medium text-error text-sm"
                          >
                            Renseigne la description de cette ligne, ou supprime-la.
                          </p>
                        )}
                      </td>
                      <td className="px-2 py-2.5 border-b border-border align-middle">
                        <Input
                          id={`invoiceform-quantite-${index}`}
                          aria-label={`Quantité ligne ${index + 1}`}
                          type="text"
                          inputMode="decimal"
                          value={lineInputs[index]?.quantity ?? formatDecimalInput(line.quantity)}
                          onChange={(e) => updateDecimalLineInput(index, 'quantity', e.target.value, e.currentTarget)}
                          onSelect={releverSelection}
                          required
                        />
                      </td>
                      <td className="px-2 py-2.5 border-b border-border align-middle">
                        <Input
                          id={`invoiceform-prix-${index}`}
                          aria-label={`Prix HT ligne ${index + 1}`}
                          type="text"
                          inputMode="decimal"
                          value={lineInputs[index]?.unit_price_ht ?? formatDecimalInput(line.unit_price_ht)}
                          onChange={(e) => updateDecimalLineInput(index, 'unit_price_ht', e.target.value, e.currentTarget)}
                          onSelect={releverSelection}
                          required
                        />
                      </td>
                      <td className="px-2 py-2.5 border-b border-border align-middle">
                        <Select
                          id={`invoiceform-tva-${index}`}
                          aria-label={`TVA ligne ${index + 1}`}
                          options={TVA_RATES.map((r) => ({ value: String(r.value), label: r.label }))}
                          value={String(line.tva_rate)}
                          onChange={(e) => updateLine(index, 'tva_rate', parseFloat(e.target.value))}
                        />
                      </td>
                      <td className="px-2 py-2.5 border-b border-border align-middle tabular-nums whitespace-nowrap">
                        {montantAvecDevise(totalHT, currency)}
                      </td>
                      <td className="px-2 py-2.5 border-b border-border align-middle">
                        <Button
                          variant="ghost"
                          size="icon"
                          type="button"
                          aria-label={`Supprimer la ligne ${index + 1}`}
                          onClick={() => removeLine(index)}
                        >
                          <Trash2 className="h-[18px] w-[18px]" />
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="mt-2">
              <Button variant="ghost" size="md" type="button" onClick={addLine}>
                <Plus className="h-[18px] w-[18px]" />
                Ajouter une ligne
              </Button>
            </div>
          </div>}

          <FormField label="Notes" htmlFor="notes" description="Imprimées sur le PDF que reçoit ton client.">
            <Textarea
              id="notes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={3}
              placeholder="Ex : acompte de 30 % à la commande, livraison comprise"
            />
          </FormField>
          </fieldset>

          {invoice && !invoice.anomalie && (detaillePaiement || (invoice.versements?.length ?? 0) > 0) && (
            <div className="space-y-1 text-sm tabular-nums">
              {(invoice.versements?.length ?? 0) > 0 && <h3 className="font-semibold">Paiements reçus</h3>}
              {invoice.versements?.map((v, i) => (
                <p key={i} className="flex items-center gap-2">
                  <span>{v.date.split('-').reverse().join('/')} · {montantAvecDevise(v.montant, invoice.currency)}</span>
                  {i === (invoice.versements?.length ?? 0) - 1 && (
                    <Button variant="ghost" size="sm" type="button" onClick={handleRetirerVersement}
                      aria-label={`Retirer le paiement de ${montantAvecDevise(v.montant, invoice.currency)}`}>
                      Retirer
                    </Button>
                  )}
                </p>
              ))}
              {avoirsDeduits > 0 && <p>Avoir déduit · {montantAvecDevise(avoirsDeduits, invoice.currency)}</p>}
              <p className="font-semibold">Reste dû {montantAvecDevise(resteDu, invoice.currency)}</p>
            </div>
          )}

          {invoice?.payment_terms && (
            <div className="p-4 rounded-md bg-surface-2 border border-border space-y-2">
              <h3 className="text-sm font-medium text-text mb-2">Conditions de paiement</h3>
              <div className="grid grid-cols-2 gap-3 text-sm">
                <div>
                  <span className="text-text-muted">Délai :</span>{' '}
                  <span className="text-text">{invoice.payment_terms}</span>
                </div>
                <div>
                  <span className="text-text-muted">Mode :</span>{' '}
                  <span className="text-text">{invoice.payment_method}</span>
                </div>
                {invoice.late_penalty_rate && (
                  <div>
                    <span className="text-text-muted">Pénalités de retard :</span>{' '}
                    <span className="text-text">{invoice.late_penalty_rate}% annuel</span>
                  </div>
                )}
              </div>
              {invoice.legal_mentions && (
                <div className="mt-2 pt-2 border-t border-border">
                  <p className="text-sm text-text-muted whitespace-pre-line">{invoice.legal_mentions}</p>
                </div>
              )}
            </div>
          )}

          <div className="grid grid-cols-[1fr_auto] justify-end gap-x-6 gap-y-1 tabular-nums">
            <span className="text-text-muted">Total HT</span>
            <span className="font-medium text-text">{montantAvecDevise(subtotalHT, currency)}</span>
            <span className="text-text-muted">Total TVA</span>
            <span className="font-medium text-text">{montantAvecDevise(totalTax, currency)}</span>
            <span className="font-semibold text-lg">Total TTC</span>
            <span className="font-semibold text-lg">{montantAvecDevise(totalTTC, currency)}</span>
          </div>
        </form>

        {erreurValidation && (
          <p
            data-testid="invoiceform-validation"
            role="alert"
            className="px-6 pt-3 text-sm text-warning"
          >
            {erreurValidation}
          </p>
        )}
        <div className="px-6 py-4 border-t border-border flex flex-wrap items-center justify-between gap-3 shrink-0">
          <div hidden={abandonDemande} style={abandonDemande ? { display: 'none' } : undefined} className="flex flex-wrap items-center gap-2">
            {invoice && !invoice.anomalie && invoice.document_type !== 'devis' && invoice.status !== 'paid' && invoice.status !== 'cancelled' && invoice.status !== 'converted' && !(invoice.document_type === 'avoir' && invoice.a_rembourser === 0) && (
              <div className="flex flex-wrap items-center gap-2 [&>button]:shrink-0 [&>button]:whitespace-nowrap">
                {saisiePaiement && (
                  <label htmlFor="invoiceform-montant-recu" className="text-sm text-text-muted">
                    Montant reçu ({currency}){' '}
                    <input
                      id="invoiceform-montant-recu"
                      type="text" inputMode="decimal" value={montantRecu}
                      placeholder={montantAvecDevise(resteDu, currency)}
                      onChange={(e) => { setMontantRecu(e.target.value); setErreurValidation(null); }}
                      className="w-28 min-h-9 rounded-md border border-border bg-surface px-2 text-sm text-text"
                    />
                  </label>
                )}
                <label htmlFor="invoiceform-date-paiement" className="text-sm text-text-muted whitespace-nowrap">{invoice.document_type === 'avoir' ? 'Remboursé le' : 'Payée le'}</label>
                <input
                  id="invoiceform-date-paiement"
                  type="date"
                  value={datePaiement}
                  max={localDateKey(new Date())}
                  onChange={(e) => setDatePaiement(e.target.value)}
                  className="min-h-9 rounded-md border border-border bg-surface px-2 text-sm text-text"
                />
                <Button variant="secondary" size="md" type="button" onClick={handleMarkPaid}>
                  {invoice.document_type === 'avoir' ? 'Marquer comme remboursé' : montantRecu || detaillePaiement ? 'Enregistrer le paiement' : 'Marquer comme payée'}
                </Button>
              </div>
            )}

            {invoice && invoice.document_type === 'devis' && invoice.status !== 'accepted' && invoice.status !== 'refused' && invoice.status !== 'converted' && invoice.status !== 'cancelled' && invoice.status !== 'expired' && (
              <div className="flex items-center gap-2">
                <Button variant="secondary" size="md" type="button" onClick={() => handleDevisStatus('accepted')}>
                  Accepter
                </Button>
                <Button variant="secondary" size="md" type="button" onClick={() => handleDevisStatus('refused')}>
                  Refuser
                </Button>
              </div>
            )}

            {canConvert && refusSolde && <p role="alert" className="text-sm text-warning">{refusSolde}</p>}
            {canConvert && !refusSolde && (
              <Button
                variant="secondary"
                size="md"
                type="button"
                onClick={() => {
                  if (solde && formulaireModifie) {
                    setErreurValidation('Enregistre tes modifications puis rouvre le devis pour vérifier le nouveau solde.');
                  } else if (retouchesPretes()) setShowConvertDialog(true);
                }}
                disabled={isConverting}
              >
                <FileCheck className="h-[18px] w-[18px]" />
                {isConverting ? 'Conversion...' : solde ? 'Facturer le solde' : 'Convertir en facture'}
              </Button>
            )}
          </div>

          {abandonDemande && (
            <div className="flex w-full basis-full flex-wrap items-center gap-2 rounded-sm border border-warning/40 bg-[var(--color-warning-tint)] px-3 py-2">
              <p role="alert" className="flex-1 text-sm font-semibold text-text">Abandonner les modifications ?</p>
              <Button ref={continuerSaisieRef} variant="ghost" size="md" type="button" onClick={continuerSaisie}>Continuer la saisie</Button>
              <Button variant="danger" size="md" type="button" onClick={abandonner}>Abandonner</Button>
            </div>
          )}
          <div hidden={abandonDemande} style={abandonDemande ? { display: 'none' } : undefined} className="flex items-center gap-3 shrink-0 ml-auto whitespace-nowrap">
            <Button ref={annulerRef} variant="secondary" size="md" type="button" onClick={demanderFermeture}>
              {invoice?.anomalie ? 'Fermer la fiche' : 'Annuler'}
            </Button>
            {!invoice?.anomalie && <Button variant="primary" size="md" type="submit" form={ID_FORMULAIRE} disabled={isSaving}>
              <Save className="h-[18px] w-[18px]" />
              {isSaving ? 'Sauvegarde...' : invoice ? 'Mettre à jour' : factureACorriger ? 'Créer le brouillon' : 'Créer'}
            </Button>}
          </div>
        </div>

        {showConvertDialog && (
          <div
            className="absolute inset-0 z-10 flex items-center justify-center"
            // B-1397 : le second clic d'un double-clic sur « Convertir en
            // facture » tombait sur ce voile et refermait la confirmation.
            onClick={(e) => { if (e.detail < 2) setShowConvertDialog(false); }}
          >
            <div className="absolute inset-0 bg-black/60 rounded-md" />
            <div
              ref={conversionRef}
              role="dialog"
              aria-modal="true"
              aria-label="Confirmer la conversion"
              className="relative w-full max-w-md max-h-[90vh] overflow-y-auto mx-4 p-6 bg-surface border border-border rounded-md shadow-sm space-y-4"
              onClick={(e) => e.stopPropagation()}
            >
              <h3 className="text-lg font-semibold text-text">{solde ? 'Facturer le solde ?' : 'Convertir en facture ?'}</h3>
              {solde && invoice ? (
                <div className="space-y-2 text-sm tabular-nums">
                  <p>{invoice.contact_name} · {invoice.invoice_number} · {montantAvecDevise(invoice.total_ttc, currency)} TTC</p>
                  {solde.deductions.map((l, i) => (
                    <p key={i}>{l.description}{invoice.tva_applicable && ` · TVA ${String(l.tva_rate).replace('.', ',')} %`} · {montantAvecDevise(l.total_ttc, currency)} TTC</p>
                  ))}
                  <p className="font-semibold">Solde {montantAvecDevise(solde.total_ttc, currency)} TTC</p>
                  {invoice.tva_applicable && <p>{montantAvecDevise(solde.subtotal_ht, currency)} HT + {montantAvecDevise(solde.total_tax, currency)} de TVA</p>}
                  {solde.suivi_acomptes && <p>{solde.suivi_acomptes}</p>}
                  <p>Le devis passera à « Converti ». La facture restera en brouillon.</p>
                </div>
              ) : <p className="text-sm text-text-muted">
                Une facture sera créée à partir du devis <strong>{invoice ? numeroAffiche(invoice.invoice_number) : ''}</strong> avec
                les mêmes lignes et montants. Le devis sera marqué comme converti.
              </p>}
              <div className="p-3 rounded-md bg-surface-2 border border-border text-sm space-y-1">
                <p className="text-text-muted">
                  <span className="font-medium text-text">Conditions :</span> 30 jours, virement bancaire
                </p>
                <p className="text-text-muted">
                  <span className="font-medium text-text">Mentions légales :</span> ajoutées automatiquement
                </p>
              </div>
              <div className="flex items-center justify-end gap-3">
                <Button ref={annulerConversionRef} variant="secondary" size="md" type="button" onClick={() => setShowConvertDialog(false)}>
                  Annuler
                </Button>
                <Button variant="primary" size="md" type="button" onClick={handleConvertToInvoice}>
                  <FileCheck className="h-[18px] w-[18px]" />
                  {solde ? 'Créer le brouillon' : 'Convertir'}
                </Button>
              </div>
            </div>
          </div>
        )}
      </motion.div>
    </div>
  );
}
