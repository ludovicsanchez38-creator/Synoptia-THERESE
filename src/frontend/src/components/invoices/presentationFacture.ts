/**
 * Présentation de la liste Devis et factures (dates, compteur, trois colonnes).
 * Module sans composant (fast refresh).
 */
import type { Invoice } from '../../services/api';
import { montantAvecDevise } from '../../lib/devise';
import type { TonEtiquette } from '../ui/Etiquette';
import { libelleStatutPiece, STATUS_CONFIG } from './statutsFacture';

/** B-1615 : le jeton PROV- reste en base, l'écran ne le montre pas. */
export const MENTION_NUMERO_PROVISOIRE = "Brouillon, numéro à l'émission";

export function numeroAffiche(numero: string | null | undefined): string {
  if (typeof numero !== 'string' || !numero.startsWith('PROV-')) return numero ?? '';
  return MENTION_NUMERO_PROVISOIRE;
}

/** Une annulation historique n'efface pas l'émission ; un PROV annulé reste un brouillon. */
export function pieceEstEmise(invoice: Invoice): boolean {
  return invoice.document_type !== 'devis' && Boolean(
    invoice.sent_at
    || ['sent', 'partial', 'paid', 'overdue'].includes(invoice.status)
    || (invoice.status === 'cancelled' && !invoice.invoice_number.startsWith('PROV-')),
  );
}

/** Le reste dû se dit dès qu'il diffère du total : un versement ou un avoir a compté, et il reste quelque chose. */
export function resteAMontrer(invoice: Pick<Invoice, 'status' | 'avoirs_deduits'>): boolean {
  return invoice.status === 'partial' || (Boolean(invoice.avoirs_deduits) && ['sent', 'overdue'].includes(invoice.status));
}

const TYPE_DE_PIECE: Record<Invoice['document_type'], string> = {
  devis: 'Devis',
  facture: 'Facture',
  avoir: 'Avoir',
};

/** Nom accessible d'une ligne : type, numéro, date, montant, identité. */
export function libelleAccessiblePiece(invoice: Invoice): string {
  const identite = invoice.contact_name?.trim() || 'Client non nommé';
  return [
    TYPE_DE_PIECE[invoice.document_type] ?? 'Pièce',
    numeroAffiche(invoice.invoice_number),
    dateListe(invoice.issue_date),
    montantAvecDevise(invoice.total_ttc, invoice.currency),
    ...(resteAMontrer(invoice) && invoice.reste_du != null ? [`reste dû ${montantAvecDevise(invoice.reste_du, invoice.currency)}`] : []),
    identite,
    ...(invoice.anomalie ? ['à vérifier'] : []),
  ].join(', ');
}

export function dateListe(iso: string): string {
  return new Date(iso).toLocaleDateString('fr-FR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
}

export function sousLignePiece(invoice: Invoice): string {
  if (invoice.document_type === 'devis') return 'Devis';
  if (invoice.document_type === 'avoir') return 'Avoir';
  // `Intl.DateTimeFormat().format()` LÈVE `RangeError: Invalid time value` sur
  // une date invalide, là où `toLocaleDateString` rendait « Invalid Date ».
  // Appelée pour chaque rangée, une seule `issue_date` hors norme emportait
  // le panneau entier dans le GlobalErrorBoundary (scénario B-010).
  const d = new Date(invoice.issue_date);
  if (Number.isNaN(d.getTime())) return 'Facture';
  const mois = d.toLocaleDateString('fr-FR', { month: 'long' });
  return `Facture · ${mois}`;
}

export function compteurPieces(n: number, tronquee: boolean, echues: number): string {
  const s = n > 1 ? 's' : '';
  let texte = `${n}${tronquee ? '+' : ''} pièce${s}`;
  if (echues === 1) texte += ', dont 1 pièce échue';
  else if (echues > 1) texte += `, dont ${echues} pièces échues`;
  return texte;
}

export type CelluleEnvoi = {
  ton: TonEtiquette;
  texte: string;
  sous?: string;
  icone?: boolean;
};

export type CellulePaiement =
  | { ton: TonEtiquette; texte: string }
  | { texte: 'Sans objet' };

export type CelluleEcheance = {
  texte: string;
  echue?: boolean;
  muted?: boolean;
  sous?: string;
};

function masculin(type: Invoice['document_type'] | undefined): boolean {
  return type === 'devis' || type === 'avoir';
}

type CellulesStatut = {
  envoi: CelluleEnvoi;
  paiement: CellulePaiement;
  echeance: CelluleEcheance;
};

export function cellulesStatut(invoice: Invoice): CellulesStatut {
  const cellules = cellulesDeLaPiece(invoice);
  // Conserver l’échéance et le paiement réels indépendamment de la remise du mail.
  if (invoice.envoi_non_confirme) {
    const accord = masculin(invoice.document_type) ? 'Émis' : 'Émise';
    cellules.envoi = { ton: 'attention', texte: 'Envoi non confirmé', sous: `${accord} le ${dateListe(invoice.issue_date)}` };
  }
  if (invoice.anomalie) {
    cellules.paiement = { ton: 'attention', texte: 'À vérifier' };
    cellules.echeance = { texte: dateListe(invoice.due_date), muted: true };
  }
  return cellules;
}

function cellulesDeLaPiece(invoice: Invoice): CellulesStatut {
  const issue = dateListe(invoice.issue_date);
  const due = dateListe(invoice.due_date);
  // P-139 : la date du premier envoi quand le moteur la connaît ; sinon,
  // pour une pièce ancienne, la date d'émission comme avant.
  const dateEnvoi = invoice.sent_at ? dateListe(invoice.sent_at) : issue;
  const envoye = masculin(invoice.document_type) ? `Envoyé le ${dateEnvoi}` : `Envoyée le ${dateEnvoi}`;
  const emis = masculin(invoice.document_type) ? `Émis le ${issue}` : `Émise le ${issue}`;
  // B-1449 : un brouillon n'est pas émis ; il porte seulement une date.
  const date = masculin(invoice.document_type) ? `Daté du ${issue}` : `Datée du ${issue}`;

  if (!STATUS_CONFIG[invoice.status]) {
    return {
      envoi: { ton: 'neutre', texte: invoice.status, icone: true },
      paiement: { texte: 'Sans objet' },
      echeance: { texte: due, muted: true },
    };
  }

  if (invoice.status === 'draft') {
    return {
      envoi: { ton: 'neutre', texte: 'Brouillon', sous: date },
      paiement: { texte: 'Sans objet' },
      echeance: {
        texte: due,
        muted: true,
        sous:
          invoice.document_type === 'devis' && invoice.validite_jours
            ? `Validité : ${invoice.validite_jours} jours`
            : undefined,
      },
    };
  }

  if (invoice.status === 'cancelled') {
    return {
      envoi: { ton: 'neutre', texte: masculin(invoice.document_type) ? 'Annulé' : 'Annulée', sous: invoice.avoirs_deduits ? 'Par un avoir' : undefined },
      paiement: { texte: 'Sans objet' },
      echeance: { texte: due, muted: true },
    };
  }

  if (invoice.document_type === 'devis' && invoice.status === 'converted') {
    // B-1356 : un devis converti directement depuis le brouillon n'a jamais été
    // envoyé ; « Envoyé le <date d'émission> » affirmait un envoi inventé.
    return {
      envoi: { ton: 'neutre', texte: 'Converti en facture', sous: emis },
      paiement: { ton: 'neutre', texte: 'Converti' },
      echeance: { texte: `Valable jusqu'au ${due}`, muted: true },
    };
  }

  if (invoice.document_type === 'devis') {
    const envoi: CelluleEnvoi = invoice.sent_at || invoice.status === 'sent'
      ? { ton: 'info', texte: envoye }
      : { ton: 'neutre', texte: 'Envoi non tracé', sous: emis };
    const paiement: CellulePaiement =
      invoice.status === 'sent'
        ? { ton: 'neutre', texte: "En attente d'accord" }
        : invoice.status === 'accepted'
          ? { ton: 'succes', texte: 'Accepté' }
          : invoice.status === 'refused'
            ? { ton: 'attention', texte: 'Refusé' }
            : invoice.status === 'expired'
              ? { ton: 'attention', texte: 'Expiré' }
              : invoice.status === 'converted'
                ? { ton: 'neutre', texte: 'Converti' }
                : { texte: 'Sans objet' };
    return {
      envoi,
      paiement,
      echeance: { texte: `Valable jusqu'au ${due}` },
    };
  }

  const avoir = invoice.document_type === 'avoir';
  if (invoice.status === 'paid') {
    const date = invoice.payment_date ? dateListe(invoice.payment_date) : null;
    const statut = libelleStatutPiece('paid', invoice.document_type);
    const texte = date ? `${statut} le ${date}` : statut;
    // B-1388 : le moteur ne garde aucune date d'envoi ; une facture payée a
    // pu ne jamais partir (devis converti puis payé). B-1449 : « Émise le »
    // passait pour un état d'envoi ; la colonne dit que l'envoi n'est pas
    // tracé (P-139), l'émission reste en dessous.
    return {
      envoi: invoice.sent_at
        ? { ton: 'info', texte: envoye, sous: emis }
        : { ton: 'neutre', texte: 'Envoi non tracé', sous: emis },
      paiement: { ton: 'succes', texte },
      echeance: { texte: due, muted: true },
    };
  }

  if (invoice.status === 'partial') {
    return {
      envoi: invoice.sent_at ? { ton: 'info', texte: envoye } : { ton: 'neutre', texte: 'Envoi non tracé', sous: emis },
      paiement: { ton: invoice.en_retard ? 'erreur' : 'attention', texte: libelleStatutPiece('partial', invoice.document_type) },
      echeance: invoice.en_retard ? { texte: `${due} · échue`, echue: true } : { texte: due },
    };
  }

  if (invoice.status === 'overdue') {
    return {
      envoi: { ton: 'info', texte: envoye },
      paiement: { ton: 'erreur', texte: avoir ? 'Impayé' : 'Impayée' },
      echeance: { texte: `${due} · échue`, echue: true },
    };
  }

  if (invoice.status === 'sent') {
    // Un avoir sur une facture encore due n'attend aucun remboursement : il est déjà déduit de ce qu'elle réclame.
    const paiement: CellulePaiement = avoir && invoice.a_rembourser === 0
      ? { ton: 'neutre', texte: 'Déduit de la facture' }
      : avoir && invoice.a_rembourser != null
        ? { ton: 'attention', texte: `À rembourser ${montantAvecDevise(invoice.a_rembourser, invoice.currency)}` }
        : { ton: 'attention', texte: avoir ? 'Impayé' : 'Impayée' };
    return {
      envoi: { ton: 'info', texte: envoye },
      paiement,
      echeance: { texte: due },
    };
  }

  // Couple type/statut non décrit par le tableau du design (une facture ou un
  // avoir `accepted`, `refused`, `expired`, `converted` : statuts présents en
  // base, non filtrables hors devis). Affirmer un impayé mentirait ; on replie
  // sur le libellé réel du statut, en ton neutre. B-1388 : ni un envoi.
  return {
    envoi: { ton: 'neutre', texte: 'Envoi non tracé', sous: emis },
    paiement: { ton: 'neutre', texte: libelleStatutPiece(invoice.status, invoice.document_type) },
    echeance: { texte: due },
  };
}
