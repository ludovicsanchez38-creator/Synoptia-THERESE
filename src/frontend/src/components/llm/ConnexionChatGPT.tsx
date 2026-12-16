import { useCallback, useLayoutEffect, useRef, useState } from 'react';
import { open } from '@tauri-apps/plugin-shell';
import { isTauri } from '../../lib/utils';
import { request } from '../../services/api/core';
import * as api from '../../services/api';
import { Button } from '../ui/Button';
import { DialogShell } from '../ui/DialogShell';
import { UtilisationChatGPT } from './UtilisationChatGPT';

const RACINE = '/api/config/chatgpt';
const BIENVENUE = 'therese.chatgpt.bienvenue';
type Compte = {
  id: string;
  nom: string;
  connecte: boolean;
  autorise: boolean;
  modeles: { id: string; nom: string }[];
};
type Retour = {
  etat: 'attente' | 'annule' | 'connecte' | 'inactif' | 'refuse' | 'erreur';
  message: string;
  compte?: string;
};

function annuler(id: string) {
  return request(RACINE + '/connexion/' + id, { method: 'DELETE' }).catch(() => undefined);
}

export function ConnexionChatGPT({ actif, onChoix }: {
  actif: boolean;
  onChoix: (config: api.LLMConfig) => void;
}) {
  const [comptes, setComptes] = useState<Compte[]>([]);
  const [choix, setChoix] = useState('');
  const [modele, setModele] = useState('');
  const [message, setMessage] = useState('');
  const [attente, setAttente] = useState(false);
  const [occupe, setOccupe] = useState(false);
  const [bienvenue, setBienvenue] = useState(false);
  const numero = useRef(0);
  const enCours = useRef('');
  const compte = comptes.find((c) => c.id === choix);

  const selectionner = useCallback((c?: Compte, modeleActif?: string) => {
    setChoix(c?.id ?? '');
    setModele(c?.modeles.find((m) => m.id === modeleActif)?.id ?? c?.modeles[0]?.id ?? '');
  }, []);

  const charger = useCallback(async (tour: number, id?: string, selection?: string) => {
    const liste = await request<{ comptes: Compte[] }>(RACINE);
    if (tour !== numero.current) return false;
    setComptes(liste.comptes);
    selectionner(liste.comptes.find((c) => c.id === id) ?? liste.comptes[0], selection);
    return liste.comptes.length > 0;
  }, [selectionner]);

  const abandonner = useCallback(() => {
    ++numero.current;
    if (enCours.current) void annuler(enCours.current);
    enCours.current = '';
  }, []);

  useLayoutEffect(() => {
    const tour = ++numero.current;
    setAttente(false);
    setOccupe(false);
    if (actif) {
      void api.getLLMConfig().then((config) => charger(tour, config.compte_chatgpt ?? undefined, config.model))
        .catch(() => setMessage('Impossible de relire ton compte ChatGPT. Réessaie.'));
    }
    return abandonner;
  }, [actif, charger, abandonner]);

  function interrompre() {
    abandonner();
    setAttente(false);
    setOccupe(false);
    setMessage('Connexion annulée. Ton choix de service reste inchangé.');
  }

  async function connecter(id?: string, ajouter = false) {
    const tour = ++numero.current;
    setMessage('');
    setOccupe(true);
    try {
      if (!id && !ajouter && await charger(tour)) {
        setMessage('Choisis ton compte ou ajoute un autre compte.');
        return;
      }
      if (tour !== numero.current) return;
      const debut = await request<{ id: string; url: string }>(RACINE + '/connexion', {
        method: 'POST', body: JSON.stringify({ compte: id ?? null }),
      });
      if (tour !== numero.current) {
        void annuler(debut.id);
        return;
      }
      enCours.current = debut.id;
      setAttente(true);
      const adresse = new URL(debut.url);
      if (adresse.origin !== 'https://auth.openai.com' || adresse.pathname !== '/api/accounts/authorize') {
        throw new Error();
      }
      if (isTauri()) await open(debut.url);
      else window.open(debut.url, '_blank', 'noopener,noreferrer');
      while (tour === numero.current) {
        const resultat = await request<Retour>(RACINE + '/connexion/' + debut.id);
        if (tour !== numero.current) return;
        if (resultat.etat !== 'attente') {
          enCours.current = '';
          setMessage(resultat.message);
          if (resultat.compte) {
            await charger(tour, resultat.compte);
            window.dispatchEvent(new Event('therese:llm-config-changed'));
          }
          if (tour === numero.current && resultat.etat === 'connecte') {
            try { setBienvenue(!localStorage.getItem(BIENVENUE)); }
            catch { setBienvenue(true); }
          }
          return;
        }
        await new Promise((suite) => window.setTimeout(suite, 800));
      }
    } catch {
      if (tour === numero.current) {
        if (enCours.current) void annuler(enCours.current);
        enCours.current = '';
        setMessage('La connexion n’a pas abouti. Vérifie ton navigateur et réessaie.');
      }
    } finally {
      if (tour === numero.current) {
        setAttente(false);
        setOccupe(false);
      }
    }
  }

  async function deconnecter() {
    const tour = ++numero.current;
    setOccupe(true);
    try {
      const resultat = await request<{ revoque: boolean }>(RACINE + '/deconnexion', {
        method: 'POST', body: JSON.stringify({ compte: choix }),
      });
      window.dispatchEvent(new Event('therese:llm-config-changed'));
      await charger(tour, choix);
      setMessage(resultat.revoque ? 'Compte déconnecté. Tes conversations restent sur ce poste.'
        : 'Compte déconnecté ici. Vérifie aussi les accès dans ChatGPT, la révocation n’a pas pu être confirmée.');
    } catch {
      setMessage('La déconnexion n’a pas abouti. Réessaie.');
    } finally {
      setOccupe(false);
    }
  }

  async function activer() {
    setOccupe(true);
    try {
      const config = await api.setLLMConfig('chatgpt', modele, undefined, undefined, choix);
      window.dispatchEvent(new Event('therese:llm-config-changed'));
      setMessage('Forfait ChatGPT choisi pour la conversation.');
      onChoix(config);
    } catch {
      setMessage('Impossible d’activer ce modèle. Reconnecte le compte ChatGPT et réessaie.');
    } finally {
      setOccupe(false);
    }
  }

  function fermer() {
    try { localStorage.setItem(BIENVENUE, '1'); } catch { /* Stockage local indisponible. */ }
    setBienvenue(false);
  }

  return (
    <section aria-label="Forfait ChatGPT" className="mb-4 space-y-3 rounded-md border border-border bg-surface p-4 text-sm text-text">
      {actif
        ? <h3 className="font-semibold">Forfait ChatGPT · Aperçu · Service choisi</h3>
        : <p className="font-semibold">Forfait ChatGPT · Aperçu</p>}
      <p>OpenAI cite Go, Plus, Pro et Business pour les applications compatibles. À la connexion, OpenAI vérifie si ton compte et ton espace de travail permettent cet usage dans THÉRÈSE.</p>
      <p className="text-text-muted">THÉRÈSE est gratuite. Les réponses utilisent ton forfait ou tes crédits ChatGPT. Conversation texte uniquement, sans outils ni Board. <UtilisationChatGPT /></p>
      {comptes.length > 0 && (
        <label className="block">Compte ChatGPT
          <select className="mt-1 block w-full rounded-sm border border-bordure-champ bg-bg p-2" value={choix} disabled={occupe}
            onChange={(e) => { selectionner(comptes.find((c) => c.id === e.target.value)); setMessage(''); }}>
            {comptes.map((c) => <option key={c.id} value={c.id}>{c.nom} · {!c.connecte ? 'À reconnecter' : c.autorise ? 'Connecté' : 'Forfait désactivé'}</option>)}
          </select>
        </label>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" data-oai-siwc-button="" disabled={occupe} onClick={() => void connecter(compte?.id)}
          className="rounded-full bg-text px-5 py-3 font-medium text-ink-on-fill ring-1 ring-border disabled:opacity-60">
          Continue with ChatGPT
        </button>
        {compte && <Button variant="ghost" size="sm" disabled={occupe} onClick={() => void connecter(undefined, true)}>Ajouter un compte</Button>}
        {compte?.connecte && <Button variant="ghost" size="sm" disabled={occupe} onClick={() => void deconnecter()}>Déconnecter ce compte</Button>}
      </div>
      {attente && <div>
        <p role="status">Termine la connexion dans ton navigateur, puis reviens ici.</p>
        <Button variant="secondary" size="sm" onClick={interrompre}>Annuler la connexion</Button>
      </div>}
      {message && <p role="status">{message}</p>}
      {compte?.connecte && compte.autorise && <>
        <label className="block">Modèle du forfait
          <select className="mt-1 block w-full rounded-sm border border-bordure-champ bg-bg p-2" value={modele} disabled={occupe}
            onChange={(event) => setModele(event.target.value)}>
            {compte.modeles.map((m) => <option key={m.id} value={m.id}>{m.nom}</option>)}
          </select>
        </label>
        <Button variant="primary" disabled={!modele || occupe} onClick={() => void activer()}>Utiliser ce forfait pour le chat</Button>
      </>}
      <DialogShell open={bienvenue} onClose={fermer} ariaLabel="Bienvenue avec ChatGPT"
        className="mx-4 max-w-md space-y-4 rounded-md bg-surface p-5 text-text">
        <h3 className="text-lg font-semibold">Ton compte est connecté</h3>
        <p>Si tu choisis ce service, les réponses du chat utiliseront ton forfait ChatGPT ou tes crédits. Tu peux suivre ta consommation dans les réglages de ChatGPT.</p>
        <UtilisationChatGPT />
        <div><Button variant="primary" onClick={fermer}>J’ai compris</Button></div>
      </DialogShell>
    </section>
  );
}
