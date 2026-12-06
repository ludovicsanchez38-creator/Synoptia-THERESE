import { useEffect, useMemo, useState } from 'react';
import { BoutonOuvrirLaVue } from './BoutonOuvrirLaVue';
import {
  AlertCircle,
  ChevronRight,
  Mail,
  RefreshCw,
  Search,
  UserPlus,
  Users,
} from '../../lib/icones';
import type { Contact } from '../../services/api/memory';
import { contactMatchesQuery } from '../../stores/contactsStore';
import { libelleDEtape } from '../crm/pipelineEtapes';
import { ActivityTimeline } from '../crm/ActivityTimeline';
import { useDemoMask } from '../../hooks';
import { ApiError, getContact, listerLesSeancesDuContact } from '../../services/api';
import type { CalendarEvent } from '../../services/api/calendar';
import {
  contactDisplayName,
  contactInitials,
  selectRecentContacts,
} from './prototypeReadModels';
import type { ReadResource } from './usePrototypeReadData';
import { Spinner } from '../ui/Spinner';
import { usePanelStore } from '../../stores/panelStore';

const EMPTY_CONTACTS: Contact[] = [];
const LIMITE_CONTACTS_ACCUEIL = 200;

function libelleContactsCharges(n: number): string {
  if (n >= LIMITE_CONTACTS_ACCUEIL) {
    return `${n} contacts chargés (total non mesuré)`;
  }
  return `${n} contact${n > 1 ? 's' : ''} dans la mémoire locale`;
}

function ContactAvatar({ contact, className = '' }: { contact: Contact; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`grid shrink-0 place-items-center rounded-md border border-accent-cyan/30 bg-accent-tint font-bold text-accent ${className}`}
    >
      {contactInitials(contact)}
    </span>
  );
}

/**
 * B-1349 : l'état vide portait son propre « Ouvrir Contacts », en plus de
 * celui de l'en-tête ou du pied (quatre à l'écran), et rien pour ajouter. Il
 * propose le geste qui manque : créer une fiche.
 */
function EmptyContacts() {
  return (
    <div className="flex min-h-44 items-center justify-center px-5 py-8 text-center" data-testid="contacts-memory-empty">
      <div>
        <Users className="mx-auto h-6 w-6 text-text-muted" />
        <p className="mt-2 text-sm font-semibold text-text">Aucun contact enregistré</p>
        <p className="mt-1 text-xs text-text-muted">La mémoire est prête, mais elle ne contient encore aucune personne.</p>
        <button
          type="button"
          onClick={() => usePanelStore.getState().openNewContact()}
          className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink"
        >
          <UserPlus className="h-3.5 w-3.5" />
          Ajouter un contact
        </button>
      </div>
    </div>
  );
}

export function ContactsMemoryCard({
  resource,
  onRetry,
  onOpenContact,
  onOpenClassic,
}: {
  resource: ReadResource<Contact[]>;
  onRetry: () => void;
  onOpenContact: (contactId: string) => void;
  onOpenClassic: () => void;
}) {
  // B-1414 : en démonstration, aucun vrai nom (famille B-1080).
  const { enabled: demo, maskContact, populateMap } = useDemoMask();
  useEffect(() => {
    if (demo && resource.status === 'ready') populateMap(resource.data, []);
  }, [demo, resource, populateMap]);
  const recentContacts = (resource.status === 'ready' ? selectRecentContacts(resource.data, 4) : [])
    .map((contact) => (demo ? maskContact(contact) : contact));

  return (
    <section
      aria-labelledby="contacts-memory-title"
      className="overflow-hidden rounded-md border border-border bg-surface shadow-[0_12px_28px_-22px_rgba(16,28,54,0.45)]"
      data-testid="contacts-memory-card"
    >
      <div className="flex items-center justify-between border-b border-border px-4 py-3">
        <div className="flex items-center gap-2.5">
          <span className="grid h-8 w-8 place-items-center rounded-md border border-text bg-domaine-prospects-tint text-domaine-prospects">
            <Users className="h-4 w-4" />
          </span>
          <div>
            <h2 id="contacts-memory-title" className="text-base font-semibold text-text">Contacts et mémoire</h2>
            <div className="text-xs text-text-muted">
              {resource.status === 'ready'
                ? libelleContactsCharges(resource.data.length)
                : 'Lecture de la mémoire locale'}
            </div>
          </div>
        </div>
        <BoutonOuvrirLaVue vue="memory" onOuvrir={onOpenClassic} />
      </div>

      {resource.status === 'loading' ? (
        <div className="flex min-h-44 items-center justify-center gap-2 px-5 py-8 text-sm text-text-muted" role="status">
          <Spinner taille="bouton" className="text-domaine-prospects" />
          Je consulte ta mémoire…
        </div>
      ) : resource.status === 'error' ? (
        <div className="flex min-h-44 items-center justify-center px-5 py-8 text-center" data-testid="contacts-memory-error">
          <div>
            <AlertCircle className="mx-auto h-5 w-5 text-warning" />
            <p className="mt-2 text-sm font-semibold text-text">Mémoire indisponible</p>
            <p className="mt-1 text-xs text-text-muted">{resource.error}</p>
            <button
              type="button"
              onClick={onRetry}
              className="mt-4 inline-flex items-center gap-1.5 rounded-md border border-accent-fill bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Réessayer
            </button>
          </div>
        </div>
      ) : recentContacts.length === 0 ? (
        <EmptyContacts />
      ) : (
        <div className="divide-y divide-border">
          {recentContacts.map((contact) => (
            <button
              key={contact.id}
              type="button"
              onClick={() => onOpenContact(contact.id)}
              className="flex w-full items-center gap-3 px-4 py-3.5 text-left hover:bg-surface-2"
            >
              <ContactAvatar contact={contact} className="h-9 w-9 text-xs" />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-semibold text-text">{contactDisplayName(contact)}</span>
                <span className="mt-0.5 block truncate text-xs text-text-muted">
                  {[contact.company, contact.email, contact.stage && libelleDEtape(contact.stage)].filter(Boolean).join(' · ') || 'Fiche locale'}
                </span>
              </span>
              <ChevronRight className="h-4 w-4 text-text-muted" />
            </button>
          ))}
        </div>
      )}

      {resource.status === 'ready' && resource.data.length > recentContacts.length && (
        <BoutonOuvrirLaVue vue="memory" onOuvrir={onOpenClassic} />
      )}
    </section>
  );
}

function quandLaSeance(seance: CalendarEvent): string {
  if (seance.all_day && seance.start_date) {
    return new Date(`${seance.start_date}T00:00:00`).toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' });
  }
  if (!seance.start_datetime) return 'Horaire à confirmer';
  const debut = new Date(seance.start_datetime);
  if (Number.isNaN(debut.getTime())) return 'Horaire à confirmer';
  return debut.toLocaleString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' });
}

function ProchainesSeances({ contactId, aUneAdresse }: { contactId: string; aUneAdresse: boolean }) {
  const [seances, setSeances] = useState<CalendarEvent[] | null>(null);
  const [erreur, setErreur] = useState(false);
  const { maskText } = useDemoMask();
  useEffect(() => {
    if (!aUneAdresse) return;
    let vivant = true;
    setSeances(null);
    setErreur(false);
    listerLesSeancesDuContact(contactId)
      .then((liste) => { if (vivant) setSeances(liste); })
      .catch(() => { if (vivant) setErreur(true); });
    return () => { vivant = false; };
  }, [contactId, aUneAdresse]);

  return (
    <section aria-label="Prochaines séances" className="mt-5">
      <div className="text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">Prochaines séances</div>
      <div className="mt-2">
        {!aUneAdresse ? (
          <p className="text-sm text-text-muted">Ajoute son adresse e-mail : ses rendez-vous s’y rattachent par l’adresse des participants.</p>
        ) : erreur ? (
          <p className="text-sm text-text-muted">Les séances n’ont pas pu être lues.</p>
        ) : seances === null ? (
          <p className="text-sm text-text-muted">Lecture de l’agenda…</p>
        ) : seances.length === 0 ? (
          <p className="text-sm text-text-muted">Aucune séance à venir avec cette adresse.</p>
        ) : (
          <ul className="grid gap-1.5">
            {seances.map((seance) => (
              <li key={seance.id}>
                <button
                  type="button"
                  onClick={() => window.dispatchEvent(new CustomEvent('therese:preparer-seance', { detail: { evenement: seance } }))}
                  className="flex w-full flex-col items-start rounded-md border border-border bg-surface px-3 py-2 text-left hover:bg-surface-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <span className="text-sm font-semibold text-text">{maskText(seance.summary)}</span>
                  <span className="text-sm text-text-muted">{quandLaSeance(seance)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

/** Lecture, par son identifiant, d'une fiche absente du carnet chargé. */
type LectureDeFiche = {
  id: string;
  essai: number;
  etat: 'prete' | 'introuvable' | 'panne';
  contact: Contact | null;
};

export function ContactsMemoryCanvas({
  resource,
  selectedContactId,
  demande = 0,
  onSelectContact,
  onRetry,
  onOpenClassic,
}: {
  resource: ReadResource<Contact[]>;
  selectedContactId: string | null;
  /**
   * Revue P-148, passe 2, constat 1 : jeton d'une demande explicite de fiche,
   * émis par la coque. Chaque nouveau jeton vide la recherche, pour que la
   * fiche demandée s'affiche plutôt que le premier résultat d'une recherche
   * tapée plus tôt.
   */
  demande?: number;
  onSelectContact: (contactId: string) => void;
  onRetry: () => void;
  onOpenClassic: () => void;
}) {
  const [query, setQuery] = useState('');
  // Ajusté pendant le rendu (et non dans un effet) : la fiche demandée
  // s'affiche dès ce rendu-ci, sans une image intermédiaire du résultat de
  // la recherche.
  const [demandeVue, setDemandeVue] = useState(demande);
  if (demande !== demandeVue) {
    setDemandeVue(demande);
    setQuery('');
  }
  const contacts = resource.status === 'ready' ? resource.data : EMPTY_CONTACTS;
  const requete = query.trim();
  const filteredContacts = useMemo(
    () => (requete ? contacts.filter((contact) => contactMatchesQuery(contact, requete)) : contacts),
    [contacts, requete],
  );
  // Revue P-148, constat 5 : le carnet est plafonné (200 fiches). Une fiche
  // demandée qui n'y figure pas se lit par son identifiant, ou se dit
  // introuvable ; elle n'est jamais remplacée par la première du carnet.
  const aLire = resource.status === 'ready' && selectedContactId !== null
    && !contacts.some((contact) => contact.id === selectedContactId)
    ? selectedContactId
    : null;
  const [essai, setEssai] = useState(0);
  const [lecture, setLecture] = useState<LectureDeFiche | null>(null);
  useEffect(() => {
    if (!aLire) return;
    let vivant = true;
    getContact(aLire)
      .then((contact) => { if (vivant) setLecture({ id: aLire, essai, etat: 'prete', contact }); })
      .catch((err: unknown) => {
        if (!vivant) return;
        const introuvable = err instanceof ApiError && err.status === 404;
        setLecture({ id: aLire, essai, etat: introuvable ? 'introuvable' : 'panne', contact: null });
      });
    return () => { vivant = false; };
  }, [aLire, essai]);
  const lectureCourante = aLire && lecture?.id === aLire && lecture.essai === essai ? lecture : null;
  const etatDeLaLecture = aLire ? lectureCourante?.etat ?? 'lecture' : null;
  const ficheLue = lectureCourante?.contact ?? null;
  // Une recherche en cours garde la main sur la fiche montrée (la première
  // trouvée) ; sans recherche, seule la fiche demandée peut s'afficher.
  const choisi = filteredContacts.find((contact) => contact.id === selectedContactId)
    ?? (requete ? filteredContacts[0] ?? null : ficheLue ?? (selectedContactId === null ? contacts[0] ?? null : null));
  // B-1414 : la recherche porte sur les vraies fiches, l'écran n'affiche que
  // leur version masquée en démonstration (famille B-1080).
  const { enabled: demo, maskContact, maskText, populateMap } = useDemoMask();
  useEffect(() => {
    if (demo) populateMap(ficheLue ? [...contacts, ficheLue] : contacts, []);
  }, [demo, contacts, ficheLue, populateMap]);
  const vu = (contact: Contact): Contact => (demo ? maskContact(contact) : contact);
  const selectedContact = choisi ? vu(choisi) : null;

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-border px-5 py-4 pr-16">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">
          <Users className="h-3.5 w-3.5" />
          Mémoire locale
        </div>
        <h2 className="mt-2 text-xl font-bold tracking-[-0.02em] text-text">Contacts et contexte</h2>
        <p className="mt-1 text-sm text-text-muted">Lecture seule des fiches réellement enregistrées dans Thérèse.</p>
      </div>

      {resource.status === 'loading' ? (
        <div className="flex flex-1 items-center justify-center gap-2 text-sm text-text-muted">
          <Spinner taille="bouton" className="text-domaine-prospects" />
          Chargement de la mémoire…
        </div>
      ) : resource.status === 'error' ? (
        <div className="flex flex-1 items-center justify-center px-6 text-center">
          <div>
            <AlertCircle className="mx-auto h-5 w-5 text-warning" />
            <p className="mt-2 text-sm font-semibold text-text">{resource.error}</p>
            <button type="button" onClick={onRetry} className="mt-4 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink">
              Réessayer
            </button>
          </div>
        </div>
      ) : contacts.length === 0 ? (
        <EmptyContacts />
      ) : (
        <div className="grid min-h-0 flex-1 grid-cols-1 grid-rows-[minmax(160px,40%)_minmax(0,1fr)] sm:grid-cols-[210px_minmax(0,1fr)] sm:grid-rows-1">
          <aside className="min-h-0 border-b border-border bg-surface p-3 sm:border-b-0 sm:border-r">
            <div className="relative mb-3">
              <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-text-muted" />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                aria-label="Rechercher un contact"
                placeholder="Rechercher…"
                className="w-full rounded-md border border-border bg-surface-2 py-2 pl-8 pr-2 text-sm text-text outline-none focus:border-domaine-prospects"
              />
            </div>
            <div className="h-[calc(100%-46px)] space-y-1 overflow-y-auto">
              {filteredContacts.map((contact) => (
                <button
                  key={contact.id}
                  type="button"
                  onClick={() => onSelectContact(contact.id)}
                  aria-current={selectedContact?.id === contact.id ? 'true' : undefined}
                  className={`flex w-full items-center gap-2 rounded-md px-2 py-2 text-left ${
                    selectedContact?.id === contact.id ? 'bg-domaine-prospects-tint' : 'hover:bg-surface-2'
                  }`}
                >
                  <ContactAvatar contact={vu(contact)} className="h-7 w-7 text-xs" />
                  <span className="min-w-0 flex-1 truncate text-xs font-semibold text-text">{contactDisplayName(vu(contact))}</span>
                </button>
              ))}
              {filteredContacts.length === 0 && (
                <p className="px-2 py-4 text-center text-xs text-text-muted">Aucun contact trouvé.</p>
              )}
            </div>
          </aside>

          <div className="min-h-0 overflow-y-auto p-5">
            {!selectedContact && !requete && etatDeLaLecture === 'lecture' && (
              <div role="status" className="flex items-center gap-2 text-sm text-text-muted">
                <Spinner taille="bouton" className="text-domaine-prospects" />
                Lecture de la fiche…
              </div>
            )}
            {!selectedContact && !requete && etatDeLaLecture === 'introuvable' && (
              <div className="text-sm">
                <p className="font-semibold text-text">Fiche introuvable</p>
                <p className="mt-1 text-text-muted">Cette fiche n’existe plus dans la mémoire locale.</p>
              </div>
            )}
            {!selectedContact && !requete && etatDeLaLecture === 'panne' && (
              <div className="text-sm">
                <p className="font-semibold text-text">La fiche n’a pas pu être lue.</p>
                <button
                  type="button"
                  onClick={() => setEssai((n) => n + 1)}
                  className="mt-3 rounded-md bg-accent-fill px-3 py-2 text-sm font-semibold text-accent-ink"
                >
                  Réessayer
                </button>
              </div>
            )}
            {selectedContact && (
              <div>
                <div className="flex items-start gap-3">
                  <ContactAvatar contact={selectedContact} className="h-12 w-12 text-sm" />
                  <div className="min-w-0 flex-1">
                    <h3 className="text-lg font-bold text-text">{contactDisplayName(selectedContact)}</h3>
                    <p className="mt-0.5 text-xs text-text-muted">
                      {[selectedContact.company, selectedContact.stage && libelleDEtape(selectedContact.stage)].filter(Boolean).join(' · ') || 'Contact local'}
                    </p>
                  </div>
                </div>

                <div className="mt-5 grid gap-2">
                  {selectedContact.email && (
                    <div className="flex items-center gap-2 rounded-md border border-border bg-surface px-3 py-2.5 text-xs text-text">
                      <Mail className="h-3.5 w-3.5 text-domaine-prospects" />
                      {selectedContact.email}
                    </div>
                  )}
                  {selectedContact.phone && (
                    <div className="rounded-md border border-border bg-surface px-3 py-2.5 text-xs text-text">
                      {selectedContact.phone}
                    </div>
                  )}
                </div>

                <div className="mt-5">
                  <div className="text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">Notes de la fiche</div>
                  <div className="mt-2 min-h-24 whitespace-pre-wrap rounded-md border border-border bg-surface p-3 text-sm leading-6 text-text">
                    {selectedContact.notes ? maskText(selectedContact.notes) : 'Aucune note sur la fiche.'}
                  </div>
                </div>

                {selectedContact.tags && selectedContact.tags.length > 0 && (
                  <div className="mt-4 flex flex-wrap gap-1.5">
                    {selectedContact.tags.map((tag) => (
                      <span key={tag} className="rounded-full bg-domaine-prospects-tint px-2 py-1 text-xs font-semibold text-domaine-prospects">{tag}</span>
                    ))}
                  </div>
                )}

                {/* P-116 : pour une coach, la fiche cliente sans ses séances
                    n'a pas de sens. */}
                <ProchainesSeances contactId={selectedContact.id} aUneAdresse={Boolean(choisi?.email)} />

                {/* P-120 : les notes de séance et les échanges enregistrés
                    (activités) ne vivaient que dans la vue Pipeline. */}
                <section aria-label="Historique" className="mt-5">
                  <div className="text-xs font-semibold uppercase tracking-[0.12em] text-text-muted">Historique</div>
                  <div className="mt-2">
                    <ActivityTimeline key={selectedContact.id} contactId={selectedContact.id} compacte />
                  </div>
                </section>
              </div>
            )}
          </div>
        </div>
      )}

      <div className="border-t border-border bg-surface p-4">
        <BoutonOuvrirLaVue vue="memory" onOuvrir={onOpenClassic} />
      </div>
    </div>
  );
}
