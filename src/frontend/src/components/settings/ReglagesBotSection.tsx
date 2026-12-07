import { useEffect, useRef, useState, type FormEvent } from 'react';
import { grantCloudConsent } from '../../lib/consent';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import { setApiKey } from '../../services/api/config';
import { request, viderLesAccords } from '../../services/api/core';
import {
  EVENEMENT_MOTEUR_IMAGES, REGLAGES_BOT, type ChoixBot, type DecisionReglage, type DemandeBot, type EtatReglagesBot,
} from '../../services/api/reglagesBot';
import { Button } from '../ui/Button';

const cleImages: Readonly<Record<string, string>> = {
  'gpt-image-2': 'openai_image', 'nanobanan-pro': 'gemini_image', 'fal-flux-pro': 'fal',
};
const libellesFamille = { chat: 'Modèle du chat', images: 'Moteur du Studio Images' };
const nombre = new Intl.NumberFormat('fr-FR');

function libelleChoix(choix: { fournisseur?: string; modele?: string }) {
  if (!choix.fournisseur) return 'Choix automatique';
  if (choix.fournisseur === 'autre') return 'Fournisseur configuré dans THÉRÈSE';
  return choix.modele ?? libelleDuFournisseur(choix.fournisseur);
}

function annoncerChangementReglage(famille: ChoixBot['famille']) {
  window.dispatchEvent(new Event(famille === 'chat' ? 'therese:llm-config-changed' : EVENEMENT_MOTEUR_IMAGES));
}

export function ReglagesBotSection({ ouvrir = false }: { ouvrir?: boolean }) {
  const [ouvert, setOuvert] = useState(ouvrir);
  const bouton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!ouvrir) return;
    setOuvert(true);
    bouton.current?.scrollIntoView?.({ block: 'center' });
    bouton.current?.focus();
  }, [ouvrir]);

  return (
    <section aria-labelledby="titre-reglages-bot" className="space-y-3 rounded-md border border-border/50 p-4">
      <h4 id="titre-reglages-bot" className="text-sm font-semibold text-text">Réglages par Hermes</h4>
      <p className="text-sm text-text-muted">
        Tu relis les nouveaux choix de modèle et d’images. Hermes peut reprendre les choix que tu lui délègues.
      </p>
      <Button ref={bouton} type="button" variant="ghost" size="sm" aria-expanded={ouvert}
        onClick={() => setOuvert(!ouvert)}>
        Gérer les réglages par Hermes
      </Button>
      {ouvert && <PanneauReglages />}
    </section>
  );
}

function PanneauReglages() {
  const [etat, setEtat] = useState<EtatReglagesBot | null>(null);
  const [jeton, setJeton] = useState<string | null>(null);
  const [operation, setOperation] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  useEffect(() => {
    const controle = new AbortController();
    request<EtatReglagesBot>(REGLAGES_BOT, { signal: controle.signal })
      .then((valeur) => { if (!controle.signal.aborted) setEtat(valeur); })
      .catch(() => { if (!controle.signal.aborted) setErreur('Les réglages par Hermes sont indisponibles.'); });
    return () => controle.abort();
  }, []);

  async function actualiser() {
    setEtat(await request<EtatReglagesBot>(REGLAGES_BOT));
  }

  async function executer(commande: () => Promise<void>) {
    setOperation(true);
    setErreur(null);
    try {
      await commande();
      await actualiser();
    } catch (cause) {
      setErreur(cause instanceof Error ? cause.message : 'Le réglage n’a pas pu être enregistré.');
    } finally {
      setOperation(false);
    }
  }

  function arbitrer(demande: DemandeBot, decision: DecisionReglage) {
    return executer(async () => {
      await request(REGLAGES_BOT + '/demandes/' + demande.id, {
        method: 'POST', body: JSON.stringify({ decision }),
      });
      if (decision !== 'refuser') annoncerChangementReglage(demande.apres.famille);
    });
  }

  return (
    <div className="space-y-4 text-sm">
      {erreur && <p role="alert" className="text-error">{erreur}</p>}
      {etat?.actif === false && (
        <Button size="sm" disabled={operation} type="button" onClick={() => void executer(async () => {
          const acces = await request<{ jeton: string }>(REGLAGES_BOT, { method: 'POST' });
          setJeton(acces.jeton);
        })}>Appairer Hermes pour les réglages</Button>
      )}
      {etat?.actif && (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" disabled={operation} type="button"
            onClick={() => void executer(async () => {})}>Actualiser les demandes</Button>
          <Button size="sm" variant="secondary" disabled={operation} type="button"
            onClick={() => void executer(async () => {
              await request(REGLAGES_BOT, { method: 'DELETE' });
              setJeton(null);
            })}>Révoquer l’accès aux réglages</Button>
        </div>
      )}
      {jeton && (
        <div className="space-y-2">
          <label htmlFor="jeton-reglages-hermes" className="block font-medium">Jeton de réglages affiché une seule fois</label>
          <input id="jeton-reglages-hermes" value={jeton} readOnly spellCheck={false}
            className="w-full rounded-md border border-border bg-bg p-2 font-mono" />
          <Button size="sm" variant="ghost" type="button" onClick={() => setJeton(null)}>Masquer le jeton de réglages</Button>
        </div>
      )}
      {etat?.actif && etat.demandes.length === 0 && <p>Aucune demande en attente.</p>}
      {etat?.demandes.map((demande) => (
        <Apercu key={demande.id} demande={demande} operation={operation}
          arbitrer={(decision) => void arbitrer(demande, decision)}
          enregistrerCle={(cle) => executer(() => setApiKey(
            demande.apres.famille === 'chat' ? demande.apres.fournisseur : cleImages[demande.apres.fournisseur], cle,
          ))}
          donnerAccord={() => void executer(async () => {
            const chat = demande.apres.famille === 'chat';
            grantCloudConsent(chat ? 'llm' : 'images', demande.apres.fournisseur,
              chat ? ['messages', 'contexte utile'] : ['description du visuel', 'format', 'qualité']);
            await viderLesAccords();
          })} />
      ))}
      {!!etat?.choix_autorises.length && (
        <div className="space-y-1">
          <h5 className="font-semibold">Choix délégués</h5>
          <ul className="list-inside list-disc">
            {etat.choix_autorises.map((choix) => (
              <li key={JSON.stringify(choix)}>{libellesFamille[choix.famille]} · {libelleChoix(choix)}</li>
            ))}
          </ul>
        </div>
      )}
      {!!etat?.journal.length && (
        <div className="space-y-2">
          <h5 className="font-semibold">Derniers changements</h5>
          <ul className="space-y-2">
            {etat.journal.map((trace) => (
              <li key={trace.id} className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  <time dateTime={trace.le}>{new Date(trace.le).toLocaleString('fr-FR')}</time>
                  {' · '}{trace.agent}{' · '}{libellesFamille[trace.famille]}{' · '}
                  {libelleChoix(trace.avant)} → {libelleChoix(trace.apres)}
                  {trace.issue === 'annule' && ' (retour arrière)'}
                </span>
                {trace.annulation_possible && (
                  <Button size="sm" variant="secondary" disabled={operation} type="button"
                    onClick={() => void executer(async () => {
                      await request(REGLAGES_BOT + '/journal/' + trace.id + '/annuler', { method: 'POST' });
                      annoncerChangementReglage(trace.famille);
                    })}>Annuler ce changement</Button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function Apercu({
  demande, operation, arbitrer, enregistrerCle, donnerAccord,
}: {
  demande: DemandeBot;
  operation: boolean;
  arbitrer: (decision: DecisionReglage) => void;
  enregistrerCle: (cle: string) => Promise<void>;
  donnerAccord: () => void;
}) {
  const [cle, setCle] = useState('');
  const { apres, avant, plafonds } = demande;
  const fournisseur = libelleDuFournisseur(apres.fournisseur);
  const chat = apres.famille === 'chat';
  const donnees = chat ? 'les messages et le contexte utile du chat' : 'la description, le format et la qualité du visuel';
  const peutAppliquer = demande.conditions_valides && demande.accord_cloud && demande.cle_disponible && !operation;

  function saisirCle(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    const valeur = cle.trim();
    if (!valeur || operation) return;
    setCle('');
    void enregistrerCle(valeur);
  }

  return (
    <article className="space-y-3 rounded-md border border-border bg-bg/60 p-3">
      <h5 className="font-semibold">{libellesFamille[apres.famille]} demandé par {demande.agent}</h5>
      <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[auto_1fr]">
        <dt className="text-text-muted">Avant</dt><dd>{libelleChoix(avant)}</dd>
        <dt className="text-text-muted">Après</dt><dd>{libelleChoix(apres)}</dd>
        <dt className="text-text-muted">Destination</dt><dd>{fournisseur} recevra {donnees} lors de l’utilisation.</dd>
      </dl>
      {plafonds && (
        <p className="text-text-muted">
          Plafonds du chat{' '}
          {nombre.format(plafonds.max_input_tokens)} jetons en entrée et {nombre.format(plafonds.max_output_tokens)} en sortie
          par message, {nombre.format(plafonds.daily_input_limit)} et {nombre.format(plafonds.daily_output_limit)} par jour,{' '}
          {typeof plafonds.daily_budget_usd === 'number' && <>plafond de {nombre.format(plafonds.daily_budget_usd)} USD par jour, </>}
          budget de {nombre.format(plafonds.monthly_budget_eur)} USD par mois.
        </p>
      )}
      {!demande.conditions_valides && (
        <p role="status">Les réglages ont changé. Demande à Hermes de refaire sa proposition.</p>
      )}
      {demande.conditions_valides && !demande.cle_disponible && (
        <form className="space-y-2" onSubmit={saisirCle}>
          <label className="block font-medium" htmlFor={demande.id + '-cle'}>Clé API {fournisseur}</label>
          <input id={demande.id + '-cle'} autoComplete="new-password" spellCheck={false} type="password"
            className="w-full rounded-md border border-border bg-bg p-2" maxLength={1024}
            value={cle} disabled={operation} onChange={(evenement) => setCle(evenement.currentTarget.value)} />
          <Button type="submit" size="sm" variant="secondary" disabled={operation || !cle.trim()}>
            Enregistrer la clé dans THÉRÈSE
          </Button>
        </form>
      )}
      {demande.conditions_valides && demande.cle_disponible && !demande.accord_cloud && (
        <Button type="button" size="sm" variant="secondary" disabled={operation} onClick={donnerAccord}>
          Autoriser cet envoi cloud
        </Button>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="secondary" disabled={operation}
          onClick={() => arbitrer('refuser')}>Refuser</Button>
        <Button type="button" size="sm" variant="secondary" disabled={!peutAppliquer}
          onClick={() => arbitrer('appliquer')}>Appliquer une fois</Button>
        <Button type="button" size="sm" disabled={!peutAppliquer}
          onClick={() => arbitrer('autoriser')}>Autoriser ce choix pour Hermes</Button>
      </div>
    </article>
  );
}
