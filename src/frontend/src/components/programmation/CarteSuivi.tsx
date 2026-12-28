import { useEffect, useState } from 'react';
import { arreterSuivi, lireDerniersEnvois, listerSuivis, suivreReponse, type DerniersEnvois, type EnvoiRetrouve, type SuiviReponse } from '../../services/api/suiviReponses';
import { demanderLaConnexionEmail } from '../../lib/demandeDeConnexionEmail';
import { jourEnClair } from '../../lib/datesDeSuivi';
import { envoiVise } from '../../lib/envoiVise';
import { gesteBloqueEnDemo } from '../../lib/gesteEnDemo';
import { useNavigationStore } from '../../stores/navigationStore';
import { useChatStore, type CarteLocale } from '../../stores/chatStore';
import { ChoixDeLaDate } from '../email/ChoixDeLaDate';
import { ListeDesEnvois } from '../email/SuivisDesReponses';
import { Button } from '../ui/Button';

export function CarteSuivi({ carte }: { carte: CarteLocale }) {
  const [recents, setRecents] = useState<DerniersEnvois | null>(null);
  const [choix, setChoix] = useState<EnvoiRetrouve | null>(null);
  const [suivi, setSuivi] = useState<SuiviReponse | null>(null);
  const [fin, setFin] = useState('');
  const [liste, setListe] = useState(false);
  const [autreDate, setAutreDate] = useState(false);
  const [operation, setOperation] = useState(false);
  const [erreur, setErreur] = useState('');

  useEffect(() => {
    const lecture = new AbortController();
    if (carte.suivi_id) {
      // Un envoi plus récent peut viser la même personne. Seul l’identifiant
      // enregistré au clic permet de reconnaître le suivi d’origine.
      listerSuivis(lecture.signal).then((suivis) => {
        if (lecture.signal.aborted) return;
        const trouve = suivis.find(s => s.id === carte.suivi_id);
        if (trouve?.statut === 'pending') setSuivi(trouve);
        else setFin(trouve ? 'Suivi terminé. Tu peux le consulter dans Mail, « En attente ».' : 'Ce suivi n’est plus en cours.');
      }).catch(() => {
        if (!lecture.signal.aborted) setErreur('Impossible de vérifier le suivi. Ouvre Mail, « En attente ».');
      });
      return () => lecture.abort();
    }
    lireDerniersEnvois(lecture.signal).then((lus) => {
      if (lecture.signal.aborted) return;
      setRecents(lus);
      setChoix(envoiVise(lus.envois, carte.destinataire));
    }).catch(() => {
      if (!lecture.signal.aborted) setErreur('Je n’ai pas pu lire tes messages envoyés. Tu retrouves ce suivi dans Mail, « En attente ».');
    });
    return () => lecture.abort();
  }, [carte.destinataire, carte.suivi_id]);

  async function effectuer(geste: () => Promise<void>) {
    if (operation || gesteBloqueEnDemo()) return;
    setOperation(true);
    setErreur('');
    try { await geste(); } catch (cause) { setErreur(cause instanceof Error ? cause.message : 'L’opération a échoué.'); } finally { setOperation(false); }
  }
  const suivre = (envoi: EnvoiRetrouve, cle: string) => effectuer(async () => {
    const cree = await suivreReponse(envoi, cle, carte.message_id);
    setSuivi(cree);
    if (!carte.message_id) return;
    const chat = useChatStore.getState();
    for (const fil of chat.conversations) {
      const bulle = fil.messages.find(m => m.carteLocale?.message_id === carte.message_id);
      if (bulle) {
        chat.updateMessage(bulle.id, bulle.content, { carteLocale: { ...carte, suivi_id: cree.id } });
        break;
      }
    }
  });

  if (erreur && !recents) return <p role="alert" className="text-sm text-error">{erreur}</p>;
  if (fin) return <p role="status" className="text-sm text-text">{fin}</p>;
  if (suivi) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-text">
        <p role="status">
          C’est noté : je regarde ta boîte {suivi.echeance_en_clair} pour « {suivi.objet} », envoyé à {suivi.destinataires.join(', ')}.
          Sans réponse, je te préviens et je prépare une relance à relire.
        </p>
        <Button type="button" size="sm" variant="ghost" disabled={operation} onClick={() => void effectuer(async () => {
          await arreterSuivi(suivi.id);
          setFin('Suivi arrêté.');
          setSuivi(null);
        })}>Annuler le suivi</Button>
        {erreur && <p role="alert" className="text-error">{erreur}</p>}
      </div>
    );
  }
  if (carte.suivi_id) return <p role="status" className="text-sm text-text-muted">Vérification du suivi…</p>;
  if (!recents) return <p role="status" className="text-sm text-text-muted">Lecture de tes messages envoyés…</p>;
  if (!recents.branche) {
    return (
      <div className="space-y-2 text-sm text-text">
        <p>Pour surveiller une réponse, il me faut ta boîte mail.</p>
        <Button type="button" size="sm" onClick={() => { demanderLaConnexionEmail('choix'); useNavigationStore.getState().setView('email'); }}>
          Brancher mes mails
        </Button>
      </div>
    );
  }
  if (liste || !choix) {
    return (
      <div className="space-y-2">
        {!choix && carte.destinataire && recents.envois.length > 0 && (
          <p className="text-sm text-text">Je n’ai pas trouvé de mail envoyé à {carte.destinataire} parmi les derniers.</p>
        )}
        <ListeDesEnvois recents={recents} onChoisir={(envoi) => { setChoix(envoi); setListe(false); }} />
      </div>
    );
  }
  return (
    <div className="space-y-3 text-sm text-text">
      <p className="[overflow-wrap:anywhere]">
        <strong>{choix.objet}</strong><br />
        <span className="text-text-muted">envoyé à {choix.destinataires.join(', ')}{choix.quand ? `, ${choix.quand}` : ''}</span>
      </p>
      {carte.echeance && !autreDate ? (
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" disabled={operation} onClick={() => void suivre(choix, carte.echeance ?? '')}>
            Me prévenir sans réponse {jourEnClair(carte.echeance)}
          </Button>
          <Button type="button" size="sm" variant="ghost" disabled={operation} onClick={() => setAutreDate(true)}>Autre date</Button>
          <Button type="button" size="sm" variant="ghost" disabled={operation} onClick={() => setListe(true)}>Un autre mail</Button>
        </div>
      ) : (
        <>
          <ChoixDeLaDate libelle="Me prévenir si je n’ai pas de réponse avant" disabled={operation} onChoisir={(cle) => void suivre(choix, cle)} />
          <Button type="button" size="sm" variant="ghost" disabled={operation} onClick={() => setListe(true)}>Un autre mail</Button>
        </>
      )}
      {erreur && <p role="alert" className="text-error">{erreur}</p>}
    </div>
  );
}
