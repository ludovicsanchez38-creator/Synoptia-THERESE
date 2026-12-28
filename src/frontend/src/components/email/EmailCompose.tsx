/**
 * THÉRÈSE v2 - Email Compose
 *
 * Compose new email or draft.
 * Phase 1 Frontend - Email
 */

import { useState, useEffect, useRef, useContext, useId } from 'react';
import { createPortal } from 'react-dom';
import { Send, X, ChevronDown, ChevronUp, Paperclip, Sparkles } from '../../lib/icones';
import { ResponseGeneratorModal } from './ResponseGeneratorModal';
import { useEmailStore } from '../../stores/emailStore';
import { PREFIXE_BROUILLON_RELANCE } from '../../services/api/courrierEnAttente';
import { verifierEnvoi } from '../../services/api/suiviReponses';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { texteDuCorps } from '../../lib/texteDuCorpsEmail';
import { Textarea } from '../ui/Textarea';
import { FormField } from '../ui/FormField';
import { DialogShell } from '../ui/DialogShell';
import { Alerte } from '../ui/Alerte';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';
import { ExternalActionConfirmationContext, useExternalActionConfirmation } from '../app/useExternalActionConfirmation';
import * as api from '../../services/api';
import { ApiError } from '../../services/api/core';
import { Spinner } from '../ui/Spinner';
import { garderLesPieces, inscrireLaQuestionDAbandon, reprendreLesPieces } from '../../lib/redactionDuMail';
import { LIMITE_PIECES_JOINTES, lirePiecesJointes, poidsLisible } from './piecesJointes';

import { contientVariablesContact, resoudreVariablesContact } from './variablesContact';

const TAILLE_PAGE_CONTACTS = 50;
const TITRE_ABANDON = 'Abandonner ce brouillon ?';
const MODELES_DE_REPONSE = [
  {
    value: 'devis', label: 'Demande de devis',
    texte: 'Bonjour,\n\nPour préparer votre devis, pouvez-vous me préciser le besoin, les quantités et le délai souhaité ?\n\nCordialement,',
  },
  {
    value: 'informations', label: 'Demande d’informations',
    texte: 'Bonjour,\n\nMerci pour votre demande. Pouvez-vous me préciser les informations dont vous avez besoin ?\n\nCordialement,',
  },
  {
    value: 'suivi', label: 'Suivi de dossier',
    texte: 'Bonjour,\n\nPour retrouver votre dossier, pouvez-vous me communiquer sa référence ?\n\nCordialement,',
  },
];

interface EmailComposeProps {
  draftId?: string;
  sourceMessageId?: string;
  piecesInitiales?: File[];
  /**
   * Q1 de la carte des personas (Ludo, 05/12 à 19h10) : le formulaire vit
   * dans l'onglet Rédaction du volet Mail. Il s'y déclare (une nouvelle
   * demande ne l'écrase pas) ; fermer la Rédaction avec un brouillon pose
   * « Abandonner ce brouillon ? » (`lib/redactionDuMail.ts`).
   */
  dansLaRedaction?: boolean;
}

export function EmailCompose(props: EmailComposeProps = {}) {
  const compositionLiee = useEmailStore((etat) => etat.draftReply !== null || etat.editingDraftId !== null);
  const confirmation = useContext(ExternalActionConfirmationContext);
  const composeur = <ComposeurEmail {...props} />;
  return (compositionLiee || props.draftId || props.sourceMessageId) && !confirmation
    ? <PrototypeExternalActionConfirmationProvider>{composeur}</PrototypeExternalActionConfirmationProvider>
    : composeur;
}

function ComposeurEmail({ draftId, sourceMessageId, piecesInitiales, dansLaRedaction = false }: EmailComposeProps) {
  const requestExternalAction = useExternalActionConfirmation();
  const {
    accounts,
    currentAccountId,
    draftReply,
    draftRecipients,
    draftReplyTo,
    draftCc,
    draftBcc,
    draftSubject,
    draftBody,
    draftGenerationId,
    draftIsHtml,
    editingDraftId,
    envoiBrouillon,
    setDraftSubject,
    setDraftBody,
    setCompteEnvoiReponse,
    clearDraft,
    setIsComposing,
  } = useEmailStore();
  const compteEnvoiId = draftReply?.compteEnvoiId ?? currentAccountId;
  const compteEnvoi = accounts.find((compte) => compte.id === compteEnvoiId);
  const brouillonSauvegarde = Boolean(draftId || sourceMessageId || editingDraftId);
  const provenance = draftGenerationId ? {
    ai_generation_id: draftGenerationId,
    ...(draftReply && draftReply.compteReceptionId !== compteEnvoiId
      ? { ai_generation_source_account_id: draftReply.compteReceptionId } : {}),
  } : {};
  const [modeleId, setModeleId] = useState('');
  // 0.91, point 17 septies : rédaction d'un nouveau mail avec Thérèse.
  const [redactionOuverte, setRedactionOuverte] = useState(false);
  const modele = MODELES_DE_REPONSE.find((choix) => choix.value === modeleId);

  const [toInput, setToInput] = useState(draftRecipients.join(', '));
  const [ccInput, setCcInput] = useState(draftCc.join(', '));
  const [bccInput, setBccInput] = useState(draftBcc.join(', '));
  const [showCcBcc, setShowCcBcc] = useState(draftCc.length > 0 || draftBcc.length > 0);
  const [sauvegardeEnCours, setSauvegardeEnCours] = useState(false);
  const sending = sauvegardeEnCours || envoiBrouillon?.etat === 'en cours';
  const envoiIncertain = envoiBrouillon?.etat === 'incertain';
  const [error, setError] = useState<string | null>(null);
  const idErreur = useId();
  const tentativeRef = useRef<{ accountId: string; destinataires: string[]; objet: string; depuis: string } | null>(null);
  const [verificationEnCours, setVerificationEnCours] = useState(false);
  const [constat, setConstat] = useState('');
  const [showCancelConfirm, setShowCancelConfirm] = useState(false);
  const [fichiers, setFichiers] = useState<File[]>(() => piecesInitiales ?? (dansLaRedaction ? reprendreLesPieces() ?? [] : []));
  const [panneauVariables, setPanneauVariables] = useState<'inactif' | 'ouvert' | 'replié'>('inactif');
  const [contacts, setContacts] = useState<api.Contact[]>([]);
  const [idContact, setIdContact] = useState('');
  const [contactsEnCours, setContactsEnCours] = useState(false);
  const [erreurContacts, setErreurContacts] = useState(false);
  const [pageContacts, setPageContacts] = useState(0);
  const [plusDeContacts, setPlusDeContacts] = useState(false);
  const variablesOuvertes = panneauVariables === 'ouvert';
  const champs = { destinataires: toInput, sujet: draftSubject, corps: draftBody };
  const utiliseVariables = panneauVariables !== 'inactif' && contientVariablesContact(champs);
  const message = utiliseVariables
    ? resoudreVariablesContact(champs, contacts.find(fiche => fiche.id === idContact), draftIsHtml)
    : champs;
  const corpsMessage = useRef<HTMLTextAreaElement>(null);
  const selectionFichiers = useRef<HTMLInputElement>(null);
  const poidsTotal = fichiers.reduce((total, fichier) => total + fichier.size, 0);
  const limiteDepassee = poidsTotal > LIMITE_PIECES_JOINTES;

  // Synchroniser toInput avec draftRecipients (au cas où le store change après le mount)
  useEffect(() => {
    if (draftRecipients.length > 0) {
      setToInput(draftRecipients.join(', '));
    }
  }, [draftRecipients]);

  function parseRecipients(input: string): string[] {
    return input.split(',').map((r) => r.trim()).filter((r) => r);
  }

  async function chargerContacts() {
    setContactsEnCours(true);
    setErreurContacts(false);
    try {
      const page = await api.listContacts(pageContacts * TAILLE_PAGE_CONTACTS, TAILLE_PAGE_CONTACTS);
      setContacts(liste => [...liste, ...page.filter(fiche => !liste.some(contact => contact.id === fiche.id))]);
      setPageContacts(pageContacts + 1);
      setPlusDeContacts(page.length === TAILLE_PAGE_CONTACTS);
    } catch {
      setErreurContacts(true);
    } finally {
      setContactsEnCours(false);
    }
  }

  function contenuDuMessage() {
    if ('erreur' in message) {
      setError(message.erreur);
      return null;
    }
    return message;
  }

  function compteEnvoiDisponible() {
    if (!draftReply && !brouillonSauvegarde) return true;
    if (compteEnvoi?.email && useEmailStore.getState().accounts.some((compte) => compte.id === compteEnvoiId
      && compte.email === compteEnvoi.email)) return true;
    setError(draftReply
      ? 'Le compte d’envoi n’est plus connecté. Choisis un autre compte.'
      : 'Le compte de ce brouillon n’est plus connecté. Reconnecte-le avant de l’envoyer.');
    return false;
  }

  function handleSend() {
    if (sending || limiteDepassee || envoiBrouillon) return;
    if (!compteEnvoiDisponible()) return;
    if (!compteEnvoiId) {
      setError('Aucun compte email configuré. Ajoute un compte dans les paramètres.');
      return;
    }

    const contenu = contenuDuMessage();
    if (!contenu) return;
    const recipients = parseRecipients(contenu.destinataires);
    const ccList = parseRecipients(ccInput);
    const bccList = parseRecipients(bccInput);

    if (recipients.length === 0) {
      setError('Ajoute au moins un destinataire');
      return;
    }

    // BUG-085 : validation email basique côté frontend (feedback immédiat)
    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    const invalidRecipients = recipients.filter(r => !emailRegex.test(r));
    if (invalidRecipients.length > 0) {
      setError(`Adresse(s) invalide(s) : ${invalidRecipients.join(', ')}`);
      return;
    }

    if (!contenu.sujet.trim()) {
      setError('Ajoute un objet');
      return;
    }

    const reference = sourceMessageId || editingDraftId;
    const email = {
      to: recipients,
      cc: ccList.length > 0 ? ccList : undefined,
      bcc: bccList.length > 0 ? bccList : undefined,
      subject: contenu.sujet,
      body: contenu.corps,
      ...provenance,
      ...(reference?.startsWith(PREFIXE_BROUILLON_RELANCE) ? { brouillon_relance_id: reference } : {}),
      ...(draftReply?.messageId && draftReply.compteReceptionId === compteEnvoiId ? { en_reponse_a: draftReply.messageId } : {}),
      html: draftIsHtml,
    };

    setError(null);
    requestExternalAction({
      title: 'Confirmer l’envoi de l’email',
      description: 'Vérifie le compte d’envoi, les destinataires et le contenu avant de confirmer.',
      confirmLabel: 'Confirmer et envoyer',
      details: [
        { label: 'Compte d’envoi', value: compteEnvoi?.email || compteEnvoiId },
        { label: 'À', value: recipients.join(', ') },
        { label: 'Adresse de réponse du message reçu (Reply-To)', value: draftReplyTo?.join(', ') || '' },
        { label: 'Cc', value: ccList.join(', ') },
        { label: 'Cci', value: bccList.join(', ') },
        { label: 'Objet', value: email.subject },
        { label: 'Message', value: utiliseVariables && draftIsHtml
          ? texteDuCorps({ body_plain: null, body_html: email.body }) : email.body },
        ...(fichiers.length ? [
          { label: 'Pièces jointes', value: fichiers.map(fichier => fichier.name).join(', ') },
          { label: 'Poids total des pièces jointes', value: poidsLisible(poidsTotal) },
        ] : []),
      ],
    }, async () => {
      const brouillon = useEmailStore.getState();
      if (!brouillon.isComposing || brouillon.draftReply !== draftReply
        || brouillon.editingDraftId !== editingDraftId || brouillon.envoiBrouillon
        || !compteEnvoiDisponible() || brouillon.currentAccountId !== currentAccountId) return;

      const tentative = { etat: 'en cours' } as const;
      const estLaTentativeCourante = () => useEmailStore.getState().envoiBrouillon === tentative;
      useEmailStore.setState({ envoiBrouillon: tentative });
      setError(null);

      const abandon = new AbortController();
      let delai: ReturnType<typeof setTimeout> | undefined;
      let demandePartie = false;
      let messageId: string | undefined;
      let refusees: string[] = [];
      const depuis = new Date().toISOString();
      tentativeRef.current = { accountId: compteEnvoiId, destinataires: recipients, objet: email.subject, depuis };
      try {
        const charge = fichiers.length ? { ...email, attachments: await lirePiecesJointes(fichiers) } : email;
        if (!estLaTentativeCourante() || !compteEnvoiDisponible()) return;
        demandePartie = true;
        // Le délai borne l’attente du navigateur. Le serveur peut finir la
        // remise SMTP après cette coupure (n-B-072).
        await new Promise<void>((resolve, reject) => {
          delai = setTimeout(() => {
            const erreur = new DOMException('Délai de confirmation dépassé', 'TimeoutError');
            abandon.abort(erreur);
            reject(erreur);
          }, 35_000);
          void api.sendEmail(compteEnvoiId, charge, abandon.signal).then(
            (resultat: { id?: unknown; refusees?: unknown } | undefined) => {
              if (delai !== undefined) clearTimeout(delai);
              if (typeof resultat?.id === 'string') messageId = resultat.id;
              if (Array.isArray(resultat?.refusees)) refusees = resultat.refusees.filter((a): a is string => typeof a === 'string');
              resolve();
            },
            (erreur: unknown) => {
              if (delai !== undefined) clearTimeout(delai);
              reject(erreur);
            },
          );
        });

        if (estLaTentativeCourante()) {
          fermerBrouillon();
          useEmailStore.setState({ dernierEnvoi: {
            cle: `${depuis}:${messageId ?? ''}`, accountId: compteEnvoiId, destinataires: recipients,
            objet: email.subject, depuis, ...(messageId ? { messageId } : {}), ...(refusees.length ? { refusees } : {}),
          } });
        }
      } catch (err) {
        if (!estLaTentativeCourante()) return;
        console.error('Failed to send email:', err);
        const nomErreur = (err as { name?: string } | null)?.name;
        const confirmationManquante = err instanceof TypeError || err instanceof SyntaxError
          || (err instanceof ApiError && (err.status === 409 || err.status >= 500))
          || nomErreur === 'AbortError' || nomErreur === 'TimeoutError';
        if (demandePartie && confirmationManquante) {
          useEmailStore.setState({ envoiBrouillon: { etat: 'incertain' } });
        } else {
          setError(err instanceof Error ? err.message : "Échec de l'envoi");
        }
      } finally {
        if (delai !== undefined) clearTimeout(delai);
        if (estLaTentativeCourante()) useEmailStore.setState({ envoiBrouillon: null });
      }
    });
  }

  /**
   * 0.93 : l'accusé du serveur s'est perdu. THÉRÈSE cherche elle-même le mail
   * dans les messages envoyés, au lieu de renvoyer la personne vers le dossier.
   */
  async function verifierLEnvoiIncertain() {
    const tentative = tentativeRef.current;
    if (!tentative || verificationEnCours) return;
    setVerificationEnCours(true);
    setConstat('');
    try {
      const verification = await verifierEnvoi({
        account_id: tentative.accountId, to: tentative.destinataires, subject: tentative.objet, depuis: tentative.depuis,
      });
      if (verification.etat === 'retrouve') {
        fermerBrouillon();
        useEmailStore.setState({ dernierEnvoi: { cle: tentative.depuis, ...tentative, verification } });
      } else if (verification.etat === 'absent' && compteEnvoi?.provider !== 'imap') {
        setConstat('Ce message n’est pas dans tes messages envoyés : il n’est pas parti. Tu peux l’envoyer de nouveau.');
        useEmailStore.setState({ envoiBrouillon: null });
      } else if (verification.etat === 'absent') {
        setConstat('Je ne trouve pas ce message dans tes messages envoyés. Il a pu partir sans laisser de copie : vérifie avec ton destinataire avant de le renvoyer.');
      } else {
        setConstat('Je n’ai pas pu lire tes messages envoyés. Réessaie dans un instant.');
      }
    } catch {
      setConstat('Je n’ai pas pu lire tes messages envoyés. Réessaie dans un instant.');
    } finally {
      setVerificationEnCours(false);
    }
  }

  async function handleSaveDraft() {
    if (sending || limiteDepassee) return;
    if (!compteEnvoiDisponible()) return;
    if (!compteEnvoiId) {
      setError('Aucun compte email configuré. Ajoute un compte dans les paramètres.');
      return;
    }

    const contenu = contenuDuMessage();
    if (!contenu) return;
    const recipients = parseRecipients(contenu.destinataires);
    const ccList = parseRecipients(ccInput);
    const bccList = parseRecipients(bccInput);

    if (recipients.length === 0 || !contenu.sujet.trim()) {
      setError('Remplis au moins le destinataire et l\'objet');
      return;
    }

    setSauvegardeEnCours(true);
    setError(null);

    try {
      const demande = {
        to: recipients,
        cc: ccList.length > 0 ? ccList : undefined,
        bcc: bccList.length > 0 ? bccList : undefined,
        subject: contenu.sujet,
        body: contenu.corps,
        ...provenance,
        ...(fichiers.length ? { attachments: await lirePiecesJointes(fichiers) } : {}),
        html: draftIsHtml,
      };
      const memeBrouillon = () => {
        const courant = useEmailStore.getState();
        return courant.currentAccountId === currentAccountId && courant.draftReply === draftReply
          && courant.editingDraftId === editingDraftId;
      };
      if (!memeBrouillon() || !compteEnvoiDisponible()) return;
      const source = sourceMessageId || editingDraftId;
      if (source) await api.createDraft(compteEnvoiId, demande, undefined, source);
      else if (draftId) await api.createDraft(compteEnvoiId, demande, draftId);
      else await api.createDraft(compteEnvoiId, demande);

      if (memeBrouillon()) fermerBrouillon();
    } catch (err) {
      console.error('Failed to save draft:', err);
      setError(err instanceof Error ? err.message : 'Échec de la sauvegarde');
    } finally {
      setSauvegardeEnCours(false);
    }
  }

  const brouillonVide = !draftBody.trim() && !draftSubject.trim() && !toInput.trim() && fichiers.length === 0;
  const brouillonVideRef = useRef(brouillonVide);
  brouillonVideRef.current = brouillonVide;
  const saisieRef = useRef({ toInput, ccInput, bccInput, fichiers });
  saisieRef.current = { toInput, ccInput, bccInput, fichiers };
  useEffect(() => {
    if (!dansLaRedaction) return;
    useEmailStore.setState({ compositionDansLaRedaction: true });
    const desinscrire = inscrireLaQuestionDAbandon(() => {
      if (brouillonVideRef.current) return false;
      setShowCancelConfirm(true);
      return true;
    });
    return () => {
      desinscrire();
      // Démontée sans être fermée (un autre parcours) : la composition reste
      // au store, destinataires compris, et les pièces attendent son retour.
      if (useEmailStore.getState().isComposing) {
        const saisie = saisieRef.current;
        useEmailStore.setState({
          draftRecipients: parseRecipients(saisie.toInput),
          draftCc: parseRecipients(saisie.ccInput),
          draftBcc: parseRecipients(saisie.bccInput),
        });
        garderLesPieces(saisie.fichiers);
      } else {
        garderLesPieces(null);
      }
    };
    // parseRecipients est pure ; la saisie se lit par la ref.
  }, [dansLaRedaction]);

  function handleCancel() {
    // Si le brouillon est vide, fermer directement sans confirmation
    if (brouillonVide) {
      fermerBrouillon();
      return;
    }
    setShowCancelConfirm(true);
  }

  function confirmCancel() {
    setShowCancelConfirm(false);
    fermerBrouillon();
  }

  function fermerBrouillon() {
    setFichiers([]);
    clearDraft();
    setIsComposing(false);
  }

  return (
    <div className="flex-1 flex flex-col">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-6 py-4">
        <h3 className="text-lg font-semibold text-text">{draftReply ? 'Répondre au message' : 'Nouveau message'}</h3>
        <Button
          variant="ghost"
          size="icon"
          onClick={handleCancel}
          disabled={sending}
          aria-label="Fermer la composition"
        >
          <X className="w-5 h-5 text-text-muted" />
        </Button>
      </div>

      {/* Form */}
      <div className="flex-1 flex min-h-0 flex-col overflow-auto">
        {draftReply && (
          <div className="flex flex-wrap items-end gap-3 border-b border-border px-6 py-3">
            <FormField label="Compte d’envoi" htmlFor="emailcompose-compte-envoi" className="min-w-0 flex-1 basis-52">
              <Select id="emailcompose-compte-envoi" value={compteEnvoi ? compteEnvoi.id : ''}
                placeholder="Choisis un compte connecté" disabled={sending || envoiIncertain}
                options={accounts.map((compte) => ({ value: compte.id, label: compte.email }))}
                onChange={(event) => {
                  setCompteEnvoiReponse(event.target.value);
                  setError(null);
                }} />
            </FormField>
            <FormField label="Modèle de réponse" htmlFor="emailcompose-modele-reponse" className="min-w-0 flex-1 basis-44">
              <Select id="emailcompose-modele-reponse" value={modeleId} disabled={sending}
                options={[{ value: '', label: 'Choisis un type de demande' }, ...MODELES_DE_REPONSE]}
                onChange={(event) => setModeleId(event.target.value)} />
            </FormField>
            <Button type="button" variant="ghost" size="sm" disabled={!modele || sending}
              onClick={() => {
                if (!modele) return;
                const separateur = draftBody && !draftBody.startsWith('\n\n') ? '\n\n' : '';
                setDraftBody(`${modele.texte}${separateur}${draftBody}`);
                setModeleId('');
                corpsMessage.current?.focus();
              }}>
              Insérer le modèle
            </Button>
          </div>
        )}
        {/* Recipients */}
        <div className="border-b border-border px-6 py-3">
          <div className="flex flex-wrap items-end gap-3">
            <FormField label="À" htmlFor="emailcompose-destinataire" className="min-w-0 flex-1">
            <Input id="emailcompose-destinataire" aria-label="Destinataire"
              type="text"
              value={toInput}
              onChange={(e) => setToInput(e.target.value)}
              placeholder="destinataire@example.com, ..."
            />
            </FormField>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setShowCcBcc(!showCcBcc)}
              aria-expanded={showCcBcc}
            >
              Cc/Cci
              {showCcBcc ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
            </Button>
          </div>
        </div>

        <div className="border-b border-border px-6 py-2">
          {!draftReply && (
            <Button variant="ghost" size="sm" className="mr-2" disabled={sending} onClick={() => setRedactionOuverte(true)}>
              <Sparkles className="w-4 h-4" />
              Rédiger avec Thérèse
            </Button>
          )}
          <Button variant="ghost" size="sm" aria-expanded={variablesOuvertes} disabled={sending}
            onClick={() => {
              setPanneauVariables(variablesOuvertes ? 'replié' : 'ouvert');
              if (!variablesOuvertes && !pageContacts && !contactsEnCours) void chargerContacts();
            }}>
            Variables de contact
          </Button>
          {variablesOuvertes && (
            <div className="space-y-2 py-2 text-sm">
              <FormField label="Fiche de contact" htmlFor="emailcompose-contact">
                <Select id="emailcompose-contact" value={idContact} disabled={sending}
                  onChange={event => {
                    setIdContact(event.target.value);
                    setError(null);
                  }}
                  options={[
                    { value: '', label: 'Choisir une fiche' },
                    ...contacts.map(fiche => ({
                      value: fiche.id,
                      label: [[fiche.first_name, fiche.last_name].filter(Boolean).join(' '), fiche.company, fiche.email]
                        .filter(Boolean).join(' · ') || 'Fiche sans nom ni adresse',
                    })),
                  ]} />
              </FormField>
              {contactsEnCours && <p role="status">Chargement des contacts…</p>}
              {erreurContacts && <Alerte>Impossible de charger les contacts.</Alerte>}
              {!contactsEnCours && !erreurContacts && contacts.length === 0 && <p>Aucune fiche de contact.</p>}
              {(plusDeContacts || erreurContacts) && (
                <Button variant="ghost" size="sm" disabled={contactsEnCours || sending} onClick={() => void chargerContacts()}>
                  {erreurContacts ? 'Réessayer' : 'Afficher d’autres contacts'}
                </Button>
              )}
              <p className="text-text-muted">
                Dans À, utilise <code>{'{{email}}'}</code>. Dans l’objet et le message, utilise <code>{'{{prénom}}'}</code>,{' '}
                <code>{'{{nom}}'}</code> ou <code>{'{{entreprise}}'}</code>. L’aperçu sous le message affiche les valeurs de la fiche.
              </p>
              <p className="text-text-muted">Un brouillon sauvegardé conserve les valeurs de la fiche.</p>
            </div>
          )}
        </div>

        {/* CC / BCC */}
        {showCcBcc && (
          <>
            <div className="border-b border-border px-6 py-3">
              <FormField label="Cc" htmlFor="emailcompose-cc">
                <Input id="emailcompose-cc"
                  type="text"
                  value={ccInput}
                  onChange={(e) => setCcInput(e.target.value)}
                  placeholder="copie@example.com, ..."
                />
              </FormField>
            </div>
            <div className="border-b border-border px-6 py-3">
              <FormField label="Cci" htmlFor="emailcompose-cci">
                <Input id="emailcompose-cci"
                  type="text"
                  value={bccInput}
                  onChange={(e) => setBccInput(e.target.value)}
                  placeholder="copie cachée@example.com, ..."
                />
              </FormField>
            </div>
          </>
        )}

        {/* Subject */}
        <div className="border-b border-border px-6 py-3">
          <FormField label="Objet" htmlFor="emailcompose-objet">
            <Input id="emailcompose-objet"
              type="text"
              value={draftSubject}
              onChange={(e) => setDraftSubject(e.target.value)}
              placeholder="Objet du message"
            />
          </FormField>
        </div>

        {/* Body */}
        <div className="flex-1 min-h-28 overflow-hidden">
          <Textarea
            ref={corpsMessage}
            aria-label="Corps du message"
            value={draftBody}
            onChange={(e) => setDraftBody(e.target.value)}
            placeholder="Écris ton message..."
            className="h-full resize-none rounded-sm border-0 px-6 py-4 focus:ring-inset"
          />
        </div>
        {utiliseVariables && !('erreur' in message) && (
          <section aria-label="Aperçu des variables de contact" className="border-t border-border px-6 py-3 text-sm">
            <h4 className="font-medium text-text">Aperçu des variables de contact</h4>
            <dl className="mt-2 space-y-1 break-words text-text">
              <div><dt className="inline text-text-muted">À · </dt><dd className="inline">{message.destinataires}</dd></div>
              <div><dt className="inline text-text-muted">Objet · </dt><dd className="inline">{message.sujet}</dd></div>
              <div><dt className="inline text-text-muted">Message · </dt><dd className="inline whitespace-pre-wrap">
                {draftIsHtml ? texteDuCorps({ body_plain: null, body_html: message.corps }) : message.corps}
              </dd></div>
            </dl>
          </section>
        )}
        {fichiers.length > 0 && (
          <div className="space-y-2 border-t border-border px-6 py-3">
            <ul aria-label="Pièces jointes" className="max-h-28 space-y-1 overflow-auto">
              {fichiers.map((fichier, index) => (
                <li key={index} className="flex items-center gap-2 text-sm text-text">
                  <span className="min-w-0 flex-1 break-all">{fichier.name}</span>
                  <span className="shrink-0 text-text-muted">{poidsLisible(fichier.size)}</span>
                  <Button variant="ghost" size="icon" aria-label={`Retirer ${fichier.name}`} disabled={sending}
                    onClick={() => {
                      setFichiers(choix => choix.filter((_, i) => i !== index));
                      setError(null);
                    }}>
                    <X className="h-4 w-4" />
                  </Button>
                </li>
              ))}
            </ul>
            <p role="status" aria-label="Poids total des pièces jointes" className="text-sm text-text-muted">
              Poids total des pièces jointes · {poidsLisible(poidsTotal)}
            </p>
          </div>
        )}
      </div>

      <ResponseGeneratorModal
        isOpen={redactionOuverte}
        onClose={() => setRedactionOuverte(false)}
        accountId={currentAccountId ?? ''}
        nouveauMail={{ destinataires: parseRecipients(toInput), objet: draftSubject }}
        onUseResponse={(corps, generationId, objet) => {
          // Rien ne part ici : le brouillon revient dans les champs, à relire.
          if (objet?.trim()) setDraftSubject(objet.trim());
          const separateur = draftBody.trim() ? '\n\n' : '';
          setDraftBody(`${corps}${separateur}${draftBody.trim() ? draftBody : ''}`);
          useEmailStore.setState({ draftGenerationId: generationId });
          setRedactionOuverte(false);
          corpsMessage.current?.focus();
        }}
      />
      {showCancelConfirm && createPortal(
        <DialogShell open onClose={() => setShowCancelConfirm(false)} ariaLabel={TITRE_ABANDON}
          className="mx-3 w-full max-w-md space-y-4 rounded-md border border-border bg-surface p-4 text-text shadow-xl">
          <h3 className="text-lg font-semibold">{TITRE_ABANDON}</h3>
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setShowCancelConfirm(false)}>
              Non, continuer
            </Button>
            <Button type="button" variant="danger" onClick={confirmCancel}>
              Oui, abandonner
            </Button>
          </div>
        </DialogShell>,
        document.body,
      )}

      {/* Actions */}
      <div className="px-6 py-4 border-t border-border/30">
        {envoiIncertain && (
          <Alerte className="mb-3">
            Impossible de confirmer l’envoi. Ce message a peut-être déjà été envoyé.
            Sauvegarde ou ferme ce brouillon, puis vérifie le dossier Envoyés de cette boîte.
            {compteEnvoi?.provider === 'imap' && ' Un envoi peut avoir abouti même si la copie manque.'}
            {tentativeRef.current && (
              <div className="mt-2">
                <Button type="button" variant="secondary" size="sm" disabled={verificationEnCours} onClick={() => void verifierLEnvoiIncertain()}>
                  {verificationEnCours && <Spinner taille="bouton" className="mr-2" />}
                  Vérifier dans mes messages envoyés
                </Button>
              </div>
            )}
          </Alerte>
        )}
        {constat && <p role="status" className="mb-3 text-sm text-text">{constat}</p>}
        {(limiteDepassee || error) && (
          <Alerte id={idErreur} className="mb-3">
            {limiteDepassee ? 'Le poids total dépasse la limite de 25 Mo. Retire une pièce jointe pour continuer.' : error}
          </Alerte>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 max-[840px]:items-stretch">
          <div className="flex flex-wrap items-center gap-2 max-[840px]:basis-full">
            <Button
              variant="primary"
              size="sm"
              onClick={handleSend}
              disabled={sending || limiteDepassee || envoiIncertain}
              aria-describedby={error && !limiteDepassee ? idErreur : undefined}
            >
              {sending ? (
                <>
                  <Spinner taille="bouton" className="mr-2" />
                  Envoi...
                </>
              ) : (
                <>
                  <Send className="w-4 h-4 mr-2" />
                  Envoyer
                </>
              )}
            </Button>
            <Button variant="ghost" size="sm" onClick={handleSaveDraft} disabled={sending || limiteDepassee}>
              Sauvegarder brouillon
            </Button>
            <input ref={selectionFichiers} type="file" aria-label="Joindre des fichiers" multiple hidden
              onChange={event => {
                const selection = Array.from(event.currentTarget.files ?? []);
                setFichiers(choix => [...choix, ...selection]);
                event.currentTarget.value = '';
                setError(null);
              }}
            />
            <Button variant="ghost" size="sm" onClick={() => selectionFichiers.current?.click()} disabled={sending}>
              <Paperclip className="mr-2 h-4 w-4" />
              Joindre des fichiers
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
