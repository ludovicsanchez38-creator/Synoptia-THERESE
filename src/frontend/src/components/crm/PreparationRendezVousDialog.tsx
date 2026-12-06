import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { X } from '../../lib/icones';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { libelleTypeActivite } from '../../lib/activitesCrm';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { lirePreparationRendezVous, type PreparationRendezVous } from '../../services/api/preparationRendezVous';
import { Z_LAYER } from '../../styles/z-layers';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { FormField } from '../ui/FormField';
import { Textarea } from '../ui/Textarea';

export const TITRE_PREPARATION_RENDEZ_VOUS = 'Préparer un rendez-vous';

const jourDeLEchange = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeZone: 'UTC' });

function dateAffichee(jour: string) {
  return jourDeLEchange.format(new Date(jour));
}

function coordonnees(contact: PreparationRendezVous['contact']): [string, string][] {
  return [
    ['E-mail', contact.email], ['Téléphone', contact.telephone], ['Adresse', contact.adresse],
  ].filter((ligne): ligne is [string, string] => Boolean(ligne[1]));
}

function ligneDocument(document: PreparationRendezVous['documents'][number]) {
  return [document.titre, document.dossier].filter(Boolean).join(' · ');
}

const AUCUN_ECHANGE = 'Aucun échange ni note dans le CRM.';
const AUCUN_DOCUMENT = 'Aucun document rattaché.';
const HISTORIQUE_COURT = 'Seuls les 5 échanges les plus récents sont affichés.';
const DOCUMENTS_COURTS = 'Seuls les 5 documents les plus récents sont affichés.';

interface PreparationRendezVousDialogProps {
  ficheId: string;
  onClose: () => void;
}

export function PreparationRendezVousDialog({ ficheId, onClose }: PreparationRendezVousDialogProps) {
  const dialogue = useRef<HTMLDivElement>(null);
  const [preparation, setPreparation] = useState<PreparationRendezVous | null>(null);
  const [erreur, setErreur] = useState('');
  const [relance, setRelance] = useState(0);
  const [complement, setComplement] = useState('');
  const [copie, setCopie] = useState<'faite' | 'echec' | null>(null);

  useDialogFocusTrap(dialogue, { active: true, isolateBackground: true });
  useEffect(() => pushEscapeHandler(onClose), [onClose]);
  useEffect(() => {
    const controle = new AbortController();
    // StrictMode abandonne son premier montage avant la lecture.
    queueMicrotask(() => {
      if (controle.signal.aborted) return;
      void lirePreparationRendezVous(ficheId, controle.signal).then(
        (resultat) => { if (!controle.signal.aborted) setPreparation(resultat); },
        (cause: unknown) => {
          if (!controle.signal.aborted) {
            setErreur(cause instanceof Error ? cause.message : 'La préparation n’a pas pu être chargée.');
          }
        },
      );
    });
    return () => controle.abort();
  }, [ficheId, relance]);

  async function copier() {
    if (!preparation) return;
    const { contact, historique, documents } = preparation;
    const texte = [
      'Préparation du rendez-vous',
      [contact.personne, contact.entreprise, ...coordonnees(contact).map(([libelle, valeur]) => `${libelle} : ${valeur}`),
        contact.notes].filter(Boolean).join('\n'),
      ['Échanges et notes', ...historique.map((echange) => [
        `${dateAffichee(echange.date)} · ${libelleTypeActivite(echange.type)} · ${echange.titre}`,
        echange.extrait, echange.prochaine_etape ? `Suite : ${echange.prochaine_etape}` : null,
      ].filter(Boolean).join('\n')), historique.length === 0 && AUCUN_ECHANGE,
        !preparation.historique_complet && HISTORIQUE_COURT].filter(Boolean).join('\n'),
      ['Documents liés', ...documents.map(ligneDocument), documents.length === 0 && AUCUN_DOCUMENT,
        !preparation.documents_complets && DOCUMENTS_COURTS].filter(Boolean).join('\n'),
      complement.trim() && `Complément\n${complement.trim()}`,
    ].filter(Boolean).join('\n\n');
    try {
      await navigator.clipboard.writeText(texte);
      setCopie('faite');
    } catch {
      setCopie('echec');
    }
  }

  return createPortal(
    <div className={`fixed inset-0 flex items-center justify-center p-4 ${Z_LAYER.MODAL_NESTED}`}>
      <div className="absolute inset-0 bg-black/50" data-dialog-backdrop onClick={onClose} />
      <div
        ref={dialogue}
        role="dialog"
        aria-modal="true"
        aria-label={TITRE_PREPARATION_RENDEZ_VOUS}
        className="relative max-h-[90dvh] w-full max-w-2xl overflow-y-auto rounded-md border border-border bg-surface p-4 text-text shadow-2xl [overflow-wrap:anywhere] sm:p-6"
      >
        <header className="mb-4 flex items-start justify-between gap-3">
          <h2 className="text-lg font-semibold">{TITRE_PREPARATION_RENDEZ_VOUS}</h2>
          <Button type="button" size="icon" variant="ghost" onClick={onClose} aria-label="Fermer la préparation">
            <X size={18} />
          </Button>
        </header>
        {erreur && (
          <Alerte
            titre="La préparation est indisponible."
            action={<Button variant="secondary" onClick={() => {
              setErreur('');
              setRelance((valeur) => valeur + 1);
            }}>Réessayer</Button>}
          >
            {erreur}
          </Alerte>
        )}
        {!erreur && !preparation && <p role="status" className="text-sm text-text-muted">Chargement de la préparation…</p>}
        {preparation && (
          <div className="space-y-4 text-sm">
            <section className="rounded-md border border-border bg-surface-2 p-3">
              <h3 className="font-semibold">{preparation.contact.personne || preparation.contact.entreprise || 'Fiche CRM'}</h3>
              {preparation.contact.personne && preparation.contact.entreprise && <p>{preparation.contact.entreprise}</p>}
              <dl className="mt-2 space-y-0.5">
                {coordonnees(preparation.contact).map(([libelle, valeur]) => (
                  <div key={libelle} className="flex flex-wrap gap-x-2">
                    <dt className="text-text-muted">{libelle}</dt>
                    <dd>{valeur}</dd>
                  </div>
                ))}
              </dl>
              {preparation.contact.notes && <p className="mt-2">{preparation.contact.notes}</p>}
            </section>
            <section>
              <h3 className="mb-2 font-semibold">Échanges et notes</h3>
              {preparation.historique.length === 0 && <p className="text-text-muted">{AUCUN_ECHANGE}</p>}
              <ul className="divide-y divide-border">
                {preparation.historique.map((echange) => (
                  <li key={echange.id} className="py-2">
                    <p className="text-xs text-text-muted">
                      <time dateTime={echange.date}>{dateAffichee(echange.date)}</time> · {libelleTypeActivite(echange.type)}
                    </p>
                    <p className="font-medium">{echange.titre}</p>
                    {echange.extrait && <p>{echange.extrait}</p>}
                    {echange.prochaine_etape && (
                      <p className="text-text-muted">{'Suite\u2009: '}{echange.prochaine_etape}</p>
                    )}
                  </li>
                ))}
              </ul>
              {!preparation.historique_complet && <p className="text-xs text-text-muted">{HISTORIQUE_COURT}</p>}
            </section>
            <section>
              <h3 className="mb-2 font-semibold">Documents liés</h3>
              {preparation.documents.length === 0 && <p className="text-text-muted">{AUCUN_DOCUMENT}</p>}
              <ul className="space-y-1">
                {preparation.documents.map((document) => (
                  <li key={document.id}>
                    <span>{document.titre}</span>
                    {document.dossier && <span className="text-text-muted"> · <span>{document.dossier}</span></span>}
                  </li>
                ))}
              </ul>
              {!preparation.documents_complets && <p className="mt-1 text-xs text-text-muted">{DOCUMENTS_COURTS}</p>}
            </section>
            <FormField
              label="Complément facultatif (ex. texte LinkedIn collé)"
              htmlFor="preparation-complement"
              description="Copie la préparation si tu veux conserver ce complément après la fermeture."
            >
              <Textarea id="preparation-complement" rows={2} maxLength={500} value={complement} onChange={(event) => {
                setComplement(event.target.value);
                setCopie(null);
              }} />
            </FormField>
            <footer className="flex flex-wrap items-center gap-3">
              <Button type="button" onClick={() => void copier()}>Copier la préparation</Button>
              {copie === 'faite' && <p role="status">Préparation copiée.</p>}
              {copie === 'echec' && <p role="alert">La copie a échoué. Le texte reste visible dans la préparation.</p>}
            </footer>
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}
