/**
 * THERESE v2 - Profile Step
 *
 * Second step of the onboarding wizard - Configure user profile.
 */

import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { User, Upload, AlertCircle, ChevronDown, Receipt } from '../../lib/icones';
import { open } from '@tauri-apps/plugin-dialog';
import * as api from '../../services/api';
import { Button } from '../ui/Button';
import { Spinner } from '../ui/Spinner';
import { Alerte } from '../ui/Alerte';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';
import { Textarea } from '../ui/Textarea';
import { Select } from '../ui/Select';
import { remarqueSiret } from '../../lib/siret';

interface ProfileStepProps {
  onNext: (profilEnregistre: boolean) => void;
  onBack: () => void;
}

function donneesDeFacturationHorsFormulaire(profil: api.UserProfile): Partial<api.UserProfileUpdate> {
  return {
    siren: profil.siren ?? undefined,
    code_ape: profil.code_ape ?? undefined,
    nda: profil.nda ?? undefined,
    billing_address: profil.billing_address,
    regime_tva: profil.regime_tva,
  };
}

export function ProfileStep({ onNext, onBack }: ProfileStepProps) {
  const [loading, setLoading] = useState(false);
  // B-611 : le chemin était écrit en dur (« ~/.therese/ ») alors que le
  // moteur peut écrire ailleurs (THERESE_DATA_DIR).
  const [dossierDeDonnees, setDossierDeDonnees] = useState<string | null>(null);
  useEffect(() => {
    let vivant = true;
    // Un module d'API partiellement simulé (tests) peut ne pas exposer cet appel.
    try {
      const lecture = api.getConfigStats();
      if (lecture && typeof lecture.then === 'function') {
        lecture.then((stats) => { if (vivant && stats?.data_dir) setDossierDeDonnees(stats.data_dir); }).catch(() => undefined);
      }
    } catch {
      /* dossier non affiché */
    }
    return () => { vivant = false; };
  }, []);
  const [error, setError] = useState<string | null>(null);
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'success' | 'error'>('idle');
  // B-198 : distinct de `error`, qui porte aussi les échecs d'enregistrement.
  // Un champ ne se déclare pas en faute parce que le serveur a refusé.
  const [nomEnFaute, setNomEnFaute] = useState(false);
  // Un nom saisi puis abandonné avec « Passer » ne configure pas le profil.
  const profilEnregistre = useRef(false);
  const savingRef = useRef(false);
  const champNomRef = useRef<HTMLInputElement>(null);
  const continueTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [profileForm, setProfileForm] = useState({
    name: '',
    nickname: '',
    company: '',
    role: '',
    email: '',
    location: '',
    context: '',
    address: '',
    siret: '',
    tva_intra: '',
    legal_form: '',
    share_capital: '',
    regime_tva: 'normal' as api.RegimeTva,
  });
  // La remarque attend la fin de la saisie : pas d'alerte à chaque chiffre.
  const [saisieDuSiret, setSaisieDuSiret] = useState(false);
  // P-112 : la facturation se réglait ensuite, par une carte de l'Accueil puis
  // un défilement dans Paramètres. Volet facultatif, replié par défaut.
  const [factureAvecTherese, setFactureAvecTherese] = useState(false);
  const [lectureProfil, setLectureProfil] = useState<'en_cours' | 'terminee' | 'echec'>('en_cours');
  const [tentativeLecture, setTentativeLecture] = useState(0);
  const facturationHorsFormulaire = useRef<Partial<api.UserProfileUpdate>>({});
  const champsModifies = useRef(new Set<keyof typeof profileForm>());
  const choixFacturation = useRef(false);

  function modifierChamp(champ: keyof typeof profileForm, valeur: string) {
    champsModifies.current.add(champ);
    setProfileForm((precedent) => ({ ...precedent, [champ]: valeur }));
  }

  // B-1840 : l'assistant démonte l'étape dès qu'on la quitte. Sans relecture,
  // le retour repart d'un formulaire vide et Continuer écrase la fiche.
  useEffect(() => {
    let vivant = true;
    try {
      const lecture = 'getProfile' in api && typeof api.getProfile === 'function' ? api.getProfile() : null;
      if (lecture && typeof lecture.then === 'function') {
        lecture.then((profil) => {
          if (!vivant) return;
          setLectureProfil('terminee');
          if (!profil) return;
          profilEnregistre.current = !!profil.name;
          facturationHorsFormulaire.current = donneesDeFacturationHorsFormulaire(profil);
          if (!choixFacturation.current && (profil.address || profil.siret || profil.tva_intra)) {
            setFactureAvecTherese(true);
          }
          setProfileForm((prev) => {
            const fusion = {
              name: profil.name || '',
              nickname: profil.nickname || '',
              company: profil.company || '',
              role: profil.role || '',
              email: profil.email || '',
              location: profil.location || '',
              context: profil.context || '',
              address: profil.address || '',
              siret: profil.siret || '',
              tva_intra: profil.tva_intra || '',
              legal_form: profil.legal_form || '',
              share_capital: profil.share_capital || '',
              regime_tva: profil.regime_tva || 'normal',
            };
            for (const champ of champsModifies.current) fusion[champ] = prev[champ] as never;
            return fusion;
          });
        }).catch(() => {
          if (vivant) setLectureProfil('echec');
        });
      } else {
        setLectureProfil('terminee');
      }
    } catch {
      setLectureProfil('echec');
    }
    return () => { vivant = false; };
  }, [tentativeLecture]);

  useEffect(() => () => {
    if (continueTimerRef.current) clearTimeout(continueTimerRef.current);
  }, []);

  async function handleImportClaudeMd() {
    let selected: string | string[] | null;
    try {
      selected = await open({
        multiple: false,
        filters: [{ name: 'Markdown', extensions: ['md'] }],
      });
    } catch (err) {
      // B-773 : le pont natif n'a pas répondu. Son exception (« Cannot read
      // properties of undefined (reading 'invoke') ») n'est pas un message d'écran.
      console.error('Ouverture du sélecteur de fichier impossible:', err);
      setNomEnFaute(false);
      setError('La fenêtre de choix du fichier ne s’est pas ouverte. Redémarre THÉRÈSE, puis réessaie.');
      return;
    }
    try {
      if (selected && typeof selected === 'string') {
        setLoading(true);
        setError(null);
        const importedProfile = await api.importClaudeMd(selected);
        profilEnregistre.current = !!importedProfile.name;
        facturationHorsFormulaire.current = donneesDeFacturationHorsFormulaire(importedProfile);
        setProfileForm((prev) => ({
          name: importedProfile.name || '',
          nickname: importedProfile.nickname || '',
          company: importedProfile.company || '',
          role: importedProfile.role || '',
          email: importedProfile.email || '',
          location: importedProfile.location || '',
          context: importedProfile.context || '',
          address: importedProfile.address || prev.address,
          siret: importedProfile.siret || prev.siret,
          tva_intra: importedProfile.tva_intra || prev.tva_intra,
          legal_form: importedProfile.legal_form || prev.legal_form,
          share_capital: importedProfile.share_capital || prev.share_capital,
          regime_tva: importedProfile.regime_tva || prev.regime_tva,
        }));
      }
    } catch (err) {
      // Le bandeau est partagé : un message qui ne parle pas du nom ne doit pas
      // rester désigné par le champ du nom (le sélecteur de fichier peut échouer
      // avant même que l'import commence).
      setNomEnFaute(false);
      setError(err instanceof Error ? err.message : "Erreur lors de l'import");
    } finally {
      setLoading(false);
    }
  }

  async function handleSaveAndContinue() {
    if (savingRef.current || lectureProfil !== 'terminee') return;
    if (!profileForm.name.trim()) {
      setError('Le nom est obligatoire');
      setSaveState('error');
      setNomEnFaute(true);
      // Audit bêta 27/10 (A2-06) : le message s'affichait hors de vue et rien
      // ne bougeait ; le refus ramène le focus et l'écran sur le champ.
      const champ = champNomRef.current;
      champ?.focus();
      // jsdom (et quelques webviews anciennes) n'ont pas scrollIntoView : le
      // focus suffit alors, le refus ne doit jamais casser le formulaire.
      if (typeof champ?.scrollIntoView === 'function') {
        champ.scrollIntoView({ block: 'center', behavior: 'smooth' });
      }
      return;
    }
    setNomEnFaute(false);

    savingRef.current = true;
    setLoading(true);
    setError(null);
    setSaveState('saving');
    let saved = false;

    try {
      await api.setProfile({
        ...facturationHorsFormulaire.current,
        name: profileForm.name,
        nickname: profileForm.nickname,
        company: profileForm.company,
        role: profileForm.role,
        email: profileForm.email,
        location: profileForm.location,
        context: profileForm.context,
        address: profileForm.address.trim(),
        siret: profileForm.siret.trim(),
        tva_intra: profileForm.tva_intra.trim(),
        // Laissés vides sans y toucher, ils ne changent rien à la fiche.
        ...(profileForm.legal_form.trim() || champsModifies.current.has('legal_form') ? { legal_form: profileForm.legal_form.trim() } : {}),
        ...(profileForm.share_capital.trim() || champsModifies.current.has('share_capital') ? { share_capital: profileForm.share_capital.trim() } : {}),
        ...(champsModifies.current.has('regime_tva') ? { regime_tva: profileForm.regime_tva } : {}),
      });
      saved = true;
      setSaveState('success');
      continueTimerRef.current = setTimeout(() => onNext(true), 650);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors de la sauvegarde');
      setSaveState('error');
    } finally {
      setLoading(false);
      if (!saved) savingRef.current = false;
    }
  }

  function handleSkip() {
    onNext(profilEnregistre.current);
  }

  return (
    <motion.div
      initial={{ opacity: 0, x: 50 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: -50 }}
      transition={{ duration: 0.3 }}
      className="flex h-full min-h-0 flex-col overflow-hidden px-8 py-6"
    >
      <div className="min-h-0 flex-1 overflow-y-auto">
      {/* Header */}
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-accent-tint">
            <User className="h-5 w-5 text-accent" />
          </div>
          <div>
            <h2 className="text-xl font-semibold text-text">Ton profil</h2>
            <p className="text-sm text-text-muted">THÉRÈSE utilisera ces infos pour mieux te répondre</p>
          </div>
        </div>
      </div>

      {/* Info stockage. B-1345 : « ne quittent jamais ta machine » était faux
          avec un service en ligne (le profil accompagne chaque demande), et
          écrit en 12 px. */}
      <p className="text-sm text-text-muted mb-4 px-1">
        Ces informations sont stockées localement{dossierDeDonnees ? ` dans ${dossierDeDonnees}` : ''}. Avec un modèle local, elles restent sur ta machine ; avec un service en ligne, elles accompagnent tes demandes.
      </p>

      {lectureProfil === 'echec' && (
        <Alerte
          className="mb-4"
          titre="Le profil n’a pas pu être lu"
          action={<Button variant="secondary" size="sm" onClick={() => {
            setLectureProfil('en_cours');
            setTentativeLecture((precedente) => precedente + 1);
          }}>Relire le profil</Button>}
        >
          Relis le profil pour conserver les informations déjà enregistrées, ou passe cette étape.
        </Alerte>
      )}

      {/* Form */}
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <FormField label="Nom complet" htmlFor="profile-name" required error={nomEnFaute && error ? error : undefined}>
            <Input
              ref={champNomRef}
              id="profile-name"
              type="text"
              aria-label="Nom complet *"
              aria-required="true"
              value={profileForm.name}
              onChange={(e) => {
                modifierChamp('name', e.target.value);
                setError(null);
                setSaveState('idle');
              }}
              placeholder="Ton nom complet"
              error={nomEnFaute && Boolean(error)}
            />
          </FormField>
          <FormField label="Surnom" htmlFor="profile-nickname">
            <Input
              id="profile-nickname"
              type="text"
              value={profileForm.nickname}
              onChange={(e) => modifierChamp('nickname', e.target.value)}
              placeholder="Ton surnom"
            />
          </FormField>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <FormField label="Entreprise" htmlFor="profile-company">
            <Input
              id="profile-company"
              type="text"
              value={profileForm.company}
              onChange={(e) => modifierChamp('company', e.target.value)}
              placeholder="Ton entreprise"
            />
          </FormField>
          <FormField label="Rôle" htmlFor="profile-role">
            <Input
              id="profile-role"
              type="text"
              value={profileForm.role}
              onChange={(e) => modifierChamp('role', e.target.value)}
              placeholder="Ton rôle"
            />
          </FormField>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <FormField label="Email" htmlFor="profile-email">
            <Input
              id="profile-email"
              type="email"
              value={profileForm.email}
              onChange={(e) => modifierChamp('email', e.target.value)}
              placeholder="ton@email.com"
            />
          </FormField>
          <FormField label="Localisation" htmlFor="profile-location">
            <Input
              id="profile-location"
              type="text"
              value={profileForm.location}
              onChange={(e) => modifierChamp('location', e.target.value)}
              placeholder="Ta ville"
            />
          </FormField>
        </div>

        <FormField
          label="Contexte additionnel"
          htmlFor="profile-context"
          description="Ces informations sont injectées dans le contexte de l'IA pour personnaliser ses réponses."
        >
          <Textarea
            id="profile-context"
            value={profileForm.context}
            onChange={(e) => modifierChamp('context', e.target.value)}
            placeholder="Ex : Je dirige une entreprise de plomberie de 4 personnes. Je veux préparer mes devis et organiser les interventions de la semaine."
            rows={3}
            className="resize-none"
          />
        </FormField>

        <div className="rounded-md border border-border">
          <button
            type="button"
            aria-expanded={factureAvecTherese}
            aria-controls="profile-facturation"
            onClick={() => {
              choixFacturation.current = true;
              setFactureAvecTherese((ouvert) => !ouvert);
            }}
            className="flex min-h-9 w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm font-medium text-text hover:bg-surface-2 focus:outline-none focus:ring-2 focus:ring-ring"
          >
            <Receipt className="h-4 w-4 text-text-muted" aria-hidden="true" />
            <span className="flex-1">Je facture avec THÉRÈSE <span className="font-normal text-text-muted">(facultatif)</span></span>
            <ChevronDown className={`h-4 w-4 text-text-muted transition-transform ${factureAvecTherese ? 'rotate-180' : ''}`} aria-hidden="true" />
          </button>
          {factureAvecTherese && (
            <div id="profile-facturation" className="space-y-4 border-t border-border px-3 py-3">
              <p className="text-sm text-text-muted">
                Ces mentions s’impriment sur tes devis et factures. Tu pourras les modifier dans Paramètres, rubrique Profil.
              </p>
              <FormField label="Adresse (facturation)" htmlFor="profile-address">
                <Input
                  id="profile-address"
                  type="text"
                  value={profileForm.address}
                  onChange={(e) => modifierChamp('address', e.target.value)}
                  placeholder="Numéro, rue, code postal, ville"
                />
              </FormField>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <FormField label="Forme juridique" htmlFor="profile-legal-form" description="EI si tu es entrepreneur individuel, micro-entreprise comprise.">
                  <Input
                    id="profile-legal-form"
                    type="text"
                    value={profileForm.legal_form}
                    onChange={(e) => modifierChamp('legal_form', e.target.value)}
                    placeholder="EI, SARL, SAS…"
                  />
                </FormField>
                <FormField label="Capital social en euros" htmlFor="profile-share-capital" description="Seulement pour une société.">
                  <Input
                    id="profile-share-capital"
                    type="text"
                    inputMode="decimal"
                    value={profileForm.share_capital}
                    onChange={(e) => modifierChamp('share_capital', e.target.value)}
                    placeholder="1 000"
                  />
                </FormField>
                <FormField label="SIRET (requis pour facturer)" htmlFor="profile-siret" error={saisieDuSiret ? undefined : remarqueSiret(profileForm.siret)}>
                  <Input
                    id="profile-siret"
                    type="text"
                    inputMode="numeric"
                    value={profileForm.siret}
                    onFocus={() => setSaisieDuSiret(true)}
                    onBlur={() => setSaisieDuSiret(false)}
                    onChange={(e) => modifierChamp('siret', e.target.value)}
                    placeholder="14 chiffres"
                  />
                </FormField>
                <FormField label="TVA intracommunautaire" htmlFor="profile-tva">
                  <Input
                    id="profile-tva"
                    type="text"
                    value={profileForm.tva_intra}
                    onChange={(e) => modifierChamp('tva_intra', e.target.value)}
                    placeholder="Facultatif"
                  />
                </FormField>
              </div>
              <FormField label="Factures-tu la TVA ?" htmlFor="profile-regime-tva" description="En micro-entreprise, c’est presque toujours non. Ta réponse règle tes devis et la mention légale du PDF.">
                <Select
                  id="profile-regime-tva"
                  value={profileForm.regime_tva}
                  onChange={(e) => modifierChamp('regime_tva', e.target.value)}
                  options={[
                    { value: 'normal', label: 'Oui' },
                    { value: 'franchise', label: 'Non, franchise en base (art. 293 B)' },
                    { value: 'exoneration_formation', label: 'Non, formation professionnelle exonérée' },
                  ]}
                />
              </FormField>
            </div>
          )}
        </div>

        <details>
          <summary className="min-h-9 cursor-pointer py-2 text-sm font-medium text-text">Importer un profil existant</summary>
          <Button variant="ghost" size="sm" onClick={handleImportClaudeMd} disabled={loading || lectureProfil !== 'terminee'}>
            <Upload aria-hidden="true" className="mr-2 h-4 w-4" />
            Importer un profil (THÉRÈSE.md)
          </Button>
        </details>

        {/* Error */}
        {error && !nomEnFaute && <Alerte id="profile-step-erreur" icone={<AlertCircle className="h-4 w-4 text-error" />}>{error}</Alerte>}
        {saveState === 'success' && (
          <div className="flex items-center gap-2 rounded-md border border-success/30 bg-[var(--color-success-tint)] px-3 py-2" role="status">
            <span className="text-sm text-success">Profil enregistré. L’onboarding ne se relancera pas au prochain démarrage.</span>
          </div>
        )}
      </div>

      </div>

      {/* Footer */}
      <div className="mt-6 flex shrink-0 flex-wrap justify-between gap-3 border-t border-border pt-4">
        <Button variant="ghost" onClick={onBack} disabled={loading || saveState === 'success'} data-testid="onboarding-prev-btn">
          Retour
        </Button>
        <div className="flex flex-wrap gap-3 max-[840px]:basis-full">
          <Button variant="ghost" onClick={handleSkip} disabled={loading || lectureProfil === 'en_cours' || saveState === 'success'} data-testid="onboarding-skip-btn">
            Passer
          </Button>
          <Button
            variant="primary"
            onClick={handleSaveAndContinue}
            disabled={loading || lectureProfil !== 'terminee' || saveState === 'success'}
            data-testid="onboarding-next-btn"
          >
            {saveState === 'success'
              ? 'Profil enregistré'
              : lectureProfil === 'en_cours'
                ? 'Lecture du profil…'
                : loading
                  ? (<><Spinner taille="bouton" className="mr-2" />Enregistrement en cours...</>)
                  : 'Continuer'}
          </Button>
        </div>
      </div>
    </motion.div>
  );
}
