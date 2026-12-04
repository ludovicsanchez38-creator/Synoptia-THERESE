import { useEffect, useState } from 'react';

import { demanderLaConnexionEmail } from '../../lib/demandeDeConnexionEmail';
import { listCalendars, type Calendar } from '../../services/api/calendar';
import { useCRMStore } from '../../stores/crmStore';
import { useNavigationStore, type AppView } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { Button } from '../ui/Button';
import { CalDAVSection } from './CalDAVSection';
import { EmailAccountsSection } from './EmailAccountsSection';
import { FicheConnecteur } from './FicheConnecteur';

function ouvrirService(vue: AppView) {
  usePanelStore.getState().closeSettings();
  useNavigationStore.getState().setView(vue);
}

export function ConnecteursServices({ ouvrirAgendas }: { ouvrirAgendas: boolean }) {
  const [agendas, setAgendas] = useState<Calendar[] | null>(null);
  const [illisible, setIllisible] = useState(false);

  useEffect(() => {
    let actif = true;
    // Lecture du profil uniquement. L’Agenda garde ses vérifications fournisseur.
    listCalendars(undefined, { createDefault: false })
      .then((calendriers) => {
        if (actif) setAgendas(calendriers.filter((calendrier) => calendrier.provider !== 'local'));
      })
      .catch(() => {
        if (actif) setIllisible(true);
      });
    return () => { actif = false; };
  }, []);

  function ouvrirConnexionAgenda(service: 'gmail' | 'microsoft') {
    demanderLaConnexionEmail(service);
    ouvrirService('email');
  }

  function ouvrirOdoo() {
    useCRMStore.getState().setActiveTab('odoo');
    ouvrirService('crm');
  }

  return (
    <div className="grid items-start grid-cols-1 gap-3 sm:grid-cols-2">
      <EmailAccountsSection />
      <FicheConnecteur nom="Agenda">
        <p className="text-sm text-text-muted">Consulter et gérer les rendez-vous de tes calendriers externes.</p>
        {illisible ? <p className="text-xs text-text-muted">Impossible de lire les agendas enregistrés.</p>
          : agendas === null ? <p role="status" className="text-xs text-text-muted">Lecture des agendas…</p>
          : agendas.length > 0 ? (
            <ul className="space-y-1 text-xs text-text-muted">
              {agendas.map((agenda) => <li className="break-words" key={agenda.id}>{agenda.summary} · accès à vérifier</li>)}
            </ul>
          ) : <p className="text-xs text-text-muted">Aucun agenda externe enregistré dans le profil.</p>}
        <Button variant="secondary" size="sm" onClick={() => ouvrirService('calendar')}>Ouvrir l’agenda</Button>
        <details open={ouvrirAgendas || undefined}>
          <summary className="cursor-pointer text-sm font-medium text-text" id="settings-agendas-title">
            Configurer l’agenda
          </summary>
          <div className="mt-3 space-y-3">
            <p className="text-sm text-text-muted">
              Outlook et Google Agenda utilisent le même compte que le courrier. Pour iCloud ou Nextcloud, utilise CalDAV.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" size="sm" onClick={() => ouvrirConnexionAgenda('microsoft')}>Connecter Outlook</Button>
              <Button variant="secondary" size="sm" onClick={() => ouvrirConnexionAgenda('gmail')}>Connecter Google Agenda</Button>
            </div>
            <CalDAVSection />
          </div>
        </details>
      </FicheConnecteur>
      <FicheConnecteur nom="Odoo">
        <p className="text-sm text-text-muted">Accéder aux fiches clients avec les droits de ton compte Odoo.</p>
        <p className="text-xs text-text-muted">Connexion à vérifier dans le pont Odoo.</p>
        <Button variant="secondary" size="sm" onClick={ouvrirOdoo}>Ouvrir le pont Odoo</Button>
      </FicheConnecteur>
    </div>
  );
}
