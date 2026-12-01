import { useState, type FormEvent } from 'react';
import { gesteBloqueEnDemo } from '../../lib/gesteEnDemo';
import { modifierBrouillonLocal, type BrouillonCourrielLocal } from '../../services/api/memoryDrafts';
import { Button } from '../ui/Button';

type Props = {
  id: string;
  contenu: BrouillonCourrielLocal;
  onClose: () => void;
  onSave: () => void;
};

const classeChamp = 'w-full rounded-md border border-border bg-surface px-2 py-1 text-sm text-text';

export function EditeurBrouillonLocal({ id, contenu, onClose, onSave }: Props) {
  const [destinataires, setDestinataires] = useState(contenu.destinataires.join(', '));
  const [objet, setObjet] = useState(contenu.objet);
  const [texte, setTexte] = useState(contenu.texte);
  const [revision, setRevision] = useState(contenu.revision);
  const [enCours, setEnCours] = useState(false);
  const [enregistre, setEnregistre] = useState(false);
  const [erreur, setErreur] = useState('');

  async function enregistrer(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    if (gesteBloqueEnDemo() || enCours) return;
    setEnCours(true);
    setEnregistre(false);
    setErreur('');
    try {
      const version = await modifierBrouillonLocal(id, {
        destinataires: destinataires.split(',').map(adresse => adresse.trim()),
        objet, texte, revision,
      });
      setDestinataires(version.destinataires.join(', '));
      setRevision(version.revision);
      setEnregistre(true);
      onSave();
    } catch (cause) {
      setErreur(cause instanceof Error ? cause.message : 'Le brouillon n’a pas pu être enregistré.');
    } finally { setEnCours(false); }
  }

  return <form aria-label="Modifier le brouillon local" className="space-y-3 rounded-md border border-border p-3"
    onSubmit={enregistrer} onChange={() => setEnregistre(false)}>
    <p className="text-sm text-text-muted">Ce brouillon reste sur cet ordinateur.</p>
    <fieldset disabled={enCours} className="space-y-2">
      <label className="block text-sm">
        Destinataires
        <input className={classeChamp} inputMode="email" autoComplete="off" required value={destinataires}
          onChange={e => setDestinataires(e.target.value)} />
      </label>
      <p className="text-sm text-text-muted">Sépare les adresses par des virgules.</p>
      <label className="block text-sm">
        Objet
        <input className={classeChamp} required maxLength={160} value={objet} onChange={e => setObjet(e.target.value)} />
      </label>
      <label className="block text-sm">
        Message
        <textarea className={classeChamp} required maxLength={5000} rows={6} value={texte}
          onChange={e => setTexte(e.target.value)} />
      </label>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm">Enregistrer le brouillon</Button>
        <Button type="button" size="sm" variant="ghost" onClick={onClose}>Fermer</Button>
      </div>
    </fieldset>
    {enregistre && <p role="status" className="text-sm">Brouillon enregistré.</p>}
    {erreur && <p role="alert" className="text-sm text-error">{erreur}</p>}
  </form>;
}
