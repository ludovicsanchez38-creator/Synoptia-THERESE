import { useState } from 'react';
import { open } from '@tauri-apps/plugin-shell';
import { isTauri } from '../../lib/utils';

const UTILISATION = 'https://chatgpt.com/settings/usage';

export function UtilisationChatGPT() {
  const [erreur, setErreur] = useState(false);
  return <>
    <a className="text-accent-cyan-ink underline" href={UTILISATION} rel="noreferrer" target="_blank"
      onClick={(event) => {
        if (!isTauri()) return;
        event.preventDefault();
        setErreur(false);
        void open(UTILISATION).catch(() => setErreur(true));
      }}>Gérer mon utilisation</a>
    {erreur && <span role="alert">Ouvre les réglages d’utilisation dans ChatGPT.</span>}
  </>;
}
