import { ChevronRight } from '../../lib/icones';
import { useEffect, useState } from 'react';

import { demanderLaConnexionEmail } from '../../lib/demandeDeConnexionEmail';
import { listCalendars } from '../../services/api/calendar';
import { useCRMStore } from '../../stores/crmStore';
import { useNavigationStore, type AppView } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { Button } from '../ui/Button';
import { CalDAVSection } from './CalDAVSection';
import { EmailAccountsSection } from './EmailAccountsSection';
import { FicheConnecteur } from './FicheConnecteur';
import { useLectureProfil } from './useLectureProfil';

function ouvrirService(vue: AppView) {
  usePanelStore.getState().closeSettings();
  useNavigationStore.getState().setView(vue);
}

async function lireAgendasExternes(signal: AbortSignal) {
  // Lecture du profil uniquement. L’Agenda garde ses vérifications fournisseur.
  const calendriers = await listCalendars(undefined, { createDefault: false, signal });
  return calendriers.filter((calendrier) => calendrier.provider !== 'local');
}

export function ConnecteursServices({ ouvrirAgendas }: { ouvrirAgendas: boolean }) {
  const [configurationAgendaOuverte, setConfigurationAgendaOuverte] = useState(ouvrirAgendas);
  const [revisionAgendas, setRevisionAgendas] = useState(0);
  const agendas = useLectureProfil(lireAgendasExternes, revisionAgendas);

  useEffect(() => {
    if (ouvrirAgendas) setConfigurationAgendaOuverte(true);
  }, [ouvrirAgendas]);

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
        {agendas === 'illisible' ? <p className="text-xs text-text-muted">Impossible de lire les agendas enregistrés.</p>
          : agendas === null ? <p role="status" className="text-xs text-text-muted">Lecture des agendas…</p>
          : agendas.length > 0 ? (
            <ul className="space-y-1 text-xs text-text-muted">
              {agendas.map((agenda) => <li className="break-words" key={agenda.id}>{agenda.summary} · accès à vérifier</li>)}
            </ul>
          ) : <p className="text-xs text-text-muted">Aucun agenda externe enregistré dans le profil.</p>}
        <Button variant="secondary" size="sm" onClick={() => ouvrirService('calendar')}>Ouvrir l’agenda</Button>
        {/* WebKitGTK laisse le rôle de summary indéterminé et s’arrête au focus d’un bouton natif avec aria-expanded (j89-essais-019). */}
        <div
          id="settings-agendas-title"
          role="button"
          tabIndex={0}
          aria-expanded={configurationAgendaOuverte}
          aria-controls="settings-agendas-config"
          className="flex cursor-pointer items-center gap-1 rounded-sm text-sm font-medium text-text focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          onClick={() => setConfigurationAgendaOuverte((ouverte) => !ouverte)}
          onKeyDown={(event) => {
            if (event.key === ' ') event.preventDefault();
            if (event.key === 'Enter' && !event.repeat) event.currentTarget.click();
          }}
          onKeyUp={(event) => {
            if (event.key === ' ') event.currentTarget.click();
          }}
        >
          <ChevronRight className={`h-4 w-4 shrink-0 ${configurationAgendaOuverte ? 'rotate-90' : ''}`} aria-hidden="true" />
          Configurer l’agenda
        </div>
        <div id="settings-agendas-config" hidden={!configurationAgendaOuverte} className="space-y-3">
          <p className="text-sm text-text-muted">
            Outlook et Google Agenda utilisent le même compte que le courrier. Pour iCloud ou Nextcloud, utilise CalDAV.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => ouvrirConnexionAgenda('microsoft')}>Connecter Outlook</Button>
            <Button variant="secondary" size="sm" onClick={() => ouvrirConnexionAgenda('gmail')}>Connecter Google Agenda</Button>
          </div>
          <CalDAVSection apresImport={() => setRevisionAgendas((revision) => revision + 1)} />
        </div>
      </FicheConnecteur>
      <FicheConnecteur nom="Odoo">
        <p className="text-sm text-text-muted">Accéder aux fiches clients avec les droits de ton compte Odoo.</p>
        <p className="text-xs text-text-muted">Connexion à vérifier dans le pont Odoo.</p>
        <p className="text-xs text-text-muted">Le pont ne vaut que pour Odoo 19 ; pour une autre version, installe le connecteur Odoo complet du catalogue ci-dessous.</p>
        <Button variant="secondary" size="sm" onClick={ouvrirOdoo}>Ouvrir le pont Odoo</Button>
      </FicheConnecteur>
    </div>
  );
}
