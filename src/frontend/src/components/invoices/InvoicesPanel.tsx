import { ouvrirPdfFacture } from '../../lib/pdfLocaux';
import './tableauFactures.css';
/**
 * THÉRÈSE v2 - Invoices Panel
 *
 * Panel principal pour la gestion de facturation.
 * Phase 4 - Invoicing
 */

import { useRelireApresUnGeste } from '../../lib/listesARelire';
import { useDemoMask } from '../../hooks/useDemoMask';
import { gesteBloqueEnDemo } from '../../lib/gesteEnDemo';
import { montantAvecDevise } from '../../lib/devise';
import { useEffect, useId, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertCircle, FileText, Search, X } from '../../lib/icones';
import { filtresAvecType, statutsProposesPour, useInvoiceStore } from '../../stores/invoiceStore';
import { useStatusStore } from '../../stores/statusStore';
import { useBillingProfileStore } from '../../stores/billingProfileStore';
import { listInvoices, deleteInvoice, generateInvoicePDF, type Invoice } from '../../services/api';
import { PremierNumero } from './PremierNumero';
import { InvoiceForm } from './InvoiceForm';
import { libellesDeLaPiece } from './libellesPiece';
import { cn } from '../../lib/utils';
import { Z_LAYER } from '../../styles/z-layers';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { sortieRetenueParUneSaisie } from '../../lib/saisieEnCours';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { BoutonNouveau } from '../ui/BoutonNouveau';
import { Carte } from '../ui/Carte';
import { Input } from '../ui/Input';
import { EtatVide } from '../ui/EtatVide';
import { replierPourRecherche } from '../../lib/replierPourRecherche';
import { Etiquette } from '../ui/Etiquette';
import { Segments } from '../ui/Segments';
import { Squelette } from '../ui/Squelette';
import { libelleStatutPiece } from './statutsFacture';
import { cellulesStatut, compteurPieces, libelleAccessiblePiece, numeroAffiche, pieceEstEmise, resteAMontrer, sousLignePiece } from './presentationFacture';

/** Lot F : le GET factures plafonne à 100. Atteint = liste incomplète. */
const PLAFOND_FACTURES = 100;
/** Cinq mille pièces lues au plus pour une recherche. */
const PAGES_AU_PLUS = 50;

const OPTIONS_TYPE = [
  { id: 'all', label: 'Tout' },
  { id: 'devis', label: 'Devis' },
  { id: 'facture', label: 'Factures' },
  { id: 'avoir', label: 'Avoirs' },
] as const;

const SQUELETTES = ['w-24', 'w-[60%]', 'w-20', 'w-16', 'w-16', 'w-12'] as const;

/**
 * B-1387 (Nathalie, Zoé, cycle 13) : à 125 % ou à 800 px, le tableau débordait
 * de son cadre et le montant, « PDF » et « Supprimer » sortaient de la vue. La
 * dernière colonne (montant et actions) reste collée au bord droit du cadre
 * quand le reste défile ; son fond suit celui de la rangée survolée.
 */
const COLONNE_COLLEE = 'sticky right-0 z-[1] bg-surface border-l border-border';

interface InvoicesPanelProps {
  standalone?: boolean;
}

export function InvoicesPanel({ standalone = false }: InvoicesPanelProps) {
  const { enabled: demonstration, maskContact } = useDemoMask();
  const {
    isInvoicePanelOpen,
    setIsInvoicePanelOpen,
    invoices,
    setInvoices,
    getFilteredInvoices,
    filters,
    setFilters,
    removeInvoice,
    updateInvoiceInStore,
    listeTronquee,
  } = useInvoiceStore();

  const addNotification = useStatusStore((s) => s.addNotification);
  const profilPdfManquant = useBillingProfileStore((s) => s.missingPdf);
  const lireProfilFacturation = useBillingProfileStore((s) => s.refresh);

  const [isLoading, setIsLoading] = useState(false);
  const [recherche, setRecherche] = useState('');
  const [loadError, setLoadError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [editingInvoice, setEditingInvoice] = useState<Invoice | null>(null);
  const [factureACorriger, setFactureACorriger] = useState<Invoice | null>(null);
  const [deletingInvoice, setDeletingInvoice] = useState<Invoice | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const deleteDialogRef = useRef<HTMLDivElement>(null);
  const creationRef = useRef<HTMLButtonElement>(null);
  const retourSuppressionRef = useRef<HTMLDivElement | null>(null);
  const tableauRef = useRef<HTMLDivElement>(null);
  const contenuTableauRef = useRef<HTMLTableElement>(null);
  const indiceColonnesId = useId();
  const indicePdfId = useId();
  const [colonnesHorsCadre, setColonnesHorsCadre] = useState({ gauche: false, droite: false });
  const effectiveOpen = standalone || isInvoicePanelOpen;
  useEffect(() => {
    if (effectiveOpen) void lireProfilFacturation();
  }, [effectiveOpen, lireProfilFacturation]);
  useDialogFocusTrap(deleteDialogRef, {
    active: Boolean(deletingInvoice) && effectiveOpen,
    isolateBackground: true,
  });
  // Pendant l'appel, les deux boutons sont désactivés : le conteneur garde
  // le focus et retient Tab jusqu'au retour de l'API.
  useEffect(() => {
    if (isDeleting) deleteDialogRef.current?.focus();
  }, [isDeleting]);
  useEffect(() => {
    const origine = retourSuppressionRef.current;
    if (deletingInvoice || !origine) return;
    retourSuppressionRef.current = null;
    // Le bouton de la ligne supprimée n'existe plus. Reprendre sur l'action
    // persistante, après le retrait d'inert, sauf si le focus a changé de vue.
    if (effectiveOpen && (document.activeElement === document.body || origine.contains(document.activeElement))) {
      creationRef.current?.focus();
    }
  }, [deletingInvoice, effectiveOpen]);

  // #287 : « Supprimer la facture ? » prend Échap sur la pile ; sinon la touche
  // remonte à la coque, qui replie toute la vue Facturer.
  useEffect(() => {
    if (!deletingInvoice) return;
    return pushEscapeHandler(() => {
      if (!isDeleting) setDeletingInvoice(null);
    });
  }, [deletingInvoice, isDeleting]);

  const derniereLecture = useRef(0);
  // Lot F : recharger quand le filtre change. Avant, le filtre tournait
  // dans les 50 plus récentes : « Payée » vide alors que mille payées
  // étaient plus anciennes.
  useEffect(() => {
    if (effectiveOpen) {
      loadInvoices();
    }
    return () => { derniereLecture.current += 1; };
  }, [effectiveOpen, filters.status, filters.document_type, filters.contact_id]);

  useRelireApresUnGeste(effectiveOpen, () => {
    void lireProfilFacturation();
    void loadInvoices();
  });

  async function loadInvoices() {
    // Une lecture précédente ne peut ni remplacer la liste du filtre
    // courant, ni annoncer une erreur ou une fin de chargement à sa place.
    const lecture = ++derniereLecture.current;
    setIsLoading(true);
    setLoadError(null);
    try {
      const courants = useInvoiceStore.getState().filters;
      const data = await listInvoices({
        limit: PLAFOND_FACTURES,
        status:
          courants.status && courants.status !== 'all' ? courants.status : undefined,
        document_type: courants.document_type,
        contact_id: courants.contact_id,
      });
      if (lecture !== derniereLecture.current) return;
      setInvoices(data, data.length >= PLAFOND_FACTURES);
    } catch (error) {
      if (lecture !== derniereLecture.current) return;
      console.error('Failed to load invoices:', error);
      // B-009 : sans cette ligne, l'échec s'ajoutait aux affirmations du
      // chargement précédent au lieu de les remplacer - « 0+ document », le
      // bandeau de troncature et le message d'échec ensemble à l'écran. La
      // liste et son drapeau tombent d'un seul geste : rien ne peut plus
      // décrire des données qui ne sont plus là.
      setInvoices([], false);
      setLoadError('Impossible de charger les devis, factures et avoirs pour le moment.');
    } finally {
      if (lecture === derniereLecture.current) setIsLoading(false);
    }
  }

  // 0.94 : cent pièces, et rien pour voir la cent unième. La suite se demande page après page ; une recherche les lit toutes,
  // sinon elle dirait « rien » d'une facture qui existe.
  const [suiteEnCours, setSuiteEnCours] = useState(false);
  const chercher = replierPourRecherche(recherche.trim());
  const rechercheActive = Boolean(chercher);
  async function lireLaSuite(toutes: boolean) {
    const lecture = derniereLecture.current;
    setSuiteEnCours(true);
    try {
      for (let page = 0; page < PAGES_AU_PLUS; page += 1) {
        const { invoices: lues, filters: courants } = useInvoiceStore.getState();
        const suite = await listInvoices({
          skip: lues.length, limit: PLAFOND_FACTURES,
          status: courants.status && courants.status !== 'all' ? courants.status : undefined,
          document_type: courants.document_type, contact_id: courants.contact_id,
        });
        if (lecture !== derniereLecture.current) return;
        const connues = new Set(lues.map((piece) => piece.id));
        const neuves = suite.filter((piece) => !connues.has(piece.id));
        const encore = suite.length >= PLAFOND_FACTURES && neuves.length > 0;
        setInvoices([...lues, ...neuves], encore);
        if (!toutes || !encore) return;
      }
    } catch {
      if (lecture === derniereLecture.current) {
        addNotification({ type: 'error', title: 'Suite illisible', message: 'Les pièces plus anciennes n’ont pas pu être lues. Réessaie.' });
      }
    } finally {
      setSuiteEnCours(false);
    }
  }
  useEffect(() => {
    if (chercher && listeTronquee && !isLoading && !suiteEnCours) void lireLaSuite(true);
    // La lecture part quand la recherche commence, ou quand la liste relue redevient partielle.
  }, [rechercheActive, listeTronquee, isLoading]);

  async function handleGeneratePDF(invoice: Invoice) {
    if (gesteBloqueEnDemo()) return;
    try {
      const result = await generateInvoicePDF(invoice.id);
      try {
        await ouvrirPdfFacture(invoice.id);
        addNotification({ type: 'success', title: 'PDF généré et ouvert', message: numeroAffiche(result.invoice_number) });
      } catch (openError) {
        // En prévisualisation web, le système ne peut pas ouvrir un chemin local.
        // Le PDF est tout de même généré et son emplacement reste accessible.
        console.info('PDF generated but local opening is unavailable:', openError);
        addNotification({
          type: 'info',
          title: 'PDF généré',
          message: `Fichier disponible : ${result.pdf_path}`,
          duration: 10000,
        });
      }
    } catch (error) {
      console.error('Failed to generate PDF:', error);
      // B-218 : le serveur dit POURQUOI (« profil émetteur incomplet :
      // renseigne SIRET, adresse dans Réglages > Profil ») et `invoices.ts`
      // porte cette phrase dans l'Error. La remplacer par un générique laissait
      // l'utilisatrice devant un refus sans issue. Le générique ne sert plus
      // que de repli quand l'échec n'a pas de message.
      const cause = error instanceof Error ? error.message.trim() : '';
      addNotification({
        type: 'error',
        title: 'Erreur',
        message: cause || 'Impossible de générer le PDF',
      });
    }
  }

  // Le devis affiché change aussi quand on émet, règle ou retire l’une des pièces liées.
  function modifieUnSolde(piece: Invoice) {
    return Boolean(piece.solde || piece.acompte_sur_id || piece.acomptes_deduits?.length
      || (piece.document_type === 'avoir' && piece.converted_from_id)
      || (piece.document_type === 'facture' && piece.lines.some(l => /acompte/i.test(l.description))));
  }

  function handleDeleteInvoice(invoice: Invoice) {
    if (gesteBloqueEnDemo()) return;
    if (!pieceEstEmise(invoice) && !invoice.anomalie) setDeletingInvoice(invoice);
  }

  async function confirmDeleteInvoice() {
    if (!deletingInvoice || gesteBloqueEnDemo()) return;

    const origine = deleteDialogRef.current;
    setIsDeleting(true);
    try {
      await deleteInvoice(deletingInvoice.id);
      // Une réponse tardive ne déplace pas le focus d'une autre vue/modale.
      retourSuppressionRef.current = origine?.isConnected && origine === deleteDialogRef.current
        && origine.contains(document.activeElement) ? origine : null;
      removeInvoice(deletingInvoice.id);
      if (modifieUnSolde(deletingInvoice)) void loadInvoices();
      setDeletingInvoice(null);
    } catch (error) {
      console.error('Failed to delete invoice:', error);
      // B-207 : second site du motif fermé en B-218 sur le PDF. Le serveur dit
      // POURQUOI il refuse - la frontière d'erreurs 0.48 lui impose une phrase
      // française - et `invoices.ts` porte cette phrase dans l'Error. La
      // remplacer par un générique laissait l'utilisatrice devant un refus sans
      // issue. Le générique ne sert plus que de repli quand l'échec est muet.
      const cause = error instanceof Error ? error.message.trim() : '';
      addNotification({
        type: 'error',
        title: 'Erreur',
        message: cause || `Impossible de supprimer ${libellesDeLaPiece(deletingInvoice.document_type).nomDefini}`,
      });
    } finally {
      setIsDeleting(false);
    }
  }

  function handleCreateNew(origine: Invoice | null = null) {
    if (gesteBloqueEnDemo()) return;
    setFactureACorriger(origine);
    setEditingInvoice(null);
    setShowForm(true);
  }

  function handleEdit(invoice: Invoice) {
    if (gesteBloqueEnDemo()) return;
    setEditingInvoice(invoice);
    setShowForm(true);
  }

  function handleCloseForm() {
    setShowForm(false);
    setFactureACorriger(null);
    setEditingInvoice(null);
  }

  // B-1866 : Fermer et le fond démontaient le panneau avant le formulaire,
  // donc la question d'abandon, qui vit dans le formulaire, ne partait pas.
  function demanderFermeturePanneau() {
    if (showForm && sortieRetenueParUneSaisie()) return;
    setIsInvoicePanelOpen(false);
  }

  function handleInvoiceCreatedOrUpdated(invoice: Invoice) {
    if (invoice.document_type !== 'devis' && invoice.status !== 'draft') void lireProfilFacturation();
    // B-1067 : « Convertir en facture » renvoie une NOUVELLE pièce, d'un autre
    // identifiant ; la mise à jour par identifiant ne l'ajoutait pas et le devis
    // gardait son ancien statut. Seule la pièce modifiée elle-même est
    // remplacée en place ; tout le reste recharge la liste.
    if (editingInvoice && invoice.id === editingInvoice.id) {
      updateInvoiceInStore(invoice);
      if (modifieUnSolde(editingInvoice) || modifieUnSolde(invoice)) void loadInvoices();
    } else {
      // B-569 : un document créé sous un filtre de statut qui l'exclut
      // disparaissait aussitôt de la liste. On lève le filtre pour le montrer.
      if (factureACorriger && filters.document_type === 'facture') {
        setFilters({ ...filters, document_type: 'avoir', status: 'all' });
      } else if (filters.status && filters.status !== 'all' && filters.status !== invoice.status) {
        setFilters({ ...filters, status: 'all' });
      }
      loadInvoices(); // Recharger pour avoir toutes les données
    }
    handleCloseForm();
    // B-1069 : la première pièce créée depuis l'état vide démonte le bouton qui
    // avait ouvert la modale ; le focus tombait sur la page. Il revient à
    // « Nouveau devis ou facture », sauf s'il est déjà ailleurs.
    requestAnimationFrame(() => {
      const actif = document.activeElement;
      if (!actif || actif === document.body || !actif.isConnected) creationRef.current?.focus();
    });
  }

  const filteredInvoices = getFilteredInvoices().filter((piece) => !chercher || replierPourRecherche(
    [piece.invoice_number, piece.contact_name, piece.contact_company, String(piece.total_ttc).replace('.', ','), ...piece.lines.map((ligne) => ligne.description)].filter(Boolean).join(' '),
  ).includes(chercher));
  // B-646 (Nadia, c4) : Statut = Toutes (la valeur par défaut) comptait comme
  // un filtre, et l'écran vide accusait « ce filtre » avec pour seule action
  // de le réinitialiser. Seul un filtre qui restreint compte.
  const filtreEffectif = Boolean(
    (filters.status && filters.status !== 'all') || filters.document_type || filters.contact_id,
  );
  const echues = filteredInvoices.filter((invoice) => !invoice.anomalie && (invoice.status === 'overdue' || invoice.en_retard)).length;
  const tableauActif = effectiveOpen && !isLoading && !loadError && filteredInvoices.length > 0;

  // P162 : le repère décrit le vrai cadre horizontal, pas la Carte qui
  // l'entoure. Aucun bouton ni gestionnaire clavier ne remplace le natif.
  useEffect(() => {
    const cadre = tableauRef.current;
    const tableau = contenuTableauRef.current;
    if (!tableauActif || !cadre || !tableau) {
      setColonnesHorsCadre((courant) => (
        courant.gauche || courant.droite ? { gauche: false, droite: false } : courant
      ));
      return;
    }
    const mesurer = () => {
      const limite = Math.max(0, cadre.scrollWidth - cadre.clientWidth);
      const position = Math.min(limite, Math.max(0, cadre.scrollLeft));
      const suivant = {
        gauche: cadre.clientWidth > 0 && position > 1,
        droite: cadre.clientWidth > 0 && limite - position > 1,
      };
      setColonnesHorsCadre((courant) => (
        courant.gauche === suivant.gauche && courant.droite === suivant.droite ? courant : suivant
      ));
    };
    mesurer();
    cadre.addEventListener('scroll', mesurer, { passive: true });
    window.addEventListener('resize', mesurer);
    const observateur = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(mesurer);
    observateur?.observe(cadre);
    // Un nom ou une valeur plus longue peut élargir le contenu sans changer
    // le cadre. Le remontage après chargement réarme aussi cette observation.
    observateur?.observe(tableau);
    return () => {
      cadre.removeEventListener('scroll', mesurer);
      window.removeEventListener('resize', mesurer);
      observateur?.disconnect();
    };
  }, [tableauActif, filteredInvoices.length]);

  const directionColonnes = colonnesHorsCadre.gauche && colonnesHorsCadre.droite
    ? 'à gauche et à droite'
    : colonnesHorsCadre.gauche ? 'à gauche' : 'à droite';
  const mentionColonnes = tableauActif && (colonnesHorsCadre.gauche || colonnesHorsCadre.droite)
    ? `Colonnes ${directionColonnes}. Fais défiler le tableau.`
    : null;

  if (!effectiveOpen) return null;

  const invoicesHeader = (
    <div className="flex flex-wrap items-end gap-3 px-4 py-4 border-b border-border">
      <div>
        {/* B-241 : la coque `PrototypeUnifiedViewCanvas` pose déjà le titre de
            la vue, et en fait le nom accessible de la région. Ce libellé reste
            visible mais n'est plus un titre : deux titres de même texte, c'est
            un plan de page qui ment. */}
        <p className="font-editorial text-lg font-semibold text-text">Devis et factures</p>
        <p data-testid="invoices-compteur" className="text-sm text-text-muted">
          {compteurPieces(filteredInvoices.length, listeTronquee, echues)}
        </p>
        {listeTronquee && (
          <p role="alert" className="text-sm text-warning">
            Liste incomplète : seules les {invoices.length} pièces les plus
            récentes de ce filtre sont affichées.
          </p>
        )}
      </div>

      <div className="ml-auto flex flex-wrap gap-2 max-[840px]:basis-full max-[840px]:ml-0">
        <BoutonNouveau ref={creationRef} onClick={() => handleCreateNew()}>
          {/* P-015 : la surface s'appelle « Devis et factures », ses actions nomment les deux objets. */}
          {/* Audit 0.74 : sous le filtre Avoirs, le formulaire s'ouvre sur une facture (un avoir en découle) : le bouton le dit. */}
          {filters.document_type === 'devis' ? 'Nouveau devis' : filters.document_type ? 'Nouvelle facture' : 'Nouveau devis ou facture'}
        </BoutonNouveau>

        {!standalone && (
          <Button
            variant="ghost"
            size="icon"
            type="button"
            aria-label="Fermer"
            onClick={demanderFermeturePanneau}
          >
            <X className="h-[18px] w-[18px]" />
          </Button>
        )}
      </div>
      <PremierNumero />
    </div>
  );

  const invoicesFilters = (
    <div className="px-4 py-3 border-b border-border space-y-2">
      <Input
        type="search"
        icon={<Search size={18} />}
        aria-label="Chercher un devis ou une facture"
        placeholder="Chercher un client, un numéro, un montant, un chantier"
        value={recherche}
        onChange={(e) => setRecherche(e.target.value)}
      />
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-text-muted">Type</span>
        <Segments
          label="Type"
          className="flex-wrap"
          valeur={filters.document_type ?? 'all'}
          options={[...OPTIONS_TYPE]}
          onChange={(id) =>
            setFilters(
              filtresAvecType(
                filters,
                id === 'all' ? undefined : (id as 'devis' | 'facture' | 'avoir'),
              ),
            )
          }
        />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-text-muted">Statut</span>
        <Segments
          label="Statut"
          className="flex-wrap"
          valeur={filters.status ?? 'all'}
          options={statutsProposesPour(filters.document_type).map((status) => ({
            id: status,
            label: status === 'all' ? 'Toutes' : libelleStatutPiece(status, filters.document_type ?? 'facture'),
          }))}
          onChange={(id) => setFilters({ ...filters, status: id as typeof filters.status })}
        />
      </div>
    </div>
  );

  const corpsListe = (() => {
    if (isLoading) {
      return (
        <>
          {[0, 1, 2].map((rang) => (
            <div
              key={rang}
              aria-hidden
              className="grid grid-cols-6 gap-3 px-4 py-3 border-t border-border"
            >
              {SQUELETTES.map((largeur, piste) => (
                <Squelette key={piste} largeur={largeur} />
              ))}
            </div>
          ))}
          <p role="status" className="px-4 py-3 text-sm text-text-muted">
            Chargement...
          </p>
        </>
      );
    }

    if (loadError) {
      return (
        <Alerte
          data-testid="invoices-load-error"
          icone={<AlertCircle className="h-[18px] w-[18px]" />}
          titre="Chargement impossible"
          action={
            <Button variant="secondary" size="md" type="button" onClick={() => { void loadInvoices(); }}>
              Réessayer
            </Button>
          }
        >
          {loadError}
        </Alerte>
      );
    }

    if (filteredInvoices.length === 0 && chercher) {
      return suiteEnCours ? (
        <p role="status" className="px-4 py-3 text-sm text-text-muted">Recherche dans les pièces plus anciennes…</p>
      ) : (
        <EtatVide
          titre={`Aucune pièce ne correspond à « ${recherche.trim()} »${filtreEffectif ? ' avec ces filtres' : ''}.`}
          action={
            <Button variant="secondary" size="md" type="button" onClick={() => setRecherche('')}>
              Effacer la recherche
            </Button>
          }
        />
      );
    }

    if (filteredInvoices.length === 0 && filtreEffectif && filters.status === 'overdue') {
      return (
        <EtatVide
          data-testid="invoices-empty-overdue"
          titre="Aucune pièce en retard"
          action={
            <Button variant="secondary" size="md" type="button" onClick={() => setFilters({})}>
              Réinitialiser les filtres
            </Button>
          }
        >
          Les factures échues et impayées apparaîtront ici.
        </EtatVide>
      );
    }

    if (filteredInvoices.length === 0 && filtreEffectif) {
      return (
        <EtatVide
          data-testid="invoices-empty-filtre"
          titre="Aucun document ne correspond à ce filtre."
          action={
            <Button variant="secondary" size="md" type="button" onClick={() => setFilters({})}>
              Réinitialiser les filtres
            </Button>
          }
        />
      );
    }

    if (filteredInvoices.length === 0) {
      return (
        <EtatVide
          data-testid="invoices-empty"
          titre="Aucun devis ni facture"
          action={
            <Button variant="primary" size="md" type="button" onClick={() => handleCreateNew()}>
              Créer un devis ou une facture
            </Button>
          }
        />
      );
    }

    return (
      <table ref={contenuTableauRef} className="w-full border-collapse">
        <thead>
          <tr>
            <th className="text-left text-xs font-semibold text-text-muted px-4 py-2 border-b border-border tracking-wide">
              Pièce
            </th>
            <th className="text-left text-xs font-semibold text-text-muted px-4 py-2 border-b border-border tracking-wide">
              Client
            </th>
            <th className="text-left text-xs font-semibold text-text-muted px-4 py-2 border-b border-border tracking-wide">
              Envoi
            </th>
            <th className="text-left text-xs font-semibold text-text-muted px-4 py-2 border-b border-border tracking-wide">
              Paiement
            </th>
            <th className="text-left text-xs font-semibold text-text-muted px-4 py-2 border-b border-border tracking-wide">
              Échéance
            </th>
            {/* B-1387 : montant et actions, collés à droite du cadre. */}
            <th className={cn(COLONNE_COLLEE, 'text-right text-xs font-semibold text-text-muted px-4 py-2 border-b border-border tracking-wide')}>
              Montant TTC
            </th>
          </tr>
        </thead>
        <tbody>
          {filteredInvoices.map((piece) => {
            // Une pièce garde le nom à l'émission, même après modification de la fiche.
            const client = demonstration ? maskContact({
              id: piece.id, first_name: piece.contact_name, last_name: '', company: piece.contact_company,
            }) : null;
            const invoice = client ? {
              ...piece,
              contact_name: [client.first_name, client.last_name].filter(Boolean).join(' '),
              contact_company: client.company,
            } : piece;
            const { envoi, paiement, echeance } = cellulesStatut(invoice);
            const prerequisPdf = invoice.status === 'draft' ? [
              profilPdfManquant.length > 0
                ? `Dans Paramètres > Profil, renseigne les mentions de l’émetteur (${profilPdfManquant.join(', ')}).`
                : '',
              invoice.client_address?.trim() ? '' : 'Renseigne l’adresse du destinataire dans le brouillon.',
            ].filter(Boolean).join(' ') : '';
            const emise = pieceEstEmise(invoice);
            const conservationId = `${indicePdfId}-conservation-${invoice.id}`;
            const rectifiable = invoice.document_type === 'facture' && !invoice.anomalie
              && !invoice.invoice_number.startsWith('PROV-');
            const descriptionPdfId = `${indicePdfId}-${invoice.id}`;
            return (
              <tr
                key={invoice.id}
                data-testid="invoice-item"
                className="cursor-pointer hover:[&>td]:bg-surface-2"
                onClick={() => handleEdit(piece)}
              >
                <td className="px-4 py-2.5 border-b border-border align-middle">
                  <span className="font-mono text-sm whitespace-nowrap">{numeroAffiche(invoice.invoice_number)}</span>
                  <p className="text-xs font-medium text-text-muted">{sousLignePiece(invoice)}</p>
                </td>
                <td className="px-4 py-2.5 border-b border-border align-middle">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      handleEdit(piece);
                    }}
                    className="inline-flex min-h-9 items-center font-semibold text-sm text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-bg"
                    aria-label={libelleAccessiblePiece(invoice)}
                  >
                    {invoice.contact_name || (
                      <span className="text-text-muted">{numeroAffiche(invoice.invoice_number)}</span>
                    )}
                  </button>
                  {invoice.anomalie && (
                    <p className="mt-1 max-w-64 whitespace-normal text-xs text-warning">{invoice.anomalie}</p>
                  )}
                  {invoice.contact_company ? <p className="text-xs text-text-muted">{invoice.contact_company}</p> : null}
                </td>
                <td className="px-4 py-2.5 border-b border-border align-middle">
                  <Etiquette ton={envoi.ton}>
                    {envoi.icone ? <FileText className="h-[18px] w-[18px]" /> : null}
                    {envoi.texte}
                  </Etiquette>
                  {envoi.sous ? <p className="text-xs text-text-muted">{envoi.sous}</p> : null}
                </td>
                <td className="px-4 py-2.5 border-b border-border align-middle">
                  {'ton' in paiement ? (
                    <Etiquette ton={paiement.ton}>{paiement.texte}</Etiquette>
                  ) : (
                    <span className="text-sm text-text-muted">{paiement.texte}</span>
                  )}
                </td>
                <td
                  className={cn(
                    'px-4 py-2.5 border-b border-border align-middle tabular-nums',
                    echeance.echue && 'font-semibold text-error',
                    echeance.muted && !echeance.echue && 'text-text-muted',
                  )}
                >
                  {/* B-1387 : seule la date est insécable, la sous-ligne passe à la ligne. */}
                  <span className="whitespace-nowrap">{echeance.texte}</span>
                  {echeance.sous ? (
                    <p className="text-xs text-text-muted font-normal">{echeance.sous}</p>
                  ) : null}
                </td>
                <td className={cn(COLONNE_COLLEE, 'px-4 py-2.5 border-b border-border align-middle')}>
                  <div className="flex items-center justify-end gap-2">
                    <div className="text-right whitespace-nowrap text-text">
                      <span className="font-semibold tabular-nums">{montantAvecDevise(invoice.total_ttc, invoice.currency)}</span>
                      {resteAMontrer(invoice) && invoice.reste_du != null && (
                        <p className="text-xs tabular-nums">Reste dû {montantAvecDevise(invoice.reste_du, invoice.currency)}</p>
                      )}
                    </div>
                    <Button
                      variant="ghost"
                      size="md"
                      type="button"
                      disabled={Boolean(invoice.anomalie)}
                      title={invoice.anomalie || "Générer et ouvrir le PDF"}
                      aria-label={`Générer et ouvrir le PDF : ${libelleAccessiblePiece(invoice)}`}
                      aria-describedby={prerequisPdf ? descriptionPdfId : undefined}
                      onClick={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        void handleGeneratePDF(piece);
                      }}
                    >
                      PDF
                    </Button>
                    {emise ? rectifiable && (
                      <Button
                        variant="ghost"
                        size="md"
                        type="button"
                        aria-label={`Préparer un avoir pour ${libelleAccessiblePiece(invoice)}`}
                        aria-describedby={conservationId}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleCreateNew(piece);
                        }}
                      >
                        Préparer un avoir
                      </Button>
                    ) : (
                      <Button
                        variant="ghost"
                        size="md"
                        type="button"
                        className="text-error"
                        disabled={Boolean(invoice.anomalie)}
                        title={invoice.anomalie || "Supprimer"}
                        aria-label={`Supprimer : ${libelleAccessiblePiece(invoice)}`}
                        onClick={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          handleDeleteInvoice(piece);
                        }}
                      >
                        Supprimer
                      </Button>
                    )}
                  </div>
                  {emise && (
                    <p id={conservationId} className="ml-auto max-w-64 whitespace-normal text-right text-xs text-text-muted">
                      Une pièce émise ne se supprime pas. Son numéro doit être conservé.
                    </p>
                  )}
                  {prerequisPdf && <p id={descriptionPdfId} className="ml-auto mt-1 max-w-64 text-right text-xs text-text-muted">
                    {prerequisPdf}
                  </p>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    );
  })();

  const invoicesList = (
    <div className={cn('flex-1 min-h-0 overflow-y-auto p-6', standalone && '[@media(max-height:700px)]:flex-none [@media(max-height:700px)]:overflow-visible [@media(max-height:700px)]:p-4')}>
      {mentionColonnes && (
        <p id={indiceColonnesId} aria-live="polite" className="mb-2 text-sm text-text-muted">
          {mentionColonnes}
        </p>
      )}
      <Carte as="section" className="overflow-hidden">
        <div
          ref={tableauRef}
          role="region"
          aria-label="Tableau des devis et factures"
          aria-describedby={mentionColonnes ? indiceColonnesId : undefined}
          tabIndex={tableauActif ? 0 : -1}
          className="tableau-factures overflow-x-auto rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset"
        >
          {corpsListe}
        </div>
      </Carte>
      {listeTronquee && !isLoading && !loadError && (
        <div className="mt-4 flex justify-center">
          <Button variant="secondary" size="md" type="button" disabled={suiteEnCours} onClick={() => void lireLaSuite(false)}>
            {suiteEnCours ? 'Lecture…' : 'Afficher les pièces plus anciennes'}
          </Button>
        </div>
      )}
    </div>
  );

  const deleteConfirmModal = deletingInvoice ? (
    <div
      className={`fixed inset-0 ${Z_LAYER.MODAL_NESTED} flex items-center justify-center`}
      onClick={() => !isDeleting && setDeletingInvoice(null)}
    >
      <div className="absolute inset-0 bg-black/60" />
      <div
        ref={deleteDialogRef}
        role="dialog"
        aria-modal="true"
        aria-label="Confirmer la suppression"
        aria-busy={isDeleting}
        tabIndex={-1}
        className="relative w-full max-w-md mx-4 p-6 bg-surface border border-border rounded-md shadow-sm space-y-4"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (isDeleting && e.key === 'Tab') e.preventDefault();
        }}
      >
        {/* B-1038 : un devis ou un avoir ne s'appelle pas « facture ». */}
        <h3 className="text-lg font-semibold text-text">Supprimer {libellesDeLaPiece(deletingInvoice.document_type).nomDefini} ?</h3>
        <p className="text-sm text-text-muted">
          {deletingInvoice.document_type === 'devis'
            ? <>Le devis <strong>{numeroAffiche(deletingInvoice.invoice_number)}</strong> sera définitivement supprimé.</>
            : deletingInvoice.document_type === 'avoir'
              ? <>L’avoir <strong>{numeroAffiche(deletingInvoice.invoice_number)}</strong> sera définitivement supprimé.</>
              : <>La facture <strong>{numeroAffiche(deletingInvoice.invoice_number)}</strong> sera définitivement supprimée.</>}{' '}
          Cette action est irréversible.
        </p>
        <div className="flex items-center justify-end gap-3">
          <Button
            variant="secondary"
            size="md"
            type="button"
            onClick={(e) => {
              e.preventDefault();
              setDeletingInvoice(null);
            }}
            disabled={isDeleting}
          >
            Annuler
          </Button>
          <Button
            variant="danger"
            size="md"
            type="button"
            onClick={(e) => {
              e.preventDefault();
              void confirmDeleteInvoice();
            }}
            disabled={isDeleting}
          >
            {isDeleting ? 'Suppression...' : 'Supprimer'}
          </Button>
        </div>
      </div>
    </div>
  ) : null;

  const formModal = showForm ? (
    <InvoiceForm
      invoice={editingInvoice}
      factureACorriger={factureACorriger}
      defaultDocumentType={filters.document_type === 'devis' ? 'devis' : 'facture'}
      onClose={handleCloseForm}
      onSave={handleInvoiceCreatedOrUpdated}
    />
  ) : null;

  // Mode standalone : pleine page
  if (standalone) {
    // flex-1 min-h-0, pas h-full : la back-bar « Chat » du conteneur de vue
    // ferait déborder le panneau de sa hauteur (cf. bug EmailPanel 11/06).
    return (
      <div className="flex-1 min-h-0 flex flex-col bg-bg [@media(max-height:700px)]:overflow-y-auto" data-testid="invoices-panel">
        {invoicesHeader}
        {invoicesFilters}
        {invoicesList}
        {formModal}
        {deleteConfirmModal}
      </div>
    );
  }

  // Mode modal
  return (
    <AnimatePresence>
      <div
        className={`fixed inset-0 ${Z_LAYER.MODAL} flex items-center justify-center`}
        onClick={demanderFermeturePanneau}
      >
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="absolute inset-0 bg-black/60"
        />

        <motion.div
          role="dialog"
          aria-modal="true"
          aria-label="Devis et factures"
          data-testid="invoices-panel"
          initial={{ opacity: 0, scale: 0.95, y: 20 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.95, y: 20 }}
          transition={{ duration: 0.2 }}
          className={cn(
            'relative w-full max-w-6xl h-[85vh] mx-4',
            'bg-surface border border-border rounded-md',
            'shadow-sm overflow-hidden flex flex-col',
          )}
          onClick={(e) => e.stopPropagation()}
        >
          {invoicesHeader}
          {invoicesFilters}
          {invoicesList}
        </motion.div>
      </div>

      {formModal}
      {deleteConfirmModal}
    </AnimatePresence>
  );
}
