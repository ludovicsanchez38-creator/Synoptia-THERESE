/**
 * 0.93 : « parti » se constate. Après un envoi, THÉRÈSE cherche le mail dans
 * les messages envoyés du compte et le dit. C'est aussi le bon moment pour
 * demander « préviens-moi si je n'ai pas de réponse » : une date, un clic.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { arreterSuivi, suivreReponse, verifierEnvoi, type EnvoiRetrouve, type SuiviReponse, type VerificationEnvoi } from '../../services/api/suiviReponses';
import { useEmailStore, type DernierEnvoi } from '../../stores/emailStore';
import { AlertTriangle, CheckCircle2, X } from '../../lib/icones';
import { Button } from '../ui/Button';
import { Spinner } from '../ui/Spinner';
import { ChoixDeLaDate } from './ChoixDeLaDate';

/** Un serveur range parfois l'envoi avec quelques secondes de retard. */
const NOUVEAUX_ESSAIS_MS = [2_000, 5_000];

function phraseDuConstat(verification: VerificationEnvoi | null, enCours: boolean, imap: boolean): string {
  if (enCours) return 'Le serveur a accepté ton mail. Je le cherche dans tes messages envoyés…';
  if (verification?.etat === 'retrouve') {
    const quand = verification.message?.quand;
    return `Retrouvé dans tes messages envoyés${quand ? `, ${quand}` : ''}.`;
  }
  if (verification?.etat === 'non_remis') return 'Le serveur vient de renvoyer ce mail : il n’a pas été remis. Vérifie l’adresse du destinataire.';
  if (verification?.etat === 'absent') {
    return imap
      ? 'Le serveur a accepté ton mail, mais je n’en trouve pas de copie dans tes messages envoyés.'
      : 'Le serveur a accepté ton mail, mais je ne le trouve pas encore dans tes messages envoyés.';
  }
  return 'Le serveur a accepté ton mail. Je n’ai pas pu relire tes messages envoyés pour le vérifier.';
}

async function chercherLEnvoi(envoi: DernierEnvoi, essais: number[], encoreUtile: () => boolean): Promise<VerificationEnvoi | null> {
  let constat: VerificationEnvoi = { etat: 'indisponible', message: null };
  for (let rang = 0; rang <= essais.length; rang += 1) {
    if (rang > 0) await new Promise((suite) => { setTimeout(suite, essais[rang - 1]); });
    if (!encoreUtile()) return null;
    try {
      constat = await verifierEnvoi({
        account_id: envoi.accountId, to: envoi.destinataires, subject: envoi.objet,
        ...(envoi.messageId ? { message_id: envoi.messageId } : {}), depuis: envoi.depuis,
      });
    } catch {
      constat = { etat: 'indisponible', message: null };
    }
    if (constat.etat !== 'absent') break;
  }
  return constat;
}

export function RecuDuDernierEnvoi({ envoi }: { envoi: DernierEnvoi }) {
  const compteImap = useEmailStore((etat) => etat.accounts.find((compte) => compte.id === envoi.accountId)?.provider === 'imap');
  const [verification, setVerification] = useState<VerificationEnvoi | null>(envoi.verification ?? null);
  const [enCours, setEnCours] = useState(!envoi.verification);
  const [suivi, setSuivi] = useState<SuiviReponse | null>(null);
  const [operation, setOperation] = useState(false);
  const [erreur, setErreur] = useState('');
  const vivant = useRef(true);

  const verifier = useCallback(async (essais: number[]) => {
    setEnCours(true);
    const constat = await chercherLEnvoi(envoi, essais, () => vivant.current);
    if (!constat || !vivant.current) return;
    setVerification(constat);
    setEnCours(false);
  }, [envoi]);

  useEffect(() => {
    vivant.current = true;
    if (!envoi.verification) void verifier(NOUVEAUX_ESSAIS_MS);
    return () => { vivant.current = false; };
  }, [envoi, verifier]);

  async function effectuer(geste: () => Promise<void>) {
    if (operation) return;
    setOperation(true);
    setErreur('');
    try {
      await geste();
    } catch (cause) {
      if (vivant.current) setErreur(cause instanceof Error ? cause.message : 'L’opération a échoué.');
    } finally {
      if (vivant.current) setOperation(false);
    }
  }

  const message: EnvoiRetrouve | null = verification?.etat === 'retrouve' ? verification.message : null;
  const refusees = envoi.refusees ?? [];
  const servis = envoi.destinataires.filter((adresse) => !refusees.includes(adresse));
  const inquietant = refusees.length > 0 || (!enCours && verification?.etat !== 'retrouve');

  return (
    <section aria-label="Dernier envoi" data-testid="recu-dernier-envoi"
      className="mx-4 mt-3 shrink-0 space-y-3 rounded-md border border-border bg-surface p-4 text-sm text-text">
      <div className="flex items-start gap-3">
        {enCours ? <Spinner taille="ligne" className="mt-1" />
          : inquietant ? <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-warning" />
            : <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-success" />}
        <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">
          <p className="font-semibold">{servis.length ? `Mail envoyé à ${servis.join(', ')}` : 'Mail envoyé en copie seulement'}</p>
          {refusees.length > 0 && (
            <p role="alert" className="text-warning">
              Refusé par le serveur : {refusees.join(', ')}. {refusees.length > 1 ? 'Ces personnes n’ont' : 'Cette personne n’a'} rien reçu.
              Vérifie l’adresse, et ne renvoie pas le mail aux autres.
            </p>
          )}
          <p className="text-text-muted">{envoi.objet}</p>
          <p role="status" className="mt-1">{phraseDuConstat(verification, enCours, compteImap)}</p>
        </div>
        <Button type="button" variant="ghost" size="icon" aria-label="Fermer le reçu de l’envoi"
          onClick={() => useEmailStore.setState({ dernierEnvoi: null })}>
          <X className="h-4 w-4" />
        </Button>
      </div>
      {!enCours && verification?.etat !== 'retrouve' && verification?.etat !== 'non_remis' && (
        <Button type="button" variant="secondary" size="sm" onClick={() => void verifier([])}>Vérifier de nouveau</Button>
      )}
      {message && !suivi && (
        <ChoixDeLaDate libelle="Me prévenir si je n’ai pas de réponse avant" disabled={operation}
          onChoisir={(cle) => void effectuer(async () => {
            const pose = await suivreReponse(message, cle);
            if (vivant.current) setSuivi(pose);
          })} />
      )}
      {suivi && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
          <p role="status">
            C’est noté : je regarde ta boîte {suivi.echeance_en_clair}. Sans réponse, je te préviens et je prépare une relance à relire.
          </p>
          <Button type="button" variant="ghost" size="sm" disabled={operation} onClick={() => void effectuer(async () => {
            await arreterSuivi(suivi.id);
            if (vivant.current) setSuivi(null);
          })}>Annuler le suivi</Button>
        </div>
      )}
      {erreur && <p role="alert" className="text-error">{erreur}</p>}
    </section>
  );
}
