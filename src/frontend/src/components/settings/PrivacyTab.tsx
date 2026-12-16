import {
  CONSENT_SAVE_ERROR,
  CONSENT_SAVE_SUCCESS,
  flushConsentDecisions,
  hasPendingConsentDecisions,
} from '../../lib/consentSync';
/**
 * THÉRÈSE v2 - Privacy Tab (US-017)
 *
 * Onglet Confidentialité dans les paramètres.
 * Politique de confidentialité in-app + configuration purge RGPD.
 */

import { useState, useEffect, useId, useRef } from 'react';
import { Archive, Shield, Database, Clock, UserCheck, HardDrive, Download, Trash2, EyeOff, RotateCcw } from '../../lib/icones';
import { retirerAccordDebat, useAccordDebat } from '../prototype/accordTemporaire';
import { Button } from '../ui/Button';
import { purgeLocalPersistence } from '../../lib/purgeLocalData';
import { getPurgeSettings, updatePurgeSettings, type PurgeSettingsResponse } from '../../services/api/rgpd';
import {
  createBackup,
  deleteAllData,
  deleteBackup,
  downloadAllData,
  listBackups,
  restoreBackup,
  type BackupMetadata,
} from '../../services/api/data';
import { IntegrationBotSection } from './IntegrationBotSection';
import { ReglagesBotSection } from './ReglagesBotSection';
import { VoiceLocalSection } from './VoiceLocalSection';
import {
  grantCloudConsent,
  listCloudConsents,
  revokeCloudConsent,
  type CloudGrant,
  type CloudPurpose,
} from '../../lib/consent';
import { Spinner } from '../ui/Spinner';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';

// Types de données stockées
const DATA_TYPES = [
  { type: 'Contacts', description: 'Noms, emails, téléphones, adresses de tes contacts et prospects' },
  { type: 'Emails', description: 'Messages synchronisés depuis ton compte email' },
  { type: 'Factures', description: 'Factures, devis et avoirs créés dans THÉRÈSE' },
  { type: 'Conversations', description: 'Historique de tes échanges avec l\'assistant IA' },
  { type: 'Mémoire', description: 'Notes, contexte et connaissances mémorisées par l\'IA' },
  { type: 'Calendrier', description: 'Événements et rendez-vous synchronisés' },
  { type: 'Tâches', description: 'Liste de tâches et projets en cours' },
  { type: 'Fichiers', description: 'Métadonnées des fichiers indexés, et le texte qui en est extrait pour la recherche' },
];

// Durées de conservation
const RETENTION_TABLE = [
  { type: 'Contacts (prospects)', duree: '3 ans après dernier contact', justification: 'CNIL - prospection commerciale' },
  { type: 'Contacts (clients)', duree: '5 ans après fin de contrat', justification: 'Obligation comptable (Code de commerce)' },
  { type: 'Factures', duree: '10 ans', justification: 'Obligation fiscale (CGI art. 286)' },
  { type: 'Emails', duree: 'Selon ta configuration', justification: 'Synchronisation locale' },
  { type: 'Conversations IA', duree: "Illimitée, jusqu'à ce que tu effaces", justification: 'Peuvent contenir ce que tu y écris, y compris des données de tiers' },
  { type: 'Mémoire IA', duree: 'Illimitée (locale)', justification: 'Contexte personnel' },
];

// Revue 0.40 : consentements cloud par finalité et fournisseur (RGPD art. 7)
const PURPOSE_LABELS: Record<CloudPurpose, string> = {
  llm: 'Messages et contexte (assistant IA)',
  // Relecture 6 : cette finalité couvre aussi ce qui reprend un document
  // (anciennes fiches, échanges RFC issus d'un fichier), pas l'atelier.
  documents: 'Contenu de tes documents (pièces jointes, fichiers relus) et ce qui en est repris',
  voice: 'Audio de la dictée',
  images: 'Descriptions des visuels (Studio Images)',
};

type BackupList =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; items: BackupMetadata[] };

export function PrivacyTab({ ouvrirReglagesBot = false }: { ouvrirReglagesBot?: boolean }) {
  const [purgeEnabled, setPurgeEnabled] = useState(true);
  const [purgeMonths, setPurgeMonths] = useState(36);
  // B-453 : les valeurs par défaut s'affichaient comme si elles venaient du serveur.
  const [purgeIndisponible, setPurgeIndisponible] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [réglagesConfirmés, setRéglagesConfirmés] = useState<PurgeSettingsResponse | null>(null);
  const purgeEnregistrée = réglagesConfirmés?.enabled === purgeEnabled && réglagesConfirmés.months === purgeMonths;
  const [purgeError, setPurgeError] = useState<string | null>(null);
  const [consentSaveState, setConsentSaveState] = useState<'pending' | 'failed' | null>(
    () => hasPendingConsentDecisions() ? 'pending' : null,
  );
  const [retryingConsents, setRetryingConsents] = useState(false);
  useEffect(() => {
    if (!réglagesConfirmés) return;
    const délai = window.setTimeout(() => setRéglagesConfirmés(null), 3000);
    return () => window.clearTimeout(délai);
  }, [réglagesConfirmés]);
  useEffect(() => {
    const signalerÉchec = () => setConsentSaveState('failed');
    const signalerSuccès = () => setConsentSaveState(null);
    window.addEventListener(CONSENT_SAVE_ERROR, signalerÉchec);
    window.addEventListener(CONSENT_SAVE_SUCCESS, signalerSuccès);
    if (!hasPendingConsentDecisions()) signalerSuccès();
    return () => {
      window.removeEventListener(CONSENT_SAVE_ERROR, signalerÉchec);
      window.removeEventListener(CONSENT_SAVE_SUCCESS, signalerSuccès);
    };
  }, []);
  const [backupList, setBackupList] = useState<BackupList>({ status: 'loading' });
  const backupRequestId = useRef(0);
  const [dataOperation, setDataOperation] = useState<string | null>(null);
  const [dataMessage, setDataMessage] = useState<string | null>(null);
  const [dataError, setDataError] = useState<string | null>(null);
  const [restoreConfirmation, setRestoreConfirmation] = useState<string | null>(null);
  // US-003 : passphrase de chiffrement de la sauvegarde (requise) et de restauration.
  const [backupPassword, setBackupPassword] = useState('');
  const [restorePassword, setRestorePassword] = useState('');
  // Revue 0.40 : la dictée cloud exigeait Groq sans AUCUN parcours pour
  // l'autoriser -> impasse. Cette section liste et gère les consentements.
  const titreAccords = useRef<HTMLHeadingElement>(null);
  const idAccords = useId();
  const [enregistres, setCloudGrants] = useState<CloudGrant[]>(() => listCloudConsents());
  const debat = useAccordDebat();
  const cloudGrants = enregistres.filter(g => g.provider.toLowerCase() !== 'board-debat');
  if (debat) cloudGrants.push({ purpose: 'llm', provider: 'board-debat', timestamp: debat.timestamp });
  const [retraitsRefuses, setRetraitsRefuses] = useState<Record<string, boolean>>({});
  const voiceGranted = cloudGrants.some(
    (g) => g.purpose === 'voice' && g.provider.toLowerCase() === 'groq',
  );
  const boardGranted = cloudGrants.some(
    (g) => g.purpose === 'llm' && g.provider.toLowerCase() === 'board',
  );

  function handleGrantVoiceConsent() {
    grantCloudConsent('voice', 'Groq', ['audio de la dictée']);
    setCloudGrants(listCloudConsents());
  }

  function handleGrantBoardConsent() {
    // Revue 0.40.1 (F4) : accord dédié au Board, qui interroge PLUSIEURS
    // fournisseurs IA (les conseillers configurés), pas un seul.
    grantCloudConsent('llm', 'board', [
      'question', 'contexte utile', 'profil local utile', 'résultats web',
    ]);
    setCloudGrants(listCloudConsents());
  }

  function handleRevokeConsent(grant: CloudGrant) {
    const cle = `${grant.purpose}:${grant.provider}`;
    try {
      revokeCloudConsent(grant.purpose, grant.provider);
      if (grant.provider === 'board-debat' && debat) retirerAccordDebat(debat.id);
    } catch {
      // La décision n'est pas dans la file. Seul un nouveau clic peut la reprendre.
      setRetraitsRefuses(avant => ({ ...avant, [cle]: true }));
      return;
    }
    setRetraitsRefuses(avant => ({ ...avant, [cle]: false }));
    // Le bouton va disparaître. Éviter qu’une seconde Entrée retire un autre accord.
    titreAccords.current?.focus();
    setCloudGrants(listCloudConsents());
  }

  async function handleRetryConsents() {
    setRetryingConsents(true);
    try {
      await flushConsentDecisions();
      setConsentSaveState(null);
    } catch {
      setConsentSaveState('failed');
    } finally {
      setRetryingConsents(false);
    }
  }

  const [backupDeleteConfirmation, setBackupDeleteConfirmation] = useState<string | null>(null);
  const [deleteAllArmed, setDeleteAllArmed] = useState(false);
  const [deletePhrase, setDeletePhrase] = useState('');

  useEffect(() => {
    loadSettings();
    void refreshBackups();
  }, []);

  async function refreshBackups() {
    const requestId = ++backupRequestId.current;
    setBackupList({ status: 'loading' });
    let result: BackupList;
    try {
      result = { status: 'ready', items: await listBackups() };
    } catch (err) {
      result = {
        status: 'error',
        message: err instanceof Error ? err.message : 'Impossible de charger les sauvegardes.',
      };
    }
    if (requestId === backupRequestId.current) setBackupList(result);
  }

  async function runDataOperation(name: string, operation: () => Promise<void>) {
    setDataOperation(name);
    setDataMessage(null);
    setDataError(null);
    try {
      await operation();
    } catch (err) {
      setDataError(err instanceof Error ? err.message : 'L’opération a échoué');
    } finally {
      setDataOperation(null);
    }
  }

  async function handleExportAll() {
    await runDataOperation('export', async () => {
      const result = await downloadAllData();
      if (result === 'cancelled') return;
      setDataMessage(
        result === 'desktop_saved'
          ? 'Export global enregistré.'
          : 'Téléchargement de l’export lancé.',
      );
    });
  }

  async function handleCreateBackup() {
    // US-003 : la sauvegarde est chiffrée, la passphrase est obligatoire.
    if (!backupPassword.trim()) {
      setDataMessage(null);
      setDataError('Choisis une passphrase pour chiffrer la sauvegarde. Conserve-la : elle est indispensable pour restaurer.');
      return;
    }
    await runDataOperation('backup', async () => {
      await createBackup(backupPassword);
      setBackupPassword('');
      await refreshBackups();
      setDataMessage('Sauvegarde complète chiffrée créée localement.');
    });
  }

  async function handleRestoreBackup(backupName: string) {
    await runDataOperation(`restore:${backupName}`, async () => {
      const result = await restoreBackup(backupName, restorePassword || undefined);
      setRestoreConfirmation(null);
      setRestorePassword('');
      setDataMessage(result.note || 'Sauvegarde restaurée. Redémarre Thérèse.');
      await refreshBackups();
    });
  }

  async function handleDeleteBackup(backupName: string) {
    await runDataOperation(`delete-backup:${backupName}`, async () => {
      await deleteBackup(backupName);
      setBackupDeleteConfirmation(null);
      setDataMessage('Sauvegarde supprimée.');
      await refreshBackups();
    });
  }

  async function handleDeleteAll() {
    if (deletePhrase !== 'SUPPRIMER') return;
    await runDataOperation('delete-all', async () => {
      const result = await deleteAllData();
      setDeleteAllArmed(false);
      setDeletePhrase('');
      // Message aligné sur ce que le backend a RÉELLEMENT fait (revue 0.40) :
      // il annonce notamment les sauvegardes volontairement conservées.
      setDataMessage(`${result.message}. ${result.note} L'application va redémarrer.`);
      // BUG-153 : la purge doit AUSSI couvrir la persistance frontend
      // (conversations therese-chat, CRM, calendrier...), sinon les anciennes
      // données personnelles sont rechargées au démarrage et renvoyées au LLM.
      // IMMÉDIATE (F1 revue : un délai élargit la course avec le stockage
      // débouncé et une fermeture pouvait annuler la purge frontend) ; le
      // rechargement garantit des stores vierges.
      purgeLocalPersistence({ reload: () => window.location.reload() });
    });
  }

  async function loadSettings() {
    setLoading(true);
    try {
      const settings = await getPurgeSettings();
      setPurgeEnabled(settings.enabled);
      setPurgeMonths(settings.months);
      setPurgeIndisponible(false);
    } catch (err) {
      console.error('Erreur chargement paramètres purge:', err);
      setPurgeIndisponible(true);
    } finally {
      setLoading(false);
    }
  }

  async function handleSavePurge() {
    // B-1209 : sans réglages lus, l'écran ne montre que ses valeurs par défaut ;
    // les enregistrer pourrait réactiver une purge que l'utilisateur a coupée.
    if (purgeIndisponible) return;
    setSaving(true);
    setRéglagesConfirmés(null);
    setPurgeError(null);
    try {
      setRéglagesConfirmés(await updatePurgeSettings(purgeEnabled, purgeMonths));
    } catch (err) {
      setPurgeError(err instanceof Error ? err.message : 'Erreur lors de la sauvegarde');
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-32">
        <Spinner taille="zone" className="text-accent-cyan-ink" />
      </div>
    );
  }

  return (
    <div className="space-y-8">
      {/* En-tête */}
      <div>
        <h3 className="text-base font-semibold text-text flex items-center gap-2">
          <Shield className="w-5 h-5 text-accent-cyan-ink" />
          Confidentialité et données personnelles
        </h3>
        <p className="mt-1 text-sm text-text-muted">
          Tu peux consulter, exporter et effacer tes données depuis THÉRÈSE. Elles sont stockées sur ton ordinateur ; les services que tu actives peuvent en recevoir.
        </p>
      </div>

      {/* Section : Stockage */}
      <section className="rounded-md border border-border/50 p-4">
        <h4 className="text-sm font-semibold text-text flex items-center gap-2 mb-3">
          <HardDrive className="w-4 h-4 text-success" />
          Stockage
        </h4>
        <div className="rounded-md bg-[var(--color-success-tint)] border border-success/40 p-3">
          <p className="text-sm text-success">
            Tes données métier sont stockées sur ta machine, dans ton dossier utilisateur :
            base SQLite chiffrée au repos (SQLCipher AES-256 ; seule une échappatoire de
            débogage explicite peut la laisser en clair) et index vectoriel Qdrant. Il
            n'existe aucun serveur THÉRÈSE qui les héberge.
          </p>
          <p className="text-xs text-success mt-2">
            Deux endroits ne sont pas chiffrés : l'index Qdrant, qui contient en clair le
            texte extrait de tes fichiers et les notes de tes contacts, et le stockage local
            de cette interface, où sont conservés tes conversations, tes e-mails, ton agenda
            et tes projets.
          </p>
          {/* Campagne dix personas (28/08) : cet encadré affirmait « Aucune donnée n'est
              envoyée à un serveur externe », avec pour seule exception les modèles cloud.
              Trois personas dont le métier l'exige (avocat, médecin, magistrate) ont trouvé
              l'écart et sont partis. On énonce des CLASSES de sortie plutôt qu'une liste
              nominative : une liste pourrit au premier ajout. */}
          <div className="mt-3 rounded-md border border-border/60 bg-surface p-3">
            <p className="text-xs font-semibold text-text">Ce qui peut sortir de ta machine</p>
            <ul className="mt-1.5 space-y-1 text-xs text-text-muted">
              <li>• <strong>Ce que tu as branché</strong> : le fournisseur du modèle si tu
                choisis un modèle cloud, ta messagerie, ton agenda, tes serveurs MCP, la
                génération d'images, la dictée cloud. Avec un modèle local (Ollama), le
                contenu de tes conversations ne part chez aucun fournisseur de modèle ;
                un modèle Ollama Cloud (nom finissant par « :cloud » ou « -cloud »),
                lui, part chez ollama.com.</li>
              <li>• <strong>La recherche web</strong> : ta requête part chez le moteur
                (DuckDuckGo par défaut), y compris en modèle local. Dans le chat, une
                carte te la demande avant de partir. Le Board, la recherche approfondie
                et l'Atelier cherchent encore sans carte. L'interrupteur de
                Réglages &gt; Services la coupe partout : le chat, le Board, la recherche
                approfondie, l'Atelier, la navigation web et l'ancrage Google des modèles
                Gemini. Les serveurs MCP que tu ajoutes, eux, ne passent pas par lui.</li>
              <li>• <strong>Sans que tu le demandes</strong> : la vérification de mise à jour
                (vers synoptia.fr) et le téléchargement des modèles (recherche sémantique au
                démarrage, voix locale à l'activation). Ces échanges n'emportent pas de
                données métier.</li>
            </ul>
            <p className="mt-2 text-xs text-text-muted">
              Aucune télémétrie ni mesure d'audience n'est présente dans cette version.
            </p>
          </div>
        </div>
      </section>

      {/* Section : Portabilité et sauvegardes globales */}
      <section className="rounded-md border border-border/50 p-4">
        <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h4 className="flex items-center gap-2 text-sm font-semibold text-text">
              <Archive className="h-4 w-4 text-accent-cyan-ink" />
              Export et sauvegardes
            </h4>
            <p className="mt-1 text-xs text-text-muted">
              Exporte un JSON portable ou crée une archive locale complète avant une migration.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void handleExportAll()}
              disabled={dataOperation !== null}
            >
              {dataOperation === 'export' ? <Spinner taille="ligne" className="mr-1.5" /> : <Download className="mr-1.5 h-3.5 w-3.5" />}
              Exporter toutes mes données
            </Button>
            <input
              type="password"
              value={backupPassword}
              onChange={(e) => setBackupPassword(e.target.value)}
              placeholder="Passphrase de chiffrement"
              aria-label="Passphrase de chiffrement de la sauvegarde"
              autoComplete="new-password"
              disabled={dataOperation === 'backup'}
              className="rounded-md border border-border/50 bg-surface px-2 py-1.5 text-sm text-text placeholder:text-text-muted focus:border-accent-cyan focus:outline-none disabled:opacity-50"
            />
            <Button
              variant="primary"
              size="sm"
              onClick={() => void handleCreateBackup()}
              disabled={dataOperation !== null}
            >
              {dataOperation === 'backup' ? <Spinner taille="ligne" className="mr-1.5" /> : <Archive className="mr-1.5 h-3.5 w-3.5" />}
              Créer une sauvegarde
            </Button>
          </div>
          <p className="mt-1 text-xs text-text-muted">
            La sauvegarde est chiffrée par cette passphrase. Conserve-la : sans elle, la restauration est impossible.
          </p>
        </div>

        {dataMessage && <div role="status" className="mb-3 rounded-md border border-success/40 bg-[var(--color-success-tint)] px-3 py-2 text-xs text-success">{dataMessage}</div>}
        {dataError && <div role="alert" className="mb-3 rounded-md border border-error/40 bg-[var(--color-error-tint)] px-3 py-2 text-xs text-error">{dataError}</div>}

        <div className="overflow-hidden rounded-md border border-border/30">
          <div className="flex items-center justify-between bg-surface-elevated/40 px-3 py-2">
            <span className="text-xs font-semibold text-text">Sauvegardes disponibles</span>
            <button type="button" onClick={() => void refreshBackups()} className="text-sm font-medium text-accent-cyan-ink hover:underline">Actualiser</button>
          </div>
          {backupList.status === 'loading' ? (
            <div className="flex items-center gap-2 px-3 py-4 text-xs text-text-muted"><Spinner taille="ligne" />Chargement…</div>
          ) : backupList.status === 'error' ? (
            <p role="alert" className="px-3 py-4 text-xs text-error">{backupList.message}</p>
          ) : backupList.items.length === 0 ? (
            <p className="px-3 py-4 text-xs text-text-muted">Aucune sauvegarde locale.</p>
          ) : (
            <div className="divide-y divide-border/20">
              {backupList.items.map((backup) => {
                const restoring = dataOperation === `restore:${backup.backup_name}`;
                const deleting = dataOperation === `delete-backup:${backup.backup_name}`;
                return (
                  <div key={backup.backup_name} className="px-3 py-3">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="min-w-0">
                        <div className="truncate text-xs font-medium text-text">{backup.backup_name}</div>
                        <div className="mt-0.5 text-xs text-text-muted">
                          {new Date(backup.created_at).toLocaleString('fr-FR')}
                          {typeof backup.size_bytes === 'number' ? ` · ${(backup.size_bytes / 1_048_576).toFixed(1)} Mo` : ''}
                        </div>
                      </div>
                      <div className="flex gap-2">
                        <Button variant="ghost" size="sm" onClick={() => { setRestoreConfirmation(backup.backup_name); setBackupDeleteConfirmation(null); }} disabled={dataOperation !== null}>
                          {restoring ? <Spinner taille="ligne" className="mr-1" /> : <RotateCcw className="mr-1 h-3.5 w-3.5" />}
                          Restaurer
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => { setBackupDeleteConfirmation(backup.backup_name); setRestoreConfirmation(null); }} disabled={dataOperation !== null}>
                          {deleting ? <Spinner taille="ligne" className="mr-1" /> : <Trash2 className="mr-1 h-3.5 w-3.5" />}
                          Supprimer
                        </Button>
                      </div>
                    </div>
                    {restoreConfirmation === backup.backup_name && (
                      <div className="mt-3 rounded-md border border-warning/40 bg-[var(--color-warning-tint)] p-3 text-xs text-warning">
                        Cette restauration remplace l’état courant. Une sauvegarde de sécurité sera créée automatiquement.
                        <input
                          type="password"
                          value={restorePassword}
                          onChange={(e) => setRestorePassword(e.target.value)}
                          placeholder="Passphrase de la sauvegarde"
                          aria-label="Passphrase de la sauvegarde à restaurer"
                          autoComplete="off"
                          className="mt-2 w-full rounded-md border border-border/50 bg-surface px-2 py-1.5 text-sm text-text placeholder:text-text-muted focus:border-accent-cyan focus:outline-none"
                        />
                        <div className="mt-2 flex justify-end gap-2">
                          <Button variant="ghost" size="sm" onClick={() => { setRestoreConfirmation(null); setRestorePassword(''); }}>Annuler</Button>
                          <Button variant="danger" size="sm" onClick={() => void handleRestoreBackup(backup.backup_name)} disabled={dataOperation !== null}>Confirmer la restauration</Button>
                        </div>
                      </div>
                    )}
                    {backupDeleteConfirmation === backup.backup_name && (
                      <div className="mt-3 rounded-md border border-error/40 bg-[var(--color-error-tint)] p-3 text-xs text-error">
                        Supprimer définitivement cette archive locale ?
                        <div className="mt-2 flex justify-end gap-2">
                          <Button variant="ghost" size="sm" onClick={() => setBackupDeleteConfirmation(null)}>Annuler</Button>
                          <Button variant="danger" size="sm" onClick={() => void handleDeleteBackup(backup.backup_name)} disabled={dataOperation !== null}>Confirmer la suppression</Button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </section>

      {/* Section : Consentements cloud par finalité (revue 0.40) */}
      <section className="rounded-md border border-border/50 p-4">
        <h4 ref={titreAccords} tabIndex={-1} className="mb-1 flex items-center gap-2 text-sm font-semibold text-text">
          <UserCheck className="h-4 w-4 text-accent-cyan-ink" />
          Consentements cloud
        </h4>
        <p className="text-xs leading-5 text-text-muted">
          Chaque finalité a son propre accord : autoriser un fournisseur pour les messages
          ne l’autorise ni pour la voix ni pour les images.
        </p>
        {consentSaveState && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {consentSaveState === 'failed' ? (
              <p role="alert" className="rounded-md border border-error/40 bg-[var(--color-error-tint)] p-3 text-xs text-error">
                Ton accord n’a pas pu être enregistré. Vérifie que le moteur local est disponible.
              </p>
            ) : (
              <p role="status" className="text-xs text-text-muted">
                Des décisions de consentement restent à enregistrer.
              </p>
            )}
            <Button type="button" variant="secondary" size="sm" disabled={retryingConsents} onClick={handleRetryConsents}>
              Réessayer l’enregistrement des accords
            </Button>
          </div>
        )}
        {cloudGrants.length > 0 && (
          <ul className="mt-3 space-y-2">
            {cloudGrants.map((grant, index) => (
              <li
                key={`${grant.purpose}:${grant.provider}`}
                className="flex items-center justify-between gap-3 rounded-md bg-surface-elevated/30 px-3 py-2"
              >
                <div id={`${idAccords}-${index}`} className="min-w-0">
                  <p className="text-xs font-medium text-text">{PURPOSE_LABELS[grant.purpose]}</p>
                  <p className="text-xs text-text-muted">
                    {grant.provider.toLowerCase() === 'board'
                      ? 'Board (plusieurs fournisseurs IA) · Avis rapide'
                      : grant.provider.toLowerCase() === 'board-debat'
                        ? 'Débat en cours'
                        : libelleDuFournisseur(grant.provider)}{' '}
                    - accordé le {new Date(grant.timestamp).toLocaleDateString('fr-FR')}
                  </p>
                  {retraitsRefuses[`${grant.purpose}:${grant.provider}`] && (
                    <p role="alert" className="mt-1 text-xs font-semibold text-error">
                      Retrait impossible sur cet appareil. Cet accord reste actif. Réessaie avec « Révoquer ».
                    </p>
                  )}
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-describedby={`${idAccords}-${index}`}
                  onClick={() => handleRevokeConsent(grant)}
                >
                  Révoquer
                </Button>
              </li>
            ))}
          </ul>
        )}
        {cloudGrants.length === 0 && (
          <p className="mt-3 text-xs text-text-muted">
            Tu n’as donné aucun accord permanent pour les modèles, la dictée ou les images. La recherche web et la vérification de mise à
            jour, elles, ne passent pas par ces consentements (voir Stockage ci-dessus).
          </p>
        )}
        {!voiceGranted && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-border/50 bg-surface px-3 py-2">
            <p className="text-xs text-text-muted">
              Dictée cloud (Groq) : non autorisée. La dictée passe alors par la voix locale, si elle est disponible (voir plus bas).
            </p>
            <Button variant="secondary" size="sm" onClick={handleGrantVoiceConsent}>
              Autoriser la dictée cloud (Groq)
            </Button>
          </div>
        )}
        <p className="mt-3 rounded-md border border-border/50 bg-surface px-3 py-2 text-sm text-text-muted">
          <strong>Débat Cloud.</strong> Tu confirmes chaque débat séparément, même si tu as autorisé le Board cloud.
          Les cinq conseillers et Thérèse peuvent recevoir ta question, le contexte utile, le profil local utile,
          les résultats web, les avis des autres conseillers et les interventions du dirigeant.
          La carte nomme les services et les modèles avant tout envoi. Le débat prévoit 25 appels au plus,
          secondes chances comprises. L’accord prend fin à la clôture du débat. Tu peux choisir « Arrêter le débat » à tout moment.
        </p>
        {!boardGranted && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-border/50 bg-surface px-3 py-2">
            <p className="text-xs text-text-muted">
              Avis rapide · Board cloud non autorisé. Il interroge plusieurs fournisseurs IA (jusqu'à six appels par délibération).
            </p>
            <Button variant="secondary" size="sm" onClick={handleGrantBoardConsent}>
              Autoriser le Board cloud
            </Button>
          </div>
        )}
      </section>

      <IntegrationBotSection />
      <ReglagesBotSection ouvrir={ouvrirReglagesBot} />

      {/* Section : Voix locale souveraine (activation un clic) */}
      <VoiceLocalSection />

      {/* Section : Tes données */}
      <section className="rounded-md border border-border/50 p-4">
        <h4 className="text-sm font-semibold text-text flex items-center gap-2 mb-3">
          <Database className="w-4 h-4 text-accent-cyan-ink" />
          Tes données
        </h4>
        <div className="space-y-2">
          {DATA_TYPES.map(({ type, description }) => (
            <div
              key={type}
              className="flex items-start gap-3 rounded-md bg-surface-elevated/30 px-3 py-2"
            >
              <span className="text-xs font-medium text-accent-cyan-ink min-w-[100px]">{type}</span>
              <span className="text-xs text-text-muted">{description}</span>
            </div>
          ))}
        </div>
      </section>

      {/* Section : Durées de conservation */}
      <section className="rounded-md border border-border/50 p-4">
        <h4 className="text-sm font-semibold text-text flex items-center gap-2 mb-3">
          <Clock className="w-4 h-4 text-warning" />
          Durées de conservation
        </h4>
        <div className="overflow-hidden rounded-md border border-border/30">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-surface-elevated/50">
                <th className="px-3 py-2 text-left font-medium text-text-muted">Type</th>
                <th className="px-3 py-2 text-left font-medium text-text-muted">Durée</th>
                <th className="px-3 py-2 text-left font-medium text-text-muted">Justification</th>
              </tr>
            </thead>
            <tbody>
              {RETENTION_TABLE.map(({ type, duree, justification }) => (
                <tr key={type} className="border-t border-border/20">
                  <td className="px-3 py-2 text-text">{type}</td>
                  <td className="px-3 py-2 text-accent-cyan-ink">{duree}</td>
                  <td className="px-3 py-2 text-text-muted">{justification}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Section : Tes droits */}
      <section className="rounded-md border border-border/50 p-4">
        <h4 className="text-sm font-semibold text-text flex items-center gap-2 mb-3">
          <UserCheck className="w-4 h-4 text-agent-purple" />
          Tes droits
        </h4>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="rounded-md bg-surface-elevated/30 p-3 text-center">
            <Download className="w-5 h-5 text-accent-cyan-ink mx-auto mb-2" />
            <span className="block text-xs font-medium text-text mb-1">Exporter</span>
            <span className="block text-xs text-text-muted">
              L’export global est disponible ci-dessus ; l’export individuel reste accessible dans le CRM.
            </span>
          </div>
          <div className="rounded-md bg-surface-elevated/30 p-3 text-center">
            <EyeOff className="w-5 h-5 text-warning mx-auto mb-2" />
            <span className="block text-xs font-medium text-text mb-1">Anonymiser</span>
            <span className="block text-xs text-text-muted">
              Tu peux anonymiser un contact à tout moment via le CRM (bouton RGPD &gt; Anonymiser).
            </span>
          </div>
          <div className="rounded-md bg-surface-elevated/30 p-3 text-center">
            <Trash2 className="w-5 h-5 text-error mx-auto mb-2" />
            <span className="block text-xs font-medium text-text mb-1">Supprimer</span>
            <span className="block text-xs text-text-muted">
              La suppression globale est protégée par une confirmation explicite ci-dessous.
            </span>
          </div>
        </div>
      </section>

      {/* Section : Effacement global */}
      <section className="rounded-md border border-error/40 bg-[var(--color-error-tint)] p-4">
        <div className="flex items-start gap-3">
          <Trash2 className="mt-0.5 h-4 w-4 shrink-0 text-error" />
          <div className="min-w-0 flex-1">
            <h4 className="text-sm font-semibold text-error">Supprimer toutes mes données</h4>
            <p className="mt-1 text-xs leading-5 text-text-muted">
              Efface les données métier, conversations, réglages personnels et index vectoriels. Les journaux d’audit légaux et les sauvegardes locales restent conservés.
            </p>
            {!deleteAllArmed ? (
              <Button variant="danger" size="sm" className="mt-3" onClick={() => { setDeleteAllArmed(true); setDataMessage(null); setDataError(null); }}>
                Préparer la suppression
              </Button>
            ) : (
              <div className="mt-3 rounded-md border border-error/40 bg-background/40 p-3">
                <label htmlFor="delete-all-confirmation" className="block text-xs font-medium text-error">
                  Saisis SUPPRIMER pour confirmer
                </label>
                <input
                  id="delete-all-confirmation"
                  value={deletePhrase}
                  onChange={(event) => setDeletePhrase(event.target.value)}
                  autoComplete="off"
                  className="mt-2 w-full rounded-md border border-error/40 bg-background px-3 py-2 text-sm text-text outline-none focus:border-error"
                />
                <div className="mt-3 flex flex-wrap justify-end gap-2">
                  <Button variant="ghost" size="sm" onClick={() => { setDeleteAllArmed(false); setDeletePhrase(''); }}>Annuler</Button>
                  <Button
                    variant="danger"
                    size="sm"
                    onClick={() => void handleDeleteAll()}
                    disabled={deletePhrase !== 'SUPPRIMER' || dataOperation !== null}
                  >
                    {dataOperation === 'delete-all' && <Spinner taille="ligne" className="mr-1.5" />}
                    Supprimer définitivement
                  </Button>
                </div>
              </div>
            )}
          </div>
        </div>
      </section>

      {/* Section : Purge automatique */}
      <section className="rounded-md border border-border/50 p-4">
        <h4 className="text-sm font-semibold text-text flex items-center gap-2 mb-3">
          <Clock className="w-4 h-4 text-accent-magenta-ink" />
          Purge automatique
        </h4>
        <p className="text-xs text-text-muted mb-4">
          THÉRÈSE peut anonymiser automatiquement les contacts inactifs après une durée configurable.
          Un avertissement est envoyé 30 jours avant. Les contacts exclus de la purge ne sont jamais
          anonymisés automatiquement.
        </p>
        {purgeIndisponible && (
          <div role="alert" className="mb-4 rounded-md border border-warning/40 bg-[var(--color-warning-tint)] p-3 text-xs text-warning">
            <p>Réglages de purge non lus depuis le serveur : les valeurs affichées sont les valeurs par défaut, pas ta configuration réelle.</p>
            <button type="button" onClick={() => void loadSettings()} className="mt-2 rounded-md border border-warning px-3 py-1.5 font-semibold">Réessayer le chargement</button>
          </div>
        )}

        {/* Toggle */}
        <div className="flex items-center justify-between mb-4">
          <div>
            {/* B-230 : le libellé visible sert de nom accessible à
                l'interrupteur voisin - un <span> adjacent n'étiquette pas. */}
            <span id="purge-automatique-libelle" className="text-sm font-medium text-text">Purge automatique</span>
            <span className="block text-xs text-text-muted">
              {purgeEnabled ? 'Activée' : 'Désactivée'}
            </span>
          </div>
          <button
            onClick={() => {
              setPurgeEnabled(!purgeEnabled);
              setRéglagesConfirmés(null);
            }}
            // B-1230 : sans réglages lus, rien à modifier (l'enregistrement est bloqué, B-1209).
            disabled={purgeIndisponible}
            className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${
              purgeEnabled ? 'bg-accent-cyan' : 'bg-surface-elevated'
            }`}
            role="switch"
            aria-checked={purgeEnabled}
            aria-labelledby="purge-automatique-libelle"
          >
            <span
              className={`inline-block h-4 w-4 transform rounded-full bg-ink-on-fill transition-transform ${
                purgeEnabled ? 'translate-x-6' : 'translate-x-1'
              }`}
            />
          </button>
        </div>

        {/* Slider durée */}
        {purgeEnabled && (
          <div className="mb-4">
            <label htmlFor="purge-duree-retention" className="text-xs font-medium text-text-muted block mb-2">
              Durée de rétention : <span className="text-accent-cyan-ink font-semibold">{purgeMonths} mois</span>
            </label>
            <input id="purge-duree-retention"
              disabled={purgeIndisponible}
              type="range"
              min={12}
              max={60}
              step={6}
              value={purgeMonths}
              onChange={(e) => {
                setPurgeMonths(parseInt(e.target.value, 10));
                setRéglagesConfirmés(null);
              }}
              className="w-full h-2 rounded-md appearance-none cursor-pointer bg-surface-elevated
                [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-4
                [&::-webkit-slider-thumb]:h-4 [&::-webkit-slider-thumb]:rounded-full
                [&::-webkit-slider-thumb]:bg-accent-cyan [&::-webkit-slider-thumb]:cursor-pointer"
            />
            <div className="flex justify-between text-xs text-text-muted mt-1">
              <span>12 mois</span>
              <span>36 mois</span>
              <span>60 mois</span>
            </div>
          </div>
        )}

        {/* Bouton sauvegarder */}
        <div className="flex items-center gap-3">
          {purgeIndisponible && (
            <p className="text-xs text-text-muted">
              Les réglages n’ont pas pu être lus : réessaie le chargement avant de les modifier.
            </p>
          )}
          <Button
            variant="primary"
            size="sm"
            onClick={handleSavePurge}
            disabled={saving || purgeIndisponible}
          >
            {saving ? (
              <>
                <Spinner taille="ligne" className="mr-1.5" />
                Enregistrement...
              </>
            ) : purgeEnregistrée ? (
              'Enregistré !'
            ) : (
              'Enregistrer'
            )}
          </Button>
          {purgeError && (
            <span role="alert" className="text-xs text-error">{purgeError}</span>
          )}
        </div>
      </section>
    </div>
  );
}
