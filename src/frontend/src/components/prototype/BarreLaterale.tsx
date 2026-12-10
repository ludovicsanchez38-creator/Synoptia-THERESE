/**
 * THÉRÈSE 0.90, lot 2 : la barre de gauche.
 *
 * Elle remplace le rail de 56 px de la 0.89 (choix q3, q5, q6 de la carte 04
 * et q1, q4 de la carte 05 de Ludo, 05/12/2026) :
 * - en haut : Nouvelle conversation et Accueil ;
 * - les rubriques (Projets à Connecteurs), repliées par défaut en un groupe
 *   comme Outils (Q10 de Ludo, 05/12) ; Connecteurs y est lui-même un groupe,
 *   qui porte les quatre connexions venues des Outils (Q2) ;
 * - la rubrique « Outils », repliée par défaut : les cartes de l'ancien
 *   « Plus d'outils » qui n'ont pas d'autre place (onze, plus « Tout le
 *   catalogue » en bas, Q1 et Q2) ;
 * - les fils récents, épinglés en tête, avec leur date et leurs actions
 *   (épingler, renommer, exporter, supprimer) ;
 * - en bas : Travaux, Contrôle des données, Aide, Paramètres, profil.
 *
 * Repliée, elle redevient une colonne d'icônes : chaque icône garde son nom
 * (libellé accessible et infobulle), les groupes s'ouvrent à côté.
 *
 * Chaque entrée porte `data-entree` : l'identifiant de la capacité ou de
 * l'action de la 0.89 qu'elle remplace. La garde de parité
 * (`pointsDEntree.test.tsx`) s'en sert pour vérifier que rien n'a été perdu.
 */
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import {
  AlertCircle,
  ChevronDown,
  ChevronRight,
  FileDown,
  History,
  Layers,
  MoreHorizontal,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Pin,
  PinOff,
  Settings,
  ShieldCheck,
  Trash2,
  User,
  Wrench,
} from '../../lib/icones';
import { useChatStore, type Conversation } from '../../stores/chatStore';
import { trierLesFils, updatedLabel } from '../../lib/filsDeLaBarre';
import {
  deleteConversation as supprimerAuMoteur,
  epinglerConversation as epinglerAuMoteur,
  exportConversation,
  renameConversation as renommerAuMoteur,
} from '../../services/api/chat';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { ConversationEphemereError, assurerConversationPersistee } from '../../lib/rattachementConversation';
import { useDemoMask } from '../../hooks/useDemoMask';
import { TraitementsIndicator } from '../traitements/TraitementsIndicator';
import { Aide } from '../Aide';
import { Spinner } from '../ui/Spinner';
import { Z_LAYER } from '../../styles/z-layers';
import { isMacPlatform } from '../../lib/platform';
import { classeDeLaBarre, raccourciDeLaBarre } from './surfacesDeLaCoque';
import { PoigneeDeLaBarre } from './PoigneeDuVolet';
import { IndiceDeDefilement } from './IndiceDeDefilement';
import { rubriquesDeplieesAuLancement } from '../../lib/rubriquesAuPremierLancement';

export interface EntreeDeBarre {
  /** Identifiant de la capacité ou de l'action de la 0.89 (garde de parité). */
  entree: string;
  libelle: string;
  icone: ReactNode;
  actif?: boolean;
  onClick: () => void;
  /** Un sous-groupe (Connecteurs, Q2) : ses entrées s'ouvrent sous lui. */
  enfants?: EntreeDeBarre[];
}

export const ICONE_DE_BARRE = 'h-[17px] w-[17px]';

function Ligne({ entree, repliee }: { entree: EntreeDeBarre; repliee: boolean }) {
  return (
    <button
      type="button"
      onClick={entree.onClick}
      aria-label={entree.libelle}
      title={entree.libelle}
      aria-current={entree.actif ? 'page' : undefined}
      data-entree={entree.entree}
      className={`flex h-8 shrink-0 items-center gap-2.5 rounded-sm text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
        repliee ? 'w-10 justify-center' : 'w-full px-2.5 text-left'
      } ${entree.actif ? 'bg-accent-tint font-semibold text-accent' : 'text-text-muted hover:bg-surface-2 hover:text-text'}`}
    >
      <span className="grid h-[18px] w-[18px] shrink-0 place-items-center" aria-hidden="true">{entree.icone}</span>
      {!repliee && <span className="min-w-0 truncate">{entree.libelle}</span>}
    </button>
  );
}

/**
 * Un groupe d'entrées : dépliable sous son titre quand la barre est dépliée,
 * ouvert à côté de l'icône quand elle est repliée.
 */
function Groupe({
  id,
  libelle,
  icone,
  entrees,
  repliee,
  ouvertParDefaut = false,
}: {
  id: string;
  libelle: string;
  icone: ReactNode;
  entrees: EntreeDeBarre[];
  repliee: boolean;
  ouvertParDefaut?: boolean;
}) {
  // Q6 des personas : un groupe ouvert par défaut ne naît pas en liste
  // flottante quand la barre est déjà repliée.
  const [ouvert, setOuvert] = useState(repliee ? false : ouvertParDefaut);
  const boutonRef = useRef<HTMLButtonElement>(null);
  const listeRef = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);
  const idListe = `barre-groupe-${id}`;
  // Replié, le groupe dit qu'il contient l'écran affiché (Q10 : les
  // rubriques sont repliées par défaut, la page ouverte reste repérable).
  const contientLActif = entrees.some((e) => e.actif || e.enfants?.some((c) => c.actif));
  const lignes = entrees.reduce((n, e) => n + 1 + (e.enfants?.length ?? 0), 0);

  // Un groupe ouvert ne devient pas une liste flottante parce que la barre se
  // replie (seule, quand la droite couvre la colonne) : il se referme.
  const [repliPrecedent, setRepliPrecedent] = useState(repliee);
  if (repliPrecedent !== repliee) {
    setRepliPrecedent(repliee);
    setOuvert(repliee ? false : ouvertParDefaut);
  }

  // Repliée, la liste flotte à côté : Échap et un clic ailleurs la ferment.
  const flottant = repliee && ouvert;
  useEffect(() => {
    if (!flottant) return;
    const rect = boutonRef.current?.getBoundingClientRect();
    if (rect) setPosition({ top: Math.max(8, Math.min(rect.top, window.innerHeight - 40 - lignes * 32)), left: rect.right + 8 });
    const retirer = pushEscapeHandler(() => {
      setOuvert(false);
      boutonRef.current?.focus();
    });
    const clicAilleurs = (event: MouseEvent) => {
      const cible = event.target as Node;
      if (listeRef.current?.contains(cible) || boutonRef.current?.contains(cible)) return;
      setOuvert(false);
    };
    document.addEventListener('mousedown', clicAilleurs);
    requestAnimationFrame(() => listeRef.current?.querySelector<HTMLButtonElement>('button')?.focus());
    return () => {
      retirer();
      document.removeEventListener('mousedown', clicAilleurs);
    };
  }, [flottant, lignes]);

  if (entrees.length === 0) return null;
  const choisir = (entree: EntreeDeBarre) => {
    if (repliee) setOuvert(false);
    entree.onClick();
  };

  return (
    <div className={repliee ? '' : 'flex flex-col gap-0.5'}>
      <button
        ref={boutonRef}
        type="button"
        onClick={() => setOuvert((v) => !v)}
        aria-expanded={ouvert}
        aria-controls={ouvert ? idListe : undefined}
        aria-label={repliee ? libelle : undefined}
        title={libelle}
        data-entree={`groupe:${id}`}
        className={`flex h-8 shrink-0 items-center gap-2.5 rounded-sm text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
          repliee ? 'w-10 justify-center' : 'w-full px-2.5 text-left'
        } ${ouvert ? 'text-text' : contientLActif ? 'font-semibold text-accent' : 'text-text-muted'} hover:bg-surface-2 hover:text-text`}
      >
        <span className="grid h-[18px] w-[18px] shrink-0 place-items-center" aria-hidden="true">{icone}</span>
        {!repliee && (
          <>
            <span className="min-w-0 flex-1 truncate">{libelle}</span>
            {ouvert ? <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" /> : <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />}
          </>
        )}
      </button>
      {ouvert && !repliee && (
        <div id={idListe} role="group" aria-label={libelle} className="ml-3 flex flex-col gap-0.5 border-l border-border pl-1.5">
          {entrees.map((e) => (e.enfants
            ? <Groupe key={e.entree} id={e.entree} libelle={e.libelle} icone={e.icone} entrees={e.enfants} repliee={false} />
            : <Ligne key={e.entree} entree={e} repliee={false} />))}
        </div>
      )}
      {flottant && position && createPortal(
        <div
          ref={listeRef}
          id={idListe}
          role="group"
          aria-label={libelle}
          data-dialog-allow
          style={{ top: position.top, left: position.left }}
          className={`fixed ${Z_LAYER.SIDEBAR} flex max-h-[calc(100dvh-16px)] w-64 flex-col gap-0.5 overflow-y-auto rounded-md border border-border bg-surface p-1.5 shadow-lg`}
        >
          <p className="px-2.5 pb-1 pt-0.5 text-xs font-semibold text-text-muted">{libelle}</p>
          {entrees.map((e) => (e.enfants ? (
            // Un sous-groupe flotte déplié sous son nom : une seule couche ouverte.
            e.enfants.length > 0 && (
              <div key={e.entree} role="group" aria-label={e.libelle} className="flex flex-col gap-0.5">
                <p className="px-2.5 pb-0.5 pt-1 text-xs font-semibold text-text-muted">{e.libelle}</p>
                <div className="ml-3 flex flex-col gap-0.5 border-l border-border pl-1.5">
                  {e.enfants.map((c) => (
                    <Ligne key={c.entree} entree={{ ...c, onClick: () => choisir(c) }} repliee={false} />
                  ))}
                </div>
              </div>
            )
          ) : (
            <Ligne key={e.entree} entree={{ ...e, onClick: () => choisir(e) }} repliee={false} />
          )))}
        </div>,
        document.body,
      )}
    </div>
  );
}

const FILS_AFFICHES = 30;

function FilDeLaBarre({
  conversation,
  actif,
  onOuvrir,
  onErreur,
}: {
  conversation: Conversation;
  actif: boolean;
  onOuvrir: () => void;
  onErreur: (message: string | null) => void;
}) {
  const { maskText } = useDemoMask();
  const renommerLocal = useChatStore((s) => s.renameConversation);
  const supprimerLocal = useChatStore((s) => s.deleteConversation);
  const epinglerLocal = useChatStore((s) => s.epinglerConversation);
  const [mode, setMode] = useState<'repos' | 'menu' | 'renommer' | 'supprimer'>('repos');
  const [titre, setTitre] = useState(conversation.title);
  const [positionDuMenu, setPositionDuMenu] = useState<{ top: number; left: number } | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const boutonMenuRef = useRef<HTMLButtonElement>(null);
  const champRef = useRef<HTMLInputElement>(null);
  const idMenu = useId();
  const titreAffiche = maskText(conversation.title || 'Nouvelle conversation');
  const date = updatedLabel(conversation.updatedAt);

  // Un menu, un renommage ou une confirmation se ferme d'abord à Échap
  // (première moitié de la cascade de la coque, comme le tiroir, B-992).
  useEffect(() => {
    if (mode === 'repos') return;
    const retirer = pushEscapeHandler(() => {
      setMode('repos');
      setTitre(conversation.title);
      requestAnimationFrame(() => boutonMenuRef.current?.focus());
    });
    if (mode === 'menu') {
      requestAnimationFrame(() => menuRef.current?.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus());
      const clicAilleurs = (event: MouseEvent) => {
        const cible = event.target as Node;
        if (menuRef.current?.contains(cible) || boutonMenuRef.current?.contains(cible)) return;
        setMode('repos');
      };
      document.addEventListener('mousedown', clicAilleurs);
      return () => {
        retirer();
        document.removeEventListener('mousedown', clicAilleurs);
      };
    }
    if (mode === 'renommer') requestAnimationFrame(() => champRef.current?.select());
    return retirer;
  }, [mode, conversation.title]);

  const naviguerDansLeMenu = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    event.preventDefault();
    const items = Array.from(menuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? []);
    const i = items.indexOf(document.activeElement as HTMLButtonElement);
    const suivant = event.key === 'ArrowDown' ? (i + 1) % items.length : (i - 1 + items.length) % items.length;
    items[suivant]?.focus();
  };

  async function enregistrerLeTitre() {
    const nouveau = titre.trim();
    setMode('repos');
    if (!nouveau || nouveau === conversation.title) { setTitre(conversation.title); return; }
    const precedent = conversation.title;
    renommerLocal(conversation.id, nouveau);
    // Q4 de Ludo (05/12) : renommer enregistre d'abord la conversation.
    let id = conversation.id;
    try {
      id = await assurerConversationPersistee(conversation.id);
      await renommerAuMoteur(id, nouveau);
      onErreur(null);
    } catch (erreur) {
      // Une conversation éphémère ne s'enregistre jamais : le titre reste local.
      if (erreur instanceof ConversationEphemereError) return;
      renommerLocal(id, precedent);
      onErreur('Le renommage n’a pas pu être enregistré.');
    }
  }

  async function basculerLEpingle() {
    setMode('repos');
    const precedent = conversation.pinnedAt ?? null;
    const epingler = !precedent;
    epinglerLocal(conversation.id, epingler ? new Date().toISOString() : null);
    // Q4 de Ludo (05/12) : épingler enregistre d'abord la conversation.
    let id = conversation.id;
    try {
      id = await assurerConversationPersistee(conversation.id);
      const reponse = await epinglerAuMoteur(id, epingler);
      epinglerLocal(id, reponse.pinned_at ?? null);
      onErreur(null);
    } catch (erreur) {
      // Une conversation éphémère ne s'enregistre jamais : l'épingle reste locale.
      if (erreur instanceof ConversationEphemereError) return;
      epinglerLocal(id, precedent);
      onErreur(epingler ? 'La conversation n’a pas pu être épinglée.' : 'La conversation n’a pas pu être désépinglée.');
    }
  }

  async function confirmerLaSuppression() {
    try {
      if (conversation.synced) await supprimerAuMoteur(conversation.id);
      supprimerLocal(conversation.id);
      onErreur(null);
    } catch {
      setMode('repos');
      onErreur('La conversation n’a pas pu être supprimée.');
    }
  }

  if (mode === 'renommer') {
    return (
      <li className="px-1 py-0.5">
        <input
          ref={champRef}
          value={titre}
          maxLength={120}
          onChange={(e) => setTitre(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') { e.preventDefault(); void enregistrerLeTitre(); }
          }}
          onBlur={() => void enregistrerLeTitre()}
          aria-label="Nouveau titre de la conversation"
          className="h-8 w-full rounded-sm border border-accent bg-surface px-2 text-sm text-text outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
      </li>
    );
  }

  if (mode === 'supprimer') {
    return (
      <li className="mx-1 my-0.5 rounded-sm border border-error/30 bg-[var(--color-error-tint)] p-2" role="group" aria-label={`Supprimer ${titreAffiche}`}>
        <p className="text-xs font-semibold text-text">Supprimer définitivement cette conversation ?</p>
        <div className="mt-1.5 flex gap-1.5">
          <button type="button" onClick={() => void confirmerLaSuppression()} className="rounded-sm border border-error/40 bg-surface px-2 py-1 text-sm font-semibold text-error-ink hover:bg-error/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">Supprimer</button>
          <button type="button" autoFocus onClick={() => setMode('repos')} className="rounded-sm border border-border px-2 py-1 text-sm font-semibold text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">Annuler</button>
        </div>
      </li>
    );
  }

  return (
    <li className="group relative">
      <button
        type="button"
        onClick={onOuvrir}
        aria-current={actif ? 'page' : undefined}
        title={`${titreAffiche} · ${date}`}
        data-testid="barre-fil"
        className={`flex h-8 w-full items-center gap-1.5 rounded-sm pl-2.5 pr-8 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
          actif ? 'bg-accent-tint font-semibold text-text' : 'text-text hover:bg-surface-2'
        }`}
      >
        {conversation.pinnedAt && <Pin className="h-3 w-3 shrink-0 text-accent" aria-label="Épinglée" />}
        <span className="min-w-0 flex-1 truncate">{titreAffiche}</span>
        <span className="shrink-0 text-xs font-normal text-text-muted group-hover:invisible group-focus-within:invisible">{date}</span>
      </button>
      <button
        ref={boutonMenuRef}
        type="button"
        onClick={(event) => {
          // Le milieu de la barre défile : un menu absolu y serait rogné. Il
          // flotte au-dessus de la page, collé au bouton, dans la fenêtre.
          const rect = event.currentTarget.getBoundingClientRect();
          const hauteur = conversation.synced ? 200 : 130;
          setPositionDuMenu({
            top: rect.bottom + 4 + hauteur > window.innerHeight ? Math.max(8, rect.top - hauteur - 4) : rect.bottom + 4,
            left: Math.max(8, rect.right - 192),
          });
          setMode((m) => (m === 'menu' ? 'repos' : 'menu'));
        }}
        aria-label={`Actions pour ${titreAffiche}`}
        title="Épingler, renommer, exporter, supprimer"
        aria-haspopup="menu"
        aria-expanded={mode === 'menu'}
        aria-controls={mode === 'menu' ? idMenu : undefined}
        className={`absolute right-1 top-1 grid h-6 w-6 place-items-center rounded-sm text-text-muted hover:bg-surface hover:text-text focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
          mode === 'menu' ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100'
        }`}
      >
        <MoreHorizontal className="h-3.5 w-3.5" />
      </button>
      {mode === 'menu' && positionDuMenu && createPortal(
        <div
          ref={menuRef}
          id={idMenu}
          role="menu"
          aria-label={`Actions pour ${titreAffiche}`}
          onKeyDown={naviguerDansLeMenu}
          data-dialog-allow
          style={{ top: positionDuMenu.top, left: positionDuMenu.left }}
          className={`fixed ${Z_LAYER.SIDEBAR} w-48 rounded-md border border-border bg-surface py-1 shadow-xl`}
        >
          <button role="menuitem" tabIndex={-1} type="button" onClick={() => void basculerLEpingle()} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-text hover:bg-surface-2 focus:bg-surface-2 focus:outline-none">
            {conversation.pinnedAt ? <PinOff className="h-3.5 w-3.5" /> : <Pin className="h-3.5 w-3.5" />}
            {conversation.pinnedAt ? 'Désépingler' : 'Épingler'}
          </button>
          <button role="menuitem" tabIndex={-1} type="button" onClick={() => { setTitre(conversation.title); setMode('renommer'); }} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-text hover:bg-surface-2 focus:bg-surface-2 focus:outline-none">
            <Pencil className="h-3.5 w-3.5" />Renommer
          </button>
          {conversation.synced && (
            <>
              <button role="menuitem" tabIndex={-1} type="button" onClick={() => { setMode('repos'); void exportConversation(conversation.id, 'md').then(() => onErreur(null)).catch(() => onErreur('L’export Markdown a échoué.')); }} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-text hover:bg-surface-2 focus:bg-surface-2 focus:outline-none">
                <FileDown className="h-3.5 w-3.5" />Exporter en Markdown
              </button>
              <button role="menuitem" tabIndex={-1} type="button" onClick={() => { setMode('repos'); void exportConversation(conversation.id, 'docx').then(() => onErreur(null)).catch(() => onErreur('L’export Word a échoué.')); }} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-text hover:bg-surface-2 focus:bg-surface-2 focus:outline-none">
                <FileDown className="h-3.5 w-3.5" />Exporter en Word
              </button>
            </>
          )}
          <button role="menuitem" tabIndex={-1} type="button" onClick={() => setMode('supprimer')} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-error hover:bg-[var(--color-error-tint)] focus:bg-[var(--color-error-tint)] focus:outline-none">
            <Trash2 className="h-3.5 w-3.5" />Supprimer
          </button>
        </div>,
        document.body,
      )}
    </li>
  );
}

export interface BasDeBarre {
  onControleDesDonnees: () => void;
  controleOuvert: boolean;
  onParametres: () => void;
  onProfil: () => void;
  etatDuProfil: 'loading' | 'loaded' | 'error';
  nomAffiche: string | null;
  espace: string;
}

export function BarreLaterale({
  repliee,
  onBasculer,
  entreesDuHaut,
  rubriques,
  outils,
  onOuvrirConversation,
  conversationOuverte,
  onToutesLesConversations,
  bas,
}: {
  repliee: boolean;
  onBasculer: () => void;
  entreesDuHaut: EntreeDeBarre[];
  rubriques: EntreeDeBarre[];
  outils: EntreeDeBarre[];
  onOuvrirConversation: (id: string) => void;
  conversationOuverte: boolean;
  onToutesLesConversations: () => void;
  bas: BasDeBarre;
}) {
  const conversations = useChatStore((s) => s.conversations);
  const courante = useChatStore((s) => s.currentConversationId);
  const fils = useMemo(() => trierLesFils(conversations).slice(0, FILS_AFFICHES), [conversations]);
  const [erreur, setErreur] = useState<string | null>(null);
  // Une icône à lui : celle de Projets aurait fait croire à deux Projets.
  const iconeRubriques = <Layers className={ICONE_DE_BARRE} />;
  const [rubriquesOuvertesAuLancement] = useState(rubriquesDeplieesAuLancement);
  const rubriquesEtFilsRef = useRef<HTMLDivElement>(null);

  const libelleProfil = bas.etatDuProfil === 'loading'
    ? 'Chargement du profil…'
    : bas.etatDuProfil === 'error'
      ? 'Profil indisponible - ouvrir le profil'
      : 'Ouvrir le profil';

  return (
    <nav
      data-dialog-allow
      aria-label="Navigation principale"
      data-testid="barre-laterale"
      data-repliee={repliee ? 'true' : 'false'}
      className={classeDeLaBarre(repliee)}
    >
      <div className="contents [@media(max-height:400px)]:block [@media(max-height:400px)]:overflow-y-auto">
        <div className={`mb-1 flex w-full ${repliee ? 'justify-center' : 'justify-end'}`}>
          <button
            type="button"
            onClick={onBasculer}
            aria-label={repliee ? 'Déplier la barre latérale' : 'Replier la barre latérale'}
            title={`${repliee ? 'Déplier la barre latérale' : 'Replier la barre latérale'} (${raccourciDeLaBarre()})`}
            aria-keyshortcuts={isMacPlatform() ? 'Meta+Shift+S' : 'Control+Shift+S'}
            aria-expanded={!repliee}
            className="grid h-8 w-8 place-items-center rounded-sm text-text-muted hover:bg-surface-2 hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {repliee ? <PanelLeftOpen className={ICONE_DE_BARRE} /> : <PanelLeftClose className={ICONE_DE_BARRE} />}
          </button>
        </div>

        <div className={`flex w-full flex-col gap-0.5 ${repliee ? 'items-center' : ''}`}>
          {entreesDuHaut.map((e) => <Ligne key={e.entree} entree={e} repliee={repliee} />)}
        </div>

        {/* La zone centrale défile, sauf lorsque toute la barre doit défiler. */}
        <div className="relative mt-2 flex min-h-0 w-full flex-1 border-t border-border [@media(max-height:400px)]:flex-none">
          <div ref={rubriquesEtFilsRef} className="min-h-0 w-full overflow-y-auto [@media(max-height:400px)]:overflow-visible">
            <div className={`flex flex-col gap-0.5 pt-2 ${repliee ? 'items-center' : ''}`}>
              {/* Q10 de Ludo (05/12) : les rubriques sont repliées par défaut, comme Outils. */}
              {/* Q6 des personas (05/12) : dépliées au premier lancement seulement. */}
              <Groupe id="rubriques" libelle="Rubriques" icone={iconeRubriques} entrees={rubriques} repliee={repliee} ouvertParDefaut={rubriquesOuvertesAuLancement} />
              <Groupe id="outils" libelle="Outils" icone={<Wrench className={ICONE_DE_BARRE} />} entrees={outils} repliee={repliee} />

              {repliee ? (
                <div className="mt-2 flex flex-col items-center gap-0.5 border-t border-border pt-2">
                  <Ligne entree={{ entree: 'conversations.toggle', libelle: 'Conversations', icone: <History className={ICONE_DE_BARRE} />, onClick: onToutesLesConversations }} repliee />
                </div>
              ) : (
                <section aria-labelledby="barre-recents" className="mt-2 flex flex-col border-t border-border pt-2">
                  <div className="mb-1 flex items-center justify-between px-2.5">
                    <span id="barre-recents" className="text-xs font-semibold uppercase tracking-[0.06em] text-text-muted">Récents</span>
                    <button
                      type="button"
                      onClick={onToutesLesConversations}
                      data-entree="conversations.toggle"
                      aria-label="Tout voir les conversations"
                      title="Toutes les conversations : rechercher, filtrer par projet"
                      className="rounded-sm px-1.5 py-0.5 text-sm font-semibold text-accent hover:bg-accent-tint focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      Tout voir
                    </button>
                  </div>
                  {erreur && <p role="alert" className="mx-1 mb-1 rounded-sm bg-[var(--color-error-tint)] px-2 py-1 text-xs text-error">{erreur}</p>}
                  <ul aria-labelledby="barre-recents" className="flex flex-col">
                    {fils.length === 0 && <li className="px-2.5 py-1.5 text-sm text-text-muted">Aucune conversation pour l’instant.</li>}
                    {fils.map((c) => (
                      <FilDeLaBarre
                        key={c.id}
                        conversation={c}
                        actif={conversationOuverte && courante === c.id}
                        onOuvrir={() => onOuvrirConversation(c.id)}
                        onErreur={setErreur}
                      />
                    ))}
                  </ul>
                </section>
              )}
            </div>
          </div>
          {!repliee && <IndiceDeDefilement cible={rubriquesEtFilsRef} variante="fondu" />}
        </div>

        <div className={`mt-1 flex w-full flex-col gap-0.5 border-t border-border pt-2 ${repliee ? 'items-center' : ''}`}>
          <TraitementsIndicator variante="barre" libelleVisible={!repliee} />
          <Ligne
            entree={{ entree: 'controle-des-donnees', libelle: 'Contrôle des données', icone: <ShieldCheck className={ICONE_DE_BARRE} />, actif: bas.controleOuvert, onClick: bas.onControleDesDonnees }}
            repliee={repliee}
          />
          <div
            data-entree="aide"
            className={repliee ? '' : '[&>button]:h-8 [&>button]:w-full [&>button]:justify-start [&>button]:gap-2.5 [&>button]:px-2.5 [&>button]:font-normal [&>button]:text-text-muted'}
          >
            <Aide compact={repliee} />
          </div>
          <Ligne entree={{ entree: 'settings.open', libelle: 'Paramètres', icone: <Settings className={ICONE_DE_BARRE} />, onClick: bas.onParametres }} repliee={repliee} />
          <button
            type="button"
            data-testid="shell-profile-button"
            data-entree="profile"
            onClick={bas.onProfil}
            disabled={bas.etatDuProfil === 'loading'}
            aria-label={libelleProfil}
            title={bas.etatDuProfil === 'loading' ? 'Chargement du profil…' : 'Ouvrir le profil'}
            className={`mt-1 flex items-center gap-2.5 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-70 ${repliee ? 'justify-center' : 'w-full px-1 py-1 text-left hover:bg-surface-2'}`}
          >
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-accent-fill text-xs font-bold text-accent-ink">
              {bas.etatDuProfil === 'loading' ? (
                <Spinner taille="bouton" />
              ) : bas.etatDuProfil === 'error' ? (
                <AlertCircle className="h-4 w-4" aria-hidden="true" />
              ) : bas.nomAffiche ? (
                bas.nomAffiche.slice(0, 2).toLocaleUpperCase('fr-FR')
              ) : (
                <User className="h-4 w-4" aria-hidden="true" />
              )}
            </span>
            {!repliee && (
              <span className="min-w-0" aria-hidden="true">
                <span className="block truncate text-sm font-semibold text-text">{bas.nomAffiche ?? 'Profil'}</span>
                <span className="block truncate text-xs text-text-muted">{bas.espace}</span>
              </span>
            )}
          </button>
        </div>
      </div>
      {/* 0.91 (17 ter) : la poignée de largeur, sur le bord droit, dépliée
          seulement ; en dernier pour garder l'ordre de tabulation de la 0.90. */}
      {!repliee && <PoigneeDeLaBarre />}
    </nav>
  );
}
