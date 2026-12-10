import { useEffect, useState } from 'react';
import { etatSync, previsualiserDossierProjet } from '../../services/api';
import type { ApercuDossierProjet, FichierDossierProjet } from '../../services/api/chat';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';

export interface AccordDossier {
  id: string;
  conversationId: string;
  brouillon: string;
}

interface Props {
  projectId: string;
  conversationId: string;
  brouillon: string;
  modele: string | null;
  destination: string;
  indisponible: boolean;
  onConfirmer: (accord: AccordDossier) => void;
}

function ListeFichiers({ titre, fichiers }: { titre: string; fichiers: FichierDossierProjet[] }) {
  return (
    <section>
      <h3 className="mb-1 text-sm font-semibold text-text">{titre}</h3>
      {fichiers.length ? (
        <ul className="divide-y divide-border rounded-md border border-border">
          {fichiers.map((fichier) => (
            <li key={fichier.chemin} className="px-3 py-2">
              <p className="break-all text-sm text-text">{fichier.chemin}</p>
              <p className="text-xs text-text-muted">
                {fichier.format} · {fichier.octets === null ? 'Taille inconnue' : `${fichier.octets} octets`}
                {fichier.motif && ` · ${fichier.motif}`}
              </p>
            </li>
          ))}
        </ul>
      ) : <p className="text-sm text-text-muted">Aucun fichier</p>}
    </section>
  );
}

export function DossierProjetChat({
  projectId, conversationId, brouillon, modele, destination, indisponible, onConfirmer,
}: Props) {
  const [racinePresente, setRacinePresente] = useState(false);
  const [chargement, setChargement] = useState(false);
  const [erreur, setErreur] = useState('');
  const [lot, setLot] = useState<{
    apercu: ApercuDossierProjet;
    brouillon: string;
    destination: string;
  } | null>(null);

  useEffect(() => {
    let active = true;
    if (indisponible) return;
    void etatSync(projectId).then(
      (etat) => { if (active) setRacinePresente(Boolean(etat.racine)); },
      () => { if (active) setRacinePresente(false); },
    );
    return () => { active = false; };
  }, [projectId, indisponible]);

  async function ouvrirApercu() {
    if (chargement) return;
    setChargement(true);
    setErreur('');
    try {
      const apercu = await previsualiserDossierProjet(conversationId);
      setLot({ apercu, brouillon, destination });
    } catch (cause) {
      setErreur(cause instanceof Error ? cause.message : 'Le dossier est indisponible.');
    } finally {
      setChargement(false);
    }
  }

  if (!racinePresente) return null;
  const apercu = lot?.apercu;
  const identique = lot?.brouillon === brouillon && lot?.destination === destination;
  const fermer = () => setLot(null);

  return (
    <div className="mb-2 flex flex-wrap items-center gap-2">
      <Button
        type="button"
        variant="secondary"
        size="sm"
        disabled={indisponible || !brouillon.trim()}
        aria-disabled={chargement}
        className="aria-disabled:cursor-wait aria-disabled:opacity-50"
        onClick={() => void ouvrirApercu()}
      >
        {chargement ? 'Lecture du dossier…' : 'Analyser le dossier du projet'}
      </Button>
      {erreur && <p role="alert" className="text-sm text-error">{erreur}</p>}
      <DialogShell
        open={Boolean(apercu)}
        onClose={fermer}
        ariaLabel="Fichiers du dossier à analyser"
        className="mx-3 flex max-h-[85dvh] w-full max-w-xl flex-col rounded-md border border-border bg-surface-elevated shadow-xl"
      >
        {apercu && (
          <>
            <header className="shrink-0 border-b border-border p-4">
              <h2 className="font-semibold text-text">Fichiers du dossier à analyser</h2>
              <p className="mt-1 break-words text-sm text-text">
                Destinataire : {apercu.destination ?? (apercu.fournisseur && libelleDuFournisseur(apercu.fournisseur))}
                {' · '}{apercu.modele ?? modele}
                {!apercu.destination && apercu.adresse && ` · ${apercu.adresse}`}
              </p>
              <p className="mt-1 text-sm text-text-muted">
                {apercu.octets_lus} octets de fichiers retenus. Le modèle reçoit le texte extrait de ces fichiers.
                {' '}Les fiches mémoire restent de côté pour cet envoi.
              </p>
            </header>
            <div className="min-h-0 space-y-4 overflow-auto p-4">
              <ListeFichiers titre="Fichiers lus" fichiers={apercu.lus} />
              <ListeFichiers titre="Fichiers ignorés" fichiers={apercu.ignores} />
              {apercu.inventaire_partiel && (
                <p className="text-sm text-text-muted">Inventaire arrêté à la limite du parcours. Le reste du dossier est ignoré.</p>
              )}
              {!identique && <p role="status" className="text-sm text-warning">Le brouillon ou la destination a changé. Refais l’aperçu.</p>}
            </div>
            <footer className="flex shrink-0 flex-wrap justify-end gap-2 border-t border-border p-4">
              <Button type="button" variant="secondary" onClick={fermer}>Annuler</Button>
              <Button
                type="button"
                variant="primary"
                disabled={indisponible || !identique || !apercu.lus.length}
                onClick={() => {
                  fermer();
                  onConfirmer({ id: apercu.id, conversationId, brouillon });
                }}
              >
                Confirmer et envoyer
              </Button>
            </footer>
          </>
        )}
      </DialogShell>
    </div>
  );
}
