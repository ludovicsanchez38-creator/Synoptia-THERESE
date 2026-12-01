import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { ApiError } from '../../services/api/core';
import {
  annulerEcritureOdoo, chercherClientsOdoo, confirmerEcritureOdoo, consulterClientOdoo, preparerEcritureOdoo,
  type ApercuOdoo, type ClientOdoo, type DestinationOdoo, type FicheClientOdoo, type NatureEcritureOdoo,
} from '../../services/api/odoo';
import { Alerte } from '../ui/Alerte';
import { Button } from '../ui/Button';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { Textarea } from '../ui/Textarea';

const natures: { value: NatureEcritureOdoo; label: string }[] = [
  { value: 'note', label: 'Note interne' },
  { value: 'opportunite', label: 'Opportunité' },
];

const messagesAttente = {
  recherche: 'Recherche des clients dans Odoo…',
  consultation: 'Lecture de la fiche dans Odoo…',
  apercu: 'Vérification de la fiche dans Odoo…',
  annulation: 'Annulation de l’aperçu…',
  envoi: 'Écriture dans Odoo…',
};

type Phase = keyof typeof messagesAttente;

export function PontOdoo() {
  const id = useId();
  const titreApercu = useRef<HTMLHeadingElement>(null);
  const titreFiche = useRef<HTMLHeadingElement>(null);
  const statut = useRef<HTMLDivElement>(null);
  const origineRecherche = useRef<HTMLElement | null>(null);
  const occupe = useRef(false);
  const [destination, setDestination] = useState<DestinationOdoo>({ serveur: '', base: '' });
  const [cle, setCle] = useState('');
  const [recherche, setRecherche] = useState('');
  const [clients, setClients] = useState<ClientOdoo[] | null>(null);
  const [client, setClient] = useState<ClientOdoo | null>(null);
  const [fiche, setFiche] = useState<FicheClientOdoo | null>(null);
  const [nature, setNature] = useState<NatureEcritureOdoo>('note');
  const [texte, setTexte] = useState('');
  const [apercu, setApercu] = useState<ApercuOdoo | null>(null);
  const [phase, setPhase] = useState<Phase | null>(null);
  const [erreur, setErreur] = useState('');
  const [resultat, setResultat] = useState('');

  useEffect(() => {
    if (apercu) titreApercu.current?.focus();
  }, [apercu]);

  useEffect(() => {
    if (fiche) titreFiche.current?.focus();
  }, [fiche]);

  useEffect(() => {
    if (!resultat && !erreur) return;
    // L’alerte de recherche se lit sans reprendre le focus déplacé au clavier.
    if (erreur && origineRecherche.current && document.activeElement !== document.body) return;
    statut.current?.focus();
  }, [resultat, erreur]);

  useEffect(() => {
    if (phase) return;
    const origine = origineRecherche.current;
    origineRecherche.current = null;
    // Le fieldset désactivé peut renvoyer le focus au body pendant la requête.
    if (clients && document.activeElement === document.body) origine?.focus();
  }, [clients, phase]);

  const effacerRecherche = () => {
    setClients(null);
    setClient(null);
    setFiche(null);
    setErreur('');
    setResultat('');
  };

  const executer = async (action: Phase, travail: () => Promise<void>) => {
    if (occupe.current) return;
    occupe.current = true;
    setPhase(action);
    setErreur('');
    setResultat('');
    try {
      await travail();
    } catch (e) {
      if (action === 'envoi' && (!(e instanceof ApiError) || e.status === 0 || e.status >= 500)) {
        const message = e instanceof ApiError && e.status === 502 ? e.message
          : 'Le résultat de l’écriture est incertain. Vérifie dans Odoo avant de recommencer.';
        setErreur(message);
      } else {
        setErreur(e instanceof ApiError ? e.message : 'La demande Odoo a échoué. Vérifie ta connexion.');
      }
    } finally {
      occupe.current = false;
      setPhase(null);
    }
  };

  const rechercher = (event: FormEvent) => {
    event.preventDefault();
    const formulaire = event.currentTarget;
    void executer('recherche', async () => {
      const actif = document.activeElement;
      origineRecherche.current = actif instanceof HTMLElement && formulaire.contains(actif) ? actif : null;
      setClient(null);
      setClients(null);
      setFiche(null);
      setClients(await chercherClientsOdoo(destination, cle, recherche));
    });
  };

  const consulter = () => {
    if (!client) return;
    void executer('consultation', async () => {
      setFiche(null);
      setFiche(await consulterClientOdoo(destination, cle, client.id));
    });
  };

  const preparer = (event: FormEvent) => {
    event.preventDefault();
    if (!client || apercu) return;
    void executer('apercu', async () => {
      setApercu(await preparerEcritureOdoo(destination, cle, client.id, nature, texte));
    });
  };

  const confirmer = () => {
    if (!apercu) return;
    void executer('envoi', async () => {
      try {
        const { id: identifiant } = await confirmerEcritureOdoo(cle, apercu.jeton);
        setResultat(apercu.nature === 'note'
          ? `Note enregistrée dans Odoo (n°${identifiant}).`
          : `Opportunité créée dans Odoo (n°${identifiant}).`);
        setTexte('');
      } finally {
        setApercu(null);
      }
    });
  };

  const annuler = () => {
    if (!apercu) return;
    void executer('annulation', async () => {
      setApercu(null);
      await annulerEcritureOdoo(cle, apercu.jeton);
      setResultat('Envoi annulé.');
    });
  };

  const coordonnees = fiche ?? client;
  const details = fiche ? [
    { libelle: 'Entreprise', valeur: fiche.commercial_company_name },
    { libelle: 'Fonction', valeur: fiche.function },
    { libelle: 'Référence client', valeur: fiche.ref },
    { libelle: 'Adresse postale', valeur: fiche.contact_address },
  ].filter(champ => champ.valeur?.trim()) : [];

  return (
    <div className="max-w-3xl space-y-4">
      <p className="text-sm text-text-muted">
        Odoo 19 avec accès à l’API externe. La clé reste en mémoire tant que le pont est ouvert.
      </p>
      <div ref={statut} tabIndex={-1}>
        {erreur && <Alerte>{erreur}</Alerte>}
        <div aria-live="polite" aria-atomic="true" className="text-sm text-text">
          {phase ? messagesAttente[phase] : resultat}
        </div>
      </div>
      <div hidden={!!apercu} className="space-y-4">
        <form onSubmit={rechercher}>
          <fieldset disabled={!!phase} className="min-w-0 space-y-3">
            <div className="grid gap-3 md:grid-cols-2">
              <FormField label="Adresse du serveur Odoo" htmlFor={`${id}-serveur`} required>
                <Input id={`${id}-serveur`} type="url" required maxLength={400}
                  placeholder="https://entreprise.odoo.com" value={destination.serveur}
                  onChange={event => {
                    setDestination({ ...destination, serveur: event.target.value });
                    effacerRecherche();
                  }} />
              </FormField>
              <FormField label="Base Odoo" htmlFor={`${id}-base`}>
                <Input id={`${id}-base`} maxLength={128} placeholder="Facultatif si déduite de l’adresse"
                  value={destination.base} onChange={event => {
                    setDestination({ ...destination, base: event.target.value });
                    effacerRecherche();
                  }} />
              </FormField>
              <FormField label="Clé API Odoo" htmlFor={`${id}-cle`} required>
                <Input id={`${id}-cle`} type="password" autoComplete="off" required maxLength={256}
                  value={cle} onChange={event => {
                    setCle(event.target.value);
                    effacerRecherche();
                  }} />
              </FormField>
              <FormField label="Nom ou adresse e-mail du client" htmlFor={`${id}-recherche`} required>
                <Input id={`${id}-recherche`} required minLength={2} maxLength={120} value={recherche}
                  onChange={event => setRecherche(event.target.value)} />
              </FormField>
            </div>
            <Button type="submit" variant="secondary" disabled={recherche.trim().length < 2}>
              Rechercher dans Odoo
            </Button>
          </fieldset>
        </form>

        {clients?.length === 0 && <p className="text-sm text-text-muted">Aucun client trouvé dans Odoo.</p>}
        {!!clients?.length && (
          <fieldset disabled={!!phase} className="min-w-0">
            <legend className="mb-2 text-sm font-semibold">Choisir une fiche client</legend>
            {clients.length === 20 && <p className="mb-2 text-sm text-text-muted">20 résultats affichés. Affine ta recherche si besoin.</p>}
            <ul className="max-h-44 space-y-1 overflow-y-auto">
              {clients.map(resultatClient => (
                <li key={resultatClient.id}>
                  <Button type="button" variant={client?.id === resultatClient.id ? 'primary' : 'secondary'}
                    className="h-auto min-h-9 w-full justify-start py-1.5 text-left [overflow-wrap:anywhere]"
                    aria-pressed={client?.id === resultatClient.id} onClick={() => {
                      setClient(resultatClient);
                      setFiche(null);
                      setResultat('');
                      setErreur('');
                    }}>
                    {resultatClient.name} (n°{resultatClient.id}){resultatClient.email && ` · ${resultatClient.email}`}
                  </Button>
                </li>
              ))}
            </ul>
          </fieldset>
        )}

        {coordonnees && !apercu && (
          <div className="space-y-3 rounded-md border border-border p-3 [overflow-wrap:anywhere]">
            <Button type="button" variant="secondary" disabled={!!phase} onClick={consulter}>
              Consulter la fiche Odoo
            </Button>
            <section aria-labelledby={`${id}-fiche`} className="space-y-2">
              <h3 id={`${id}-fiche`} ref={titreFiche} tabIndex={fiche ? -1 : undefined} className="font-semibold">
                {fiche ? 'Fiche Odoo en lecture seule' : `${coordonnees.name} (n°${coordonnees.id})`}
              </h3>
              {fiche && <p className="text-sm">{fiche.name} (n°{fiche.id})</p>}
              <dl className="grid gap-2 text-sm sm:grid-cols-2">
                <div><dt className="text-text-muted">Adresse e-mail</dt><dd>{coordonnees.email || 'Non renseignée'}</dd></div>
                <div><dt className="text-text-muted">Téléphone</dt><dd>{coordonnees.phone || 'Non renseigné'}</dd></div>
                {details.map(({ libelle, valeur }) => (
                  <div key={libelle}>
                    <dt className="text-text-muted">{libelle}</dt>
                    <dd className="whitespace-pre-line">{valeur}</dd>
                  </div>
                ))}
              </dl>
            </section>
            <form onSubmit={preparer} className="border-t border-border pt-3">
              <fieldset disabled={!!phase} className="min-w-0 space-y-3">
                <FormField htmlFor={`${id}-nature`} label="Écriture à préparer">
                  <Select id={`${id}-nature`} options={natures} value={nature} onChange={event => {
                    setNature(event.target.value === 'note' ? 'note' : 'opportunite');
                    setTexte('');
                    setResultat('');
                  }} />
                </FormField>
                {nature === 'note' ? (
                  <FormField htmlFor={`${id}-texte`} label="Texte de la note" required>
                    <Textarea id={`${id}-texte`} required maxLength={12000} rows={3}
                      value={texte} onChange={event => setTexte(event.target.value)} />
                  </FormField>
                ) : (
                  <FormField htmlFor={`${id}-texte`} label="Titre de l’opportunité" required>
                    <Input id={`${id}-texte`} required maxLength={200}
                      value={texte} onChange={event => setTexte(event.target.value)} />
                  </FormField>
                )}
                <Button type="submit" disabled={!texte.trim()}>Relire avant envoi</Button>
              </fieldset>
            </form>
          </div>
        )}
      </div>

      {apercu && (
        <section aria-labelledby={`${id}-confirmer`}
          className="space-y-3 rounded-md border border-border bg-surface p-3 [overflow-wrap:anywhere]">
          <h3 id={`${id}-confirmer`} ref={titreApercu} tabIndex={-1} className="font-semibold">
            Confirmer l’écriture dans Odoo
          </h3>
          <dl className="grid gap-2 text-sm sm:grid-cols-2">
            <div><dt className="text-text-muted">Serveur</dt><dd>{apercu.serveur}</dd></div>
            <div><dt className="text-text-muted">Base</dt><dd>{apercu.base || 'Déduite de l’adresse'}</dd></div>
            <div><dt className="text-text-muted">Client</dt><dd>{apercu.client.name} (n°{apercu.client.id})</dd></div>
            <div><dt className="text-text-muted">Écriture</dt><dd>{apercu.nature === 'note' ? 'Note interne' : 'Opportunité'}</dd></div>
          </dl>
          <p className="whitespace-pre-wrap text-sm">{apercu.texte}</p>
          {apercu.nature === 'note' && (
            <p className="text-sm text-text-muted">Odoo peut notifier les abonnés internes de la fiche.</p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button type="button" onClick={confirmer} disabled={!!phase}>Confirmer l’envoi à Odoo</Button>
            <Button type="button" variant="secondary" onClick={annuler} disabled={!!phase}>Annuler l’envoi</Button>
          </div>
        </section>
      )}
    </div>
  );
}
