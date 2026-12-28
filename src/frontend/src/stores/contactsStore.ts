/**
 * THÉRÈSE v2 - Contacts Store
 *
 * Source de vérité UNIQUE des contacts (P4 - Chantier B revue produit).
 * Mémoire et CRM consomment ce store ; aucun autre store ne duplique les contacts.
 * Règle : aucune mutation locale avant confirmation de l'API (anti-faux-succès).
 */

import { create } from 'zustand';
import { updateContactStage as apiUpdateContactStage, type Contact } from '../services/api';
import {
  listContacts as apiListContacts,
  getContact as apiGetContact,
  createContact as apiCreateContact,
  updateContact as apiUpdateContact,
  deleteContact as apiDeleteContact,
  searchMemory as apiSearchMemory,
} from '../services/api/memory';
import { replierPourRecherche } from '../lib/replierPourRecherche';
import { toutLeCarnet } from '../lib/toutLeCarnet';

/** B-1391 : une mise à jour peut porter la version lue par le formulaire. */
export type MiseAJourDeContact = Partial<Contact> & { version_lue?: string };

/** Plafond du GET /contacts (le=200), et nombre de fiches montrées d'un coup. Le carnet, lui, se lit en entier (`toutLeCarnet`). */
export const PLAFOND_CONTACTS = 200;

interface ContactsStore {
  contacts: Contact[];
  /** Résultats de recherche sémantique ; null = pas de recherche active (on affiche `contacts`). */
  searchResults: Contact[] | null;
  loading: boolean;
  loaded: boolean;
  error: string | null;
  selectedContactId: string | null;
  /** Par contact, null pendant l’écriture et un message en cas de refus. */
  etatsEtapeCrm: ReadonlyMap<string, string | null>;
  /** True = le carnet a d'autres fiches que celles lues ici (plus de cinq mille, ou une page en panne). */
  truncated: boolean;

  fetchContacts: () => Promise<void>;
  createContact: (data: Partial<Contact>) => Promise<Contact>;
  updateContact: (id: string, patch: MiseAJourDeContact) => Promise<void>;
  changerEtapeCrm: (id: string, étape: string) => Promise<void>;
  deleteContact: (id: string) => Promise<void>;
  search: (query: string) => Promise<void>;
  setSelectedContact: (id: string | null) => void;
  upsertLocal: (contact: Contact) => void;
  removeLocal: (id: string) => void;
}

/**
 * Correspondance locale sur le nom, les coordonnées ou l’entreprise.
 * B-1350 : casse ET accents repliés, « helene » trouve « Hélène ».
 */
export function contactMatchesQuery(contact: Contact, query: string): boolean {
  const q = replierPourRecherche(query);
  const nomComplet = [contact.first_name, contact.last_name].filter(Boolean).join(' ');
  const separateursTelephone = /[ .+()\u00a0\u202f-]/g;
  const chiffres = q.replace(separateursTelephone, '');
  const telephone = contact.phone?.replace(separateursTelephone, '');
  if (/^[0-9]+$/.test(chiffres) && telephone?.includes(chiffres)) {
    return true;
  }
  return [contact.first_name, contact.last_name, nomComplet, contact.company, contact.email].some(
    (champ) => replierPourRecherche(champ ?? '').includes(q),
  );
}

/** Correspondance littérale élargie aux notes, pour les fiches renvoyées par le moteur. */
function correspondLitteralement(contact: Contact, query: string): boolean {
  return (
    contactMatchesQuery(contact, query) ||
    replierPourRecherche(contact.notes ?? '').includes(replierPourRecherche(query))
  );
}

/** Fusionne deux listes de contacts en dédupliquant par id (la première prime). */
function mergeContactsById(primary: Contact[], extra: Contact[]): Contact[] {
  const seen = new Set(primary.map((c) => c.id));
  return [...primary, ...extra.filter((c) => !seen.has(c.id))];
}

/** B-977 : numéro de la dernière recherche lancée. */
let derniereRecherche = 0;

export const useContactsStore = create<ContactsStore>((set, get) => ({
  contacts: [],
  searchResults: null,
  loading: false,
  loaded: false,
  error: null,
  selectedContactId: null,
  etatsEtapeCrm: new Map(),
  truncated: false,

  changerEtapeCrm: async (id, étape) => {
    // La carte et la fiche partagent la même écriture, même après un remontage du CRM.
    if (get().etatsEtapeCrm.get(id) === null) return;
    const marquer = (message?: string | null) => {
      set((état) => {
        const etatsEtapeCrm = new Map(état.etatsEtapeCrm);
        if (message === undefined) etatsEtapeCrm.delete(id);
        else etatsEtapeCrm.set(id, message);
        return { etatsEtapeCrm };
      });
    };
    marquer(null);
    try {
      get().upsertLocal(await apiUpdateContactStage(id, étape));
      marquer();
    } catch (cause) {
      const détail = cause instanceof Error && cause.message;
      marquer(détail || 'Impossible de changer l’étape');
    }
  },

  fetchContacts: async () => {
    set({ loading: true, error: null });
    try {
      const { contacts, incomplet } = await toutLeCarnet(apiListContacts);
      set({
        contacts,
        loading: false,
        loaded: true,
        error: null,
        truncated: incomplet,
      });
    } catch (e) {
      set({ loading: false, loaded: false, error: 'Impossible de charger les contacts.' });
      throw e;
    }
  },

  createContact: async (data) => {
    // Confirmation API AVANT toute mutation locale (pas de faux succès).
    const created = await apiCreateContact(data);
    get().upsertLocal(created);
    return created;
  },

  updateContact: async (id, patch) => {
    const updated = await apiUpdateContact(id, patch);
    get().upsertLocal(updated);
  },

  deleteContact: async (id) => {
    await apiDeleteContact(id);
    get().removeLocal(id);
  },

  search: async (query) => {
    // B-977 : seule la dernière recherche lancée écrit son résultat. Une
    // réponse arrivée en retard (recherche sémantique lente) remplaçait la
    // liste de la requête en cours.
    const numero = ++derniereRecherche;
    const toujoursCourante = () => numero === derniereRecherche;
    const q = query.trim();
    if (!q) {
      set({ searchResults: null, loading: false });
      return;
    }
    set({ loading: true });
    // Filtre local immédiat : garantit qu'on retrouve TOUJOURS
    // par le nom (régression P5 trouvée par Syn : la recherche sémantique pure cachait
    // les contacts au lieu de les trouver).
    const local = get().contacts.filter((c) => contactMatchesQuery(c, q));
    try {
      const res = await apiSearchMemory(q, ['contacts']);
      // Le backend renvoie des HITS (id + entity_type), pas des contacts complets.
      // On résout les hits 'contact' en contacts complets via le store (sinon la
      // moitié sémantique est morte en UI, régression trouvée par Syn).
      const byId = new Map(get().contacts.map((c) => [c.id, c]));
      const semanticIds = (res.results ?? [])
        .filter((r) => r.entity_type === 'contact')
        .map((r) => r.id);
      // Lot F : un hit hors des 200 chargés était jeté. Le backend l'a
      // trouvé, on va chercher la fiche plutôt que de dire « rien ».
      const manquants = semanticIds.filter((id) => !byId.has(id));
      if (manquants.length > 0) {
        const fiches = await Promise.all(
          manquants.map((id) => apiGetContact(id).catch(() => null)),
        );
        for (const fiche of fiches) {
          if (fiche) byId.set(fiche.id, fiche);
        }
      }
      const semantic = semanticIds
        .map((id) => byId.get(id))
        .filter((c): c is Contact => !!c);
      // B-1350 : un nom est une recherche exacte. Dès qu'une fiche correspond
      // littéralement, les simples ressemblances sont écartées (« helene »
      // rendait tout le carnet, chaque voisin au-dessus du seuil). La moitié
      // sémantique ne sert que quand rien ne correspond.
      const litteraux = mergeContactsById(
        local,
        semantic.filter((c) => correspondLitteralement(c, q)),
      );
      const trouves = litteraux.length > 0 ? litteraux : semantic;
      if (toujoursCourante()) set({ searchResults: trouves, loading: false });
    } catch {
      // Sémantique indisponible : la recherche reste utilisable via le filtre local.
      if (toujoursCourante()) set({ searchResults: local, loading: false });
    }
  },

  setSelectedContact: (id) => set({ selectedContactId: id }),

  upsertLocal: (contact) =>
    set((state) => {
      const exists = state.contacts.some((c) => c.id === contact.id);
      return {
        contacts: exists
          ? state.contacts.map((c) => (c.id === contact.id ? contact : c))
          : [contact, ...state.contacts],
        // B-565 : pendant une recherche active, l'écran lit searchResults ;
        // un instantané périmé y renvoyait l'ancienne valeur au serveur.
        searchResults: state.searchResults
          ? state.searchResults.map((c) => (c.id === contact.id ? contact : c))
          : state.searchResults,
      };
    }),

  removeLocal: (id) =>
    set((state) => ({
      contacts: state.contacts.filter((c) => c.id !== id),
      searchResults: state.searchResults
        ? state.searchResults.filter((c) => c.id !== id)
        : state.searchResults,
    })),
}));
