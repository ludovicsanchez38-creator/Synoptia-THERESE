import type {
  DashboardEvent,
  DashboardFollowUp,
  DashboardInvoice,
  DashboardProspect,
  DashboardTask,
  TodayDashboard,
} from '../../services/api/dashboard';
import type { Contact } from '../../services/api/memory';
import type { DomaineEtiquette } from '../ui/Etiquette';
import type { AppView } from '../../stores/navigationStore';
import { parisDateKey } from '../../lib/civilDate';
import { numeroAffiche } from '../invoices/presentationFacture';

export type AttentionKind = 'event' | 'task' | 'follow_up' | 'invoice' | 'prospect';

export interface TodayAttentionItem {
  id: string;
  kind: AttentionKind;
  title: string;
  detail: string;
  badge: string;
  urgent: boolean;
  targetView: Extract<AppView, 'calendar' | 'tasks' | 'email' | 'invoices' | 'crm'>;
  /**
   * L'objet que cet item désigne (entrée 8 du plan du 28/08).
   *
   * L'identité était calculée pour fabriquer la clé, puis jetée : le brief ne
   * pouvait ouvrir que le module, et l'utilisateur devait y retrouver sa ligne
   * à la main — sous une phrase qui promet le contraire.
   *
   * `null` quand le serveur ne la donne pas : une relance dont le message a
   * disparu s'ouvre sur sa liste plutôt que sur un identifiant inventé.
   */
  cibleId: string | null;
  /**
   * P-134 : la personne que ce point nomme (tâche reliée à un contact,
   * prospect à relancer). Présente, le point ouvre sa fiche : « Relancer
   * Karim » menait à la liste des tâches, jamais à son numéro.
   */
  contactId?: string | null;
  /** 0.93 : suivi de réponse à montrer dans « En attente ». */
  suiviId?: string;
}

function isOverdue(dueDate: string | null, today: string): boolean {
  return Boolean(dueDate && parisDateKey(dueDate) < today);
}

function formatCivilDate(value: string | null): string {
  if (!value || value.length < 10) return '';
  const civilDate = parisDateKey(value);
  return `${civilDate.slice(8, 10)}/${civilDate.slice(5, 7)}`;
}

/** Commencé un autre jour et pas fini : « Jusqu’à 08:00 » pour une astreinte de nuit, « Toute la journée » au milieu d’un salon. */
function formatEventTime(event: DashboardEvent, today: string): string {
  if (event.all_day) return 'Toute la journée';
  if (!event.start_datetime) return 'Horaire à confirmer';
  const date = new Date(event.start_datetime);
  if (Number.isNaN(date.getTime())) return 'Horaire à confirmer';
  const heure = (instant: Date) => instant.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  if (!today || parisDateKey(event.start_datetime) >= today) return heure(date);
  return event.end_datetime && parisDateKey(event.end_datetime) === today ? `Jusqu’à ${heure(new Date(event.end_datetime))}` : 'Toute la journée';
}

function formatMoney(invoice: DashboardInvoice): string {
  return new Intl.NumberFormat('fr-FR', {
    style: 'currency',
    currency: invoice.currency || 'EUR',
    maximumFractionDigits: 2,
  }).format(invoice.total_ttc || 0);
}

function taskToAttention(task: DashboardTask, today: string): TodayAttentionItem {
  const overdue = isOverdue(task.due_date, today);
  const dueLabel = formatCivilDate(task.due_date);
  return {
    id: `task-${task.id}`,
    cibleId: task.id,
    contactId: task.contact_id ?? null,
    kind: 'task',
    title: task.title,
    detail: dueLabel ? `Échéance ${dueLabel}` : `Priorité ${task.priority || 'à préciser'}`,
    badge: overdue ? 'En retard' : 'À traiter',
    urgent: overdue,
    targetView: 'tasks',
  };
}

function invoiceToAttention(invoice: DashboardInvoice): TodayAttentionItem {
  const dueLabel = formatCivilDate(invoice.due_date);
  return {
    id: `invoice-${invoice.id}`,
    cibleId: invoice.id,
    kind: 'invoice',
    // B4 : l'artisan lisait « Facture FACT-2026-001 » — une référence, pas un
    // client. Le nom d'abord, la référence en repli quand il manque.
    title: invoice.contact_name
      ? `${invoice.contact_name} · ${numeroAffiche(invoice.invoice_number)}`
      : `Facture ${numeroAffiche(invoice.invoice_number)}`,
    detail: [formatMoney(invoice), dueLabel ? `échéance ${dueLabel}` : 'échéance non renseignée'].join(' · '),
    badge: 'À relancer',
    urgent: true,
    targetView: 'invoices',
  };
}

function eventToAttention(event: DashboardEvent, today: string): TodayAttentionItem {
  const linkedToCrm = event.crm_contact_ids.length > 0;
  const hasParticipants = event.attendees_count > 0;
  return {
    id: `event-${event.id}`,
    cibleId: event.id,
    kind: 'event',
    title: event.summary,
    detail: [
      formatEventTime(event, today),
      event.calendar_name,
      event.location,
      linkedToCrm
        ? `${event.crm_contact_ids.length} contact${event.crm_contact_ids.length > 1 ? 's' : ''} CRM`
        : hasParticipants
          ? `${event.attendees_count} participant${event.attendees_count > 1 ? 's' : ''}`
          : null,
    ].filter(Boolean).join(' · '),
    badge: linkedToCrm ? 'Contact CRM' : hasParticipants ? 'Avec participants' : 'Agenda',
    urgent: false,
    targetView: 'calendar',
  };
}

function followUpToAttention(followUp: DashboardFollowUp, today: string): TodayAttentionItem {
  const overdue = isOverdue(followUp.due_date, today);
  const subject = followUp.email_subject || followUp.note || 'Relance email';
  if (followUp.issue) {
    // 0.93 : un mail envoyé dont on attendait la réponse. La ligne ouvre son suivi, avec la relance à relire.
    const nonRemis = followUp.issue === 'non_remis';
    return {
      id: `follow-up-${followUp.id}`,
      cibleId: null,
      suiviId: followUp.id,
      kind: 'follow_up',
      title: `${nonRemis ? 'Mail non remis' : 'Pas de réponse'} : ${subject}`,
      detail: `Envoyé à ${followUp.destinataires?.join(', ') || followUp.contact_name || 'ton destinataire'}`,
      badge: nonRemis ? 'Adresse à vérifier' : 'À relancer',
      urgent: true,
      targetView: 'email',
    };
  }
  return {
    id: `follow-up-${followUp.id}`,
    // Le message, pas la relance ni le contact : c'est lui qu'on veut rouvrir.
    cibleId: followUp.email_message_id ?? null,
    kind: 'follow_up',
    title: followUp.contact_name ? `Relancer ${followUp.contact_name}` : subject,
    detail: [subject, `échéance ${formatCivilDate(followUp.due_date)}`].filter(Boolean).join(' · '),
    badge: overdue ? 'Relance en retard' : 'Relance proche',
    urgent: overdue,
    targetView: 'email',
  };
}

function eventTimestamp(event: DashboardEvent): string {
  return event.start_datetime || event.start_date || '';
}

function prospectToAttention(prospect: DashboardProspect, aujourdHui: string): TodayAttentionItem {
  // La date DÉCIDÉE est ce qui justifie la ligne. Sans elle affichée, le brief
  // affirme un devoir sans dire d'où il vient (revue du 29/08).
  const echeance = prospect.next_follow_up ? formatCivilDate(prospect.next_follow_up) : '';
  const enRetard = isOverdue(prospect.next_follow_up, aujourdHui);
  const morceaux = [
    prospect.company,
    echeance ? `relance prévue le ${echeance}` : null,
  ].filter(Boolean) as string[];
  return {
    id: `prospect-${prospect.id}`,
    cibleId: prospect.id,
    contactId: prospect.id,
    kind: 'prospect',
    title: `Relancer ${prospect.name}`,
    detail: morceaux.join(' · ') || 'Contexte CRM disponible',
    badge: 'CRM',
    urgent: enRetard,
    targetView: 'crm',
  };
}

/** Une liste absente n'est pas une liste vide, mais elle se traite pareil ici.
 *
 *  01/09/2026 : une réponse privée d'une seule liste faisait tomber TOUTE
 *  l'application sur son écran « Oups ! » — `.filter` sur `undefined` remonte
 *  jusqu'au garde-fou d'erreur de React. Un serveur d'une version antérieure,
 *  une réponse tronquée ou un proxy suffisent. Le brief affiche ce qu'il a
 *  reçu ; ce qui manque manque, il ne fait pas écran noir. */
function liste<T>(valeur: T[] | undefined | null): T[] {
  return Array.isArray(valeur) ? valeur : [];
}

/** 0.93 : les rendez-vous du jour qui ne font pas de ligne (décision du 16/07 : sans participant ni client).
 *  La carte les nomme quand rien d'autre ne la remplit : « Ta journée est dégagée » à côté d'une intervention à 15 h trompait. */
export function rendezVousHorsLignes(data: TodayDashboard): { id: string; quand: string; titre: string }[] {
  return liste(data.events)
    .filter((event) => !(event.attendees_count > 0) && !((event.crm_contact_ids ?? []).length > 0))
    .sort((a, b) => eventTimestamp(a).localeCompare(eventTimestamp(b)))
    .map((event) => ({ id: event.id, quand: formatEventTime(event, data.date), titre: event.summary }));
}

export function buildTodayAttentionItems(data: TodayDashboard): TodayAttentionItem[] {
  const taches = liste(data.urgent_tasks);
  const relances = liste(data.due_follow_ups);
  const overdueTasks = taches.filter((task) => isOverdue(task.due_date, data.date));
  const otherTasks = taches.filter((task) => !isOverdue(task.due_date, data.date));
  const overdueFollowUps = relances.filter((followUp) => isOverdue(followUp.due_date, data.date));
  const otherFollowUps = relances.filter((followUp) => !isOverdue(followUp.due_date, data.date));
  // Décision Ludo 16/07 : le brief se limite aux vrais points d'attention.
  // Seuls les événements à enjeu (participants ou contact CRM) y figurent ;
  // tout l'agenda solo sans engagement bascule dans « Vue complète », plutôt
  // que de tenter de deviner par mots-clés ce qui est perso (risque de masquer
  // un créneau important ou de laisser passer un « casse-croûte »).
  const engagedEvents = liste(data.events)
    .filter((event) => event.attendees_count > 0 || event.crm_contact_ids.length > 0)
    .sort((left, right) => eventTimestamp(left).localeCompare(eventTimestamp(right)));

  return [
    ...overdueTasks.map((task) => taskToAttention(task, data.date)),
    ...overdueFollowUps.map((followUp) => followUpToAttention(followUp, data.date)),
    ...liste(data.overdue_invoices).map(invoiceToAttention),
    ...engagedEvents.map((event) => eventToAttention(event, data.date)),
    ...otherFollowUps.map((followUp) => followUpToAttention(followUp, data.date)),
    ...otherTasks.map((task) => taskToAttention(task, data.date)),
    ...liste(data.stale_prospects).map((p) => prospectToAttention(p, data.date)),
  ];
}

/** B-425 : ce que le serveur a plafonné et n'a donc pas envoyé (0 si tout est là). */
export function nombreNonAffiche(data: Pick<TodayDashboard, 'summary'> | null | undefined): number {
  const s = data?.summary;
  if (!s) return 0;
  const manque = (total: number | undefined, count: number | undefined) =>
    typeof total === 'number' && typeof count === 'number' ? Math.max(0, total - count) : 0;
  return manque(s.tasks_total, s.tasks_count) + manque(s.follow_ups_total, s.follow_ups_count) + manque(s.invoices_total, s.invoices_count);
}

/**
 * Les cinq sources du brief, dans l'ordre d'affichage. `cle` est le nom que le
 * serveur donne dans `indisponibles` (B-051), `nom` le mot de l'écran,
 * `minuscule` sa forme dans la ligne du jour (le sigle CRM reste un sigle),
 * `presente` la règle « tableau non vide » (un rendez-vous solo compte : il
 * est lu même s'il ne fait pas de ligne).
 */
export const SOURCES_DU_BRIEF: ReadonlyArray<{
  cle: string;
  nom: string;
  minuscule: string;
  domaine: DomaineEtiquette;
  presente: (data: TodayDashboard) => boolean;
}> = [
  { cle: 'calendrier', nom: 'Agenda', minuscule: 'agenda', domaine: 'agenda', presente: (d) => liste(d.events).length > 0 },
  { cle: 'taches', nom: 'Tâches', minuscule: 'tâches', domaine: 'taches', presente: (d) => liste(d.urgent_tasks).length > 0 },
  { cle: 'relances_email', nom: 'Relances', minuscule: 'relances', domaine: 'prospects', presente: (d) => liste(d.due_follow_ups).length > 0 },
  { cle: 'factures', nom: 'Factures', minuscule: 'factures', domaine: 'factures', presente: (d) => liste(d.overdue_invoices).length > 0 },
  { cle: 'prospects', nom: 'CRM', minuscule: 'CRM', domaine: 'prospects', presente: (d) => liste(d.stale_prospects).length > 0 },
];

export function sourcesPresentes(data: TodayDashboard) {
  return SOURCES_DU_BRIEF.filter((s) => s.presente(data));
}

/**
 * B-051 : le serveur nomme ses sources en propre (« calendrier », « taches »,
 * ...). Une clé inconnue ressort telle quelle plutôt que de disparaître :
 * mieux vaut un mot brut qu'une panne muette.
 */
export function nommerLesSources(cles: string[] | undefined | null): string[] {
  if (!Array.isArray(cles)) return [];
  return cles.map((cle) => SOURCES_DU_BRIEF.find((s) => s.cle === cle)?.nom ?? cle);
}

export function todayBriefTitle(itemCount: number): string {
  // Lot 2 DA : la formulation de la maquette, réservée au vide constaté
  // (la carte ne l'appelle plus pour une panne ni pour une messagerie absente).
  if (itemCount === 0) return 'Rien ne presse aujourd’hui';
  if (itemCount === 1) return 'Un point mérite ton attention';
  return 'Ton attention aujourd’hui';
}

/** B-1443 : partagé par le Pipeline, la liste des Contacts et les Projets
 *  (ils s'arrêtaient au prénom et au nom : « Sans nom », « Contact »). */
export function contactDisplayName(
  contact: Pick<Contact, 'first_name' | 'last_name' | 'company' | 'email'>,
): string {
  const name = [contact.first_name, contact.last_name].filter(Boolean).join(' ').trim();
  return name || contact.company || contact.email || 'Contact sans nom';
}

export function contactInitials(contact: Contact): string {
  const parts = [contact.first_name, contact.last_name].filter(Boolean) as string[];
  if (parts.length > 0) return parts.map((part) => part[0]).join('').slice(0, 2).toUpperCase();
  return contactDisplayName(contact).slice(0, 2).toUpperCase();
}

export function selectRecentContacts(contacts: Contact[], limit = 4): Contact[] {
  return [...contacts]
    .sort((left, right) => {
      const leftDate = left.last_interaction || left.updated_at || left.created_at || '';
      const rightDate = right.last_interaction || right.updated_at || right.created_at || '';
      return rightDate.localeCompare(leftDate);
    })
    .slice(0, limit);
}
