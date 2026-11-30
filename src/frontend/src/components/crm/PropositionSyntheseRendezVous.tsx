import { useEffect, useRef, useState } from 'react';
import { grantCloudConsent, hasCloudConsent } from '../../lib/consent';
import { gesteBloqueEnDemo } from '../../lib/gesteEnDemo';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import {
  lireDestinationSynthese, proposerSyntheseRendezVous,
  type DestinationSyntheseRendezVous, type SyntheseRendezVous,
} from '../../services/api/meetingNotes';
import { CloudConsentDialog } from '../shared/CloudConsentDialog';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';

const DONNEES = ['texte de la transcription affichée'];
const LIMITE_TRANSCRIPTION = 60_000;

interface PropositionSyntheseProps {
  transcription: string;
  saisieRemplie: boolean;
  onApply: (synthese: SyntheseRendezVous) => void;
}

export function PropositionSyntheseRendezVous({ transcription, saisieRemplie, onApply }: PropositionSyntheseProps) {
  const action = useRef<AbortController | null>(null);
  const [occupee, setOccupee] = useState(false);
  const [confirmation, setConfirmation] = useState<DestinationSyntheseRendezVous | null>(null);
  const [synthese, setSynthese] = useState<SyntheseRendezVous | null>(null);
  const [erreur, setErreur] = useState('');
  useEffect(() => () => action.current?.abort(), []);

  async function demander(destinationConfirmee?: DestinationSyntheseRendezVous) {
    if (action.current || gesteBloqueEnDemo()) return;
    const controleur = new AbortController();
    const { signal } = controleur;
    action.current = controleur;
    setOccupee(true);
    setErreur('');
    setConfirmation(null);
    try {
      const destination = destinationConfirmee ?? await lireDestinationSynthese(signal);
      if (signal.aborted) return;
      if (destination.fournisseur && !destinationConfirmee) {
        setConfirmation(destination);
        return;
      }
      if (destination.fournisseur && !hasCloudConsent('documents', destination.fournisseur)) {
        grantCloudConsent('documents', destination.fournisseur, DONNEES);
      }
      const proposition = await proposerSyntheseRendezVous(transcription, destination.destination, signal);
      if (!signal.aborted) setSynthese(proposition);
    } catch (error) {
      if (!signal.aborted) {
        setErreur(error instanceof Error ? error.message : 'La synthèse est indisponible. Tu peux remplir la note à la main.');
      }
    } finally {
      action.current = null;
      if (!signal.aborted) setOccupee(false);
    }
  }

  if (transcription.length > LIMITE_TRANSCRIPTION) {
    return <p className="text-sm text-text-muted">La transcription dépasse 60 000 caractères. Remplis la note à partir du texte affiché.</p>;
  }

  return (
    <div className="space-y-2 border-t border-border pt-2">
      {confirmation?.fournisseur ? (
        <CloudConsentDialog
          title={`Envoyer la transcription à ${confirmation.libelle ?? libelleDuFournisseur(confirmation.fournisseur)} ?`}
          dataCategories={DONNEES}
          onCancel={() => setConfirmation(null)}
          onConfirm={() => void demander(confirmation)}
          testId="note-rdv-accord-synthese"
        />
      ) : (
        <Button type="button" variant="secondary" size="sm" onClick={() => void demander()} disabled={occupee}>
          {occupee ? 'Synthèse en cours…' : 'Proposer une synthèse'}
        </Button>
      )}
      {erreur && <Alerte>{erreur}</Alerte>}
      {synthese && (
        <div className="space-y-2 break-words rounded-md bg-surface-2 p-3 text-sm text-text" aria-label="Proposition de synthèse" role="region">
          <h4 className="font-semibold">Proposition de synthèse à relire</h4>
          <p className="whitespace-pre-wrap">{synthese.resume}</p>
          {synthese.technique && <p className="whitespace-pre-wrap">{synthese.technique}</p>}
          {!!synthese.prochaines_etapes.length && (
            <ul className="ml-4 list-disc">
              {synthese.prochaines_etapes.map((etape, position) => <li key={position}>{etape}</li>)}
            </ul>
          )}
          <Button type="button" variant="secondary" size="sm" onClick={() => {
            onApply(synthese);
            setSynthese(null);
          }}>
            {saisieRemplie ? 'Remplacer la saisie par la proposition' : 'Reprendre la proposition'}
          </Button>
        </div>
      )}
    </div>
  );
}
