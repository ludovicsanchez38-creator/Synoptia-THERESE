import { useEffect, useRef, useState } from 'react';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { pushEscapeHandler } from '../../lib/escapeStack';
import { disconnectEmailAccount, type EmailAccount } from '../../services/api';
import { Z_LAYER } from '../../styles/z-layers';
import { Button } from '../ui/Button';

interface Props {
  compte: EmailAccount;
  annuler: () => void;
  terminer: () => void;
}

export function ConfirmationDeconnexion({ compte, annuler, terminer }: Props) {
  const cadre = useRef<HTMLDivElement>(null);
  const [occupe, setOccupe] = useState(false);
  const [erreur, setErreur] = useState('');
  useDialogFocusTrap(cadre, { active: true });
  useEffect(() => pushEscapeHandler(() => {
    if (!occupe) annuler();
    return true;
  }), [annuler, occupe]);

  async function confirmer() {
    if (occupe) return;
    setOccupe(true);
    try {
      await disconnectEmailAccount(compte.id);
    } catch {
      setErreur('La déconnexion n’a pas pu être confirmée. Réessaie ou annule.');
      setOccupe(false);
      return;
    }
    terminer();
  }

  return (
    <div className={`fixed inset-0 ${Z_LAYER.MODAL_NESTED} grid place-items-center bg-black/50 p-4`}>
      <div ref={cadre} role="alertdialog" aria-modal="true" aria-labelledby="titre-deconnexion" aria-describedby="effets-deconnexion"
        className="max-h-full w-full max-w-md space-y-4 overflow-auto rounded-md border border-border bg-surface p-5 text-text shadow-xl">
        <h3 id="titre-deconnexion" className="font-semibold [overflow-wrap:anywhere]">Déconnecter {compte.email} ?</h3>
        <p id="effets-deconnexion" className="text-sm">
          THÉRÈSE retirera de cet appareil les messages synchronisés et les suivis de cette boîte.
          {compte.provider === 'microsoft' && ' Les calendriers et rendez-vous synchronisés de ce compte seront aussi retirés.'}
          {' '}Tes messages resteront chez ton fournisseur.
        </p>
        {erreur && <p role="alert" className="text-sm text-error">{erreur}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="secondary" disabled={occupe} onClick={annuler}>Annuler</Button>
          <Button type="button" variant="danger" disabled={occupe} onClick={() => void confirmer()}>
            {occupe ? 'Déconnexion…' : 'Déconnecter'}
          </Button>
        </div>
      </div>
    </div>
  );
}
