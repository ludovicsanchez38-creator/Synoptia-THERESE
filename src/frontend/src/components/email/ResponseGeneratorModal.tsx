/**
 * ResponseGeneratorModal.tsx
 *
 * Modal pour générer et éditer des réponses emails via IA.
 * US-EMAIL-09: Génération de réponse IA
 */

import React, { useState, useRef, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { X, Sparkles, RefreshCw, Check } from '../../lib/icones';
import { ModeleDuService } from '../ui/ModeleDuService';
import * as api from '../../services/api';
import { Z_LAYER } from '../../styles/z-layers';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { Spinner } from '../ui/Spinner';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { Carte } from '../ui/Carte';
import { FormField } from '../ui/FormField';
import { Segments } from '../ui/Segments';
import { Input } from '../ui/Input';
import { Textarea } from '../ui/Textarea';
import { EmailReplyIntent } from './EmailReplyIntent';

interface ResponseGeneratorModalProps {
  isOpen: boolean;
  onClose: () => void;
  /** Mail reçu auquel on répond. Absent : rédaction d'un nouveau mail (0.91, point 17 septies). */
  messageId?: string;
  accountId: string;
  onUseResponse: (response: string, generationId?: string, objet?: string) => void;
  /** Destinataires et objet déjà saisis dans « Nouveau message ». */
  nouveauMail?: { destinataires: string[]; objet: string };
}

type Tone = 'formal' | 'friendly' | 'neutral';
type Length = 'short' | 'medium' | 'detailed';

const TONE_OPTIONS = [
  { value: 'formal' as Tone, label: 'Formel', description: 'Professionnel et courtois' },
  { value: 'friendly' as Tone, label: 'Amical', description: 'Décontracté et chaleureux' },
  { value: 'neutral' as Tone, label: 'Neutre', description: 'Équilibré' },
];

const LENGTH_OPTIONS = [
  { value: 'short' as Length, label: 'Court', description: '2-3 phrases' },
  { value: 'medium' as Length, label: 'Moyen', description: '1 paragraphe' },
  { value: 'detailed' as Length, label: 'Détaillé', description: '2-3 paragraphes' },
];

export function ResponseGeneratorModal({
  isOpen,
  onClose,
  messageId,
  accountId,
  onUseResponse,
  nouveauMail,
}: ResponseGeneratorModalProps) {
  const estNouveau = !messageId;
  const [tone, setTone] = useState<Tone>('formal');
  const [length, setLength] = useState<Length>('medium');
  const [intention, setIntention] = useState('');
  const [dictéeEnCours, setDictéeEnCours] = useState(false);
  const [draft, setDraft] = useState<string>('');
  const [objet, setObjet] = useState<string>('');
  const [isGenerating, setIsGenerating] = useState(false);
  const [hasGenerated, setHasGenerated] = useState(false);
  // BUG-171. L'erreur était écrite DANS le champ brouillon : le texte de la
  // panne se retrouvait à la place de la réponse, et l'utilisateur devait
  // fermer puis rouvrir la fenêtre pour réessayer. Elle a désormais sa place.
  const [erreur, setErreur] = useState<string | null>(null);
  const generationRef = useRef(0);
  const contexteRef = useRef({ isOpen, messageId, accountId });
  contexteRef.current = { isOpen, messageId, accountId };
  const resultatRef = useRef<{ messageId?: string; accountId: string; generationId?: string } | null>(null);

  // US-013 : piège de focus + Échap. onClose vient du parent sous forme de fléchée
  // recréée à chaque rendu : on le stabilise (ref) pour ne pas réarmer le piège
  // (et faire sauter le focus) à chaque re-render d'EmailDetail.
  const dialogRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  React.useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);
  const handleEscape = useCallback(() => onCloseRef.current(), []);
  useDialogFocusTrap(dialogRef, { active: isOpen, onEscape: handleEscape });

  const generateResponse = async () => {
    if (isGenerating || dictéeEnCours || (estNouveau && !intention.trim())) return;
    const generation = ++generationRef.current;
    const estCourante = () => generation === generationRef.current
      && contexteRef.current.isOpen
      && contexteRef.current.messageId === messageId
      && contexteRef.current.accountId === accountId;
    setIsGenerating(true);
    setErreur(null);
    try {
      const consigne = intention.trim();
      if (!messageId) {
        const objetSaisi = nouveauMail?.objet.trim();
        const nouveau = await api.generateNewEmail(accountId || null, {
          intent: consigne, tone, length, to: nouveauMail?.destinataires ?? [],
          ...(objetSaisi ? { subject: objetSaisi } : {}),
        });
        if (!estCourante()) return;
        resultatRef.current = { messageId, accountId, generationId: nouveau.ai_generation_id || undefined };
        setObjet(nouveau.subject || objetSaisi || '');
        setDraft(nouveau.body);
        setHasGenerated(true);
        return;
      }
      const argumentsOptionnels: [string?] = consigne ? [consigne] : [];
      const response = await api.generateEmailResponse(messageId, accountId, tone, length, ...argumentsOptionnels);
      if (!estCourante()) return;
      resultatRef.current = { messageId, accountId, generationId: response.ai_generation_id || undefined };
      setDraft(response.draft);
      setHasGenerated(true);
    } catch (error) {
      if (!estCourante()) return;
      // Le backend renvoie une cause déjà traduite et nettoyée : clé refusée,
      // modèle sans outils, délai dépassé, fournisseur injoignable. On
      // l'affiche telle quelle plutôt que de la remplacer par un message
      // unique qui n'apprend rien.
      const cause = (error as { message?: string } | null)?.message?.trim();
      setErreur(
        cause && cause.length > 10
          ? cause
          : "La rédaction assistée n'a pas abouti. Réessaie, ou vérifie ton modèle dans Réglages, rubrique IA.",
      );
    } finally {
      if (estCourante()) setIsGenerating(false);
    }
  };

  const handleUse = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (!isOpen || isGenerating || !hasGenerated
      || resultatRef.current?.messageId !== messageId
      || resultatRef.current?.accountId !== accountId) return;
    try {
      if (estNouveau) onUseResponse(draft, resultatRef.current?.generationId, objet);
      else if (resultatRef.current?.generationId) onUseResponse(draft, resultatRef.current.generationId);
      else onUseResponse(draft);
    } catch (err) {
      console.error('ResponseGeneratorModal: erreur dans onUseResponse', err);
      // Fallback : fermer le modal même si onUseResponse a échoué
      onClose();
    }
    // NE PAS appeler onClose() ici : onUseResponse gère la fermeture
    // et appelle startComposing qui démonte EmailDetail (et donc ce portal)
  };

  React.useEffect(() => {
    // Chaque ouverture et chaque message a sa session. Les réponses, erreurs
    // et finally d'une session quittée ne touchent jamais la suivante.
    generationRef.current += 1;
    resultatRef.current = null;
    setDraft('');
    setObjet('');
    setHasGenerated(false);
    setIsGenerating(false);
    setErreur(null);
    setTone('formal');
    setLength('medium');
    setIntention('');
    setDictéeEnCours(false);
    return () => { generationRef.current += 1; };
  }, [isOpen, messageId, accountId]);

  if (!isOpen) return null;

  // Le portail garde la fenêtre au-dessus du lecteur de courrier.
  return createPortal(
    <>
      <div
        aria-hidden="true"
        className={`fixed inset-0 bg-black/60 backdrop-blur-sm ${Z_LAYER.MODAL_NESTED}`}
        onClick={onClose}
      />
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label={estNouveau ? 'Rédaction du mail' : 'Génération de réponse email'}
        className={`fixed left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 ${Z_LAYER.MODAL_NESTED} w-[calc(100%-1rem)] max-w-3xl max-h-[calc(100dvh-1rem)] overflow-y-auto`}
      >
      <Carte className="p-4 sm:p-6">
        {/* Header */}
        <div className="flex items-start justify-between mb-6">
          <div className="flex items-center gap-3">
            <div className="rounded-full bg-accent-tint p-2">
              <Sparkles className="h-5 w-5 text-accent" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-text">
                {estNouveau ? 'Brouillon du mail' : 'Brouillon de réponse'}
              </h2>
              {/* 0.90, lot 4 (Patrick, Marie, audit 090) : ce bouton prépare, il n'envoie pas. */}
              <p className="text-sm text-text-muted">Thérèse prépare un brouillon : tu le relis, rien ne part sans toi.</p>
            </div>
          </div>
          <Button
            variant="ghost"
            size="icon"
            onClick={onClose}
            aria-label="Fermer la génération de réponse"
          >
            <X className="w-5 h-5" />
          </Button>
        </div>

        <EmailReplyIntent
          key={JSON.stringify([messageId, accountId])}
          value={intention}
          onChange={setIntention}
          onDictationBusy={setDictéeEnCours}
          disabled={isGenerating}
          {...(estNouveau ? {
            libelle: 'Ce que je veux écrire',
            exemple: 'Par exemple : remercier pour la commande et proposer une visite jeudi.',
          } : {})}
        />

        {/* Options */}
        <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2">
          {/* Tone */}
          <div className="space-y-2">
            <p className="text-sm font-semibold text-text">Ton</p>
            <Segments
              label="Ton de la réponse"
              options={TONE_OPTIONS.map((option) => ({ id: option.value, label: option.label }))}
              valeur={tone}
              onChange={(value) => setTone(value as Tone)}
              className="flex-wrap"
            />
            <p className="text-sm text-text-muted">{TONE_OPTIONS.find((option) => option.value === tone)?.description}</p>
          </div>

          {/* Length */}
          <div className="space-y-2">
            <p className="text-sm font-semibold text-text">Longueur</p>
            <Segments
              label="Longueur de la réponse"
              options={LENGTH_OPTIONS.map((option) => ({ id: option.value, label: option.label }))}
              valeur={length}
              onChange={(value) => setLength(value as Length)}
              className="flex-wrap"
            />
            <p className="text-sm text-text-muted">{LENGTH_OPTIONS.find((option) => option.value === length)?.description}</p>
          </div>
        </div>

        {erreur && <Alerte className="mb-4">{erreur}</Alerte>}

        {/* Draft */}
        {estNouveau && (hasGenerated || isGenerating) && <FormField label="Objet" htmlFor="email-new-subject" className="mb-4">
          <Input id="email-new-subject" aria-label="Objet du brouillon"
            value={objet}
            onChange={(e) => setObjet(e.target.value)}
            disabled={isGenerating}
          />
        </FormField>}
        {(hasGenerated || isGenerating) && <FormField label="Brouillon" htmlFor="email-response-draft" className="mb-6">
          <Textarea id="email-response-draft" aria-label={estNouveau ? 'Brouillon du mail' : 'Brouillon de réponse'}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            disabled={isGenerating}
            placeholder="Génération en cours..."
            className="h-40 resize-y"
          />
        </FormField>}

        {/* Actions */}
        <div className="flex flex-wrap items-center justify-end gap-3 max-[840px]:justify-start">
          {/* 0.90, lot 4 : le modèle qui rédige, à côté du bouton qui l'appelle. */}
          <ModeleDuService className="mr-auto" />
          <Button
            variant="ghost"
            onClick={onClose}
          >
            Annuler
          </Button>

          <Button
            variant={hasGenerated ? 'secondary' : 'primary'}
            onClick={() => void generateResponse()}
            disabled={isGenerating || dictéeEnCours || (estNouveau && !intention.trim())}
          >
            {isGenerating ? <Spinner taille="bouton" /> : hasGenerated
              ? <RefreshCw className="w-4 h-4" /> : <Sparkles className="w-4 h-4" />}
            {isGenerating ? 'Génération…' : erreur ? 'Réessayer' : hasGenerated ? 'Régénérer' : 'Générer'}
          </Button>

          <Button
            variant="primary"
            onClick={handleUse}
            disabled={!hasGenerated || isGenerating}
          >
            <Check className="w-4 h-4" />
            Utiliser
          </Button>
        </div>
      </Carte>
      </div>
    </>,
    document.body
  );
}
