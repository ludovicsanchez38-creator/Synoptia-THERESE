// Onglet Profil utilisateur - Paramètres THÉRÈSE
// Extraction depuis SettingsModal.tsx pour modularité

import { useRef, useState } from 'react';
import { User, Upload, Eye, FileText } from '../../lib/icones';
import { Button } from '../ui/Button';
import { Carte, CarteTete } from '../ui/Carte';
import { Etiquette } from '../ui/Etiquette';
import { FormField } from '../ui/FormField';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { Textarea } from '../ui/Textarea';
import { useDemoStore } from '../../stores/demoStore';
import * as api from '../../services/api';
import { erreurIban, ibanCompact, ibanSurPapier } from '../../lib/iban';
import { remarqueSiret } from '../../lib/siret';
import { ConsignesDialog } from './ConsignesDialog';

// Types des props du formulaire profil
export interface ProfileFormData {
  name: string;
  nickname: string;
  company: string;
  role: string;
  email: string;
  location: string;
  address: string;
  siren: string;
  tva_intra: string;
  siret: string;
  code_ape: string;
  nda: string;
  context: string;
  regime_tva: api.RegimeTva;
  legal_form?: string;
  share_capital?: string;
  billing_address?: string;
  // URL de données du nouvel aperçu. Une chaîne vide demande le retrait.
  logo?: string;
  lectureLogo?: boolean;
  // Non renseigné tant que la personne n’a pas touché au champ.
  iban?: string;
}

export interface ProfileTabProps {
  profileForm: ProfileFormData;
  setProfileForm: (form: ProfileFormData | ((prev: ProfileFormData) => ProfileFormData)) => void;
  profile: api.UserProfile | null;
  saving: boolean;
  /**
   * Lot 9 : plus de prop `error`. La coque rend l'erreur, et elle seule : la
   * passer ici la montait une seconde fois, en deux `role="alert"` pour un même
   * message. `setError` reste, elle sert aux remises à zéro.
   */
  setError: (e: string | null) => void;
  onSave: () => void;
  onImport: () => void;
}

export function ProfileTab({
  profileForm,
  setProfileForm,
  profile,
  saving,
  setError,
  onSave: _onSave,
  onImport,
}: ProfileTabProps) {
  const fichierLogo = useRef<HTMLInputElement>(null);
  const apercu = profileForm.logo ?? (profile?.logo_png ? `data:image/png;base64,${profile.logo_png}` : '');
  const demo = useDemoStore(s => s.enabled);
  const iban = profileForm.iban ?? ibanSurPapier(profile?.iban);
  const erreur = demo ? undefined : erreurIban(iban);
  const [saisieIban, setSaisieIban] = useState(false);
  const logoOccupe = saving || profileForm.lectureLogo;

  function choisirLogo(fichier: File) {
    if (!['image/png', 'image/jpeg'].includes(fichier.type) || !fichier.size || fichier.size > 5 * 1024 * 1024) {
      setError('Choisis une image PNG ou JPEG de 5 Mo maximum.');
      return;
    }
    setError(null);
    setProfileForm(prev => ({ ...prev, lectureLogo: true }));
    const lecteur = new FileReader();
    lecteur.onload = () => {
      const logo = String(lecteur.result);
      setProfileForm(prev => prev.lectureLogo ? { ...prev, logo, lectureLogo: false } : prev);
    };
    lecteur.onerror = lecteur.onabort = () => {
      setProfileForm(prev => ({ ...prev, lectureLogo: false }));
      setError('Impossible de lire ce logo. Choisis une autre image.');
    };
    lecteur.readAsDataURL(fichier);
  }

  void _onSave;

  const [consignesOuvertes, setConsignesOuvertes] = useState(false);
  const [saisieDuSiret, setSaisieDuSiret] = useState(false);

  return (
    <div className="space-y-4">
      {consignesOuvertes && <ConsignesDialog onClose={() => setConsignesOuvertes(false)} />}

      <Carte as="section" aria-labelledby="settings-profil-title">
        <CarteTete
          idTitre="settings-profil-title"
          icone={<User className="h-[18px] w-[18px]" />}
          titre="Profil"
          meta="Ce que Thérèse sait de toi pour te répondre juste. Modifiable à tout moment, exportable, effaçable."
          actions={(
            <>
              <Button variant="ghost" size="md" onClick={() => setConsignesOuvertes(true)}>
                <FileText className="mr-2 h-[18px] w-[18px]" />
                Consignes de Thérèse
              </Button>
              <Button variant="secondary" size="md" onClick={onImport}>
                <Upload className="mr-2 h-[18px] w-[18px]" />
                Importer mon identité
              </Button>
            </>
          )}
        />

        {/* `whitespace-normal` : la pilule refuse le retour à la ligne par
            défaut, or ces deux chaînes sont longues (45 caractères pour l'une,
            un nom de longueur inconnue pour l'autre) et déborderaient en petite
            largeur ou en grande taille de police. */}
        <div className="px-4 pb-2">
          {profile ? (
            <Etiquette ton="succes" className="whitespace-normal">
              Profil configuré : {profile.display_name}
            </Etiquette>
          ) : (
            <Etiquette ton="attention" className="whitespace-normal">
              Profil non configuré - Configure ton identité
            </Etiquette>
          )}
        </div>

        {/* Deux colonnes à partir de 1024 px, comme `.grille-2` du socle. La
            gouttière VERTICALE est aussi nécessaire que l'horizontale :
            `FormField` n'espace que l'intérieur d'un champ et n'a aucune marge
            basse, donc sans `gap-y-4` le libellé d'une rangée colle au champ
            de la rangée du dessus. La maquette pose cet espace sur le champ
            (`.champ{margin-bottom:var(--espace-3)}`), ce que `.grille-2` lui
            laisse exprès ; ici c'est la grille qui le porte. */}
        <div className="grid grid-cols-1 min-[1024px]:grid-cols-2 gap-x-4 gap-y-4 px-4 pb-4">
          <FormField label="Nom complet" htmlFor="settings-profile-name" required>
            <Input
              id="settings-profile-name"
              type="text"
              value={profileForm.name}
              onChange={(e) => {
                setProfileForm((prev) => ({ ...prev, name: e.target.value }));
                setError(null);
              }}
              placeholder="Marie Exemple"
            />
          </FormField>
          <FormField label="Surnom" htmlFor="settings-profile-nickname">
            <Input
              id="settings-profile-nickname"
              type="text"
              value={profileForm.nickname}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, nickname: e.target.value }))}
              placeholder="Marie"
            />
          </FormField>
          <FormField label="Entreprise" htmlFor="settings-profile-company">
            <Input
              id="settings-profile-company"
              type="text"
              value={profileForm.company}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, company: e.target.value }))}
              placeholder="Exemple SARL"
            />
          </FormField>
          <FormField label="Rôle" htmlFor="settings-profile-role">
            <Input
              id="settings-profile-role"
              type="text"
              value={profileForm.role}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, role: e.target.value }))}
              placeholder="Entrepreneur IA"
            />
          </FormField>
          <FormField label="Email" htmlFor="settings-profile-email">
            <Input
              id="settings-profile-email"
              type="email"
              value={profileForm.email}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, email: e.target.value }))}
              placeholder="marie@exemple.fr"
            />
          </FormField>
          <FormField label="Localisation" htmlFor="settings-profile-location">
            <Input
              id="settings-profile-location"
              type="text"
              value={profileForm.location}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, location: e.target.value }))}
              placeholder="Manosque, France"
            />
          </FormField>
        </div>

        {/* Hors de la grille, en pleine largeur : sous 1024 px la grille n'a
            qu'une colonne, et un `col-span-2` y créerait une seconde colonne
            implicite qui casserait la mise en page. */}
        <div className="px-4 pb-4">
          <FormField
            label="Ce que Thérèse doit savoir"
            htmlFor="settings-profile-context"
            description="Ces informations sont injectées dans le contexte de l'IA pour personnaliser ses réponses (offres, secteur, projets en cours...)."
          >
            <Textarea
              id="settings-profile-context"
              value={profileForm.context}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, context: e.target.value }))}
              placeholder="Ex : Je dirige une entreprise de plomberie de 4 personnes. Je veux préparer mes devis et organiser les interventions de la semaine."
              rows={3}
              className="resize-none"
            />
          </FormField>
        </div>

        <FormField
          className="px-4 pb-4"
          label="Logo de l’entreprise"
          htmlFor="settings-profile-logo"
          description="Sur tes nouveaux devis, factures et documents Word, Excel et PowerPoint. PNG ou JPEG, 5 Mo maximum."
        >
          <input
            ref={fichierLogo}
            id="settings-profile-logo"
            type="file"
            hidden
            accept="image/png,image/jpeg"
            disabled={logoOccupe}
            onChange={e => {
              const fichier = e.target.files?.[0];
              e.target.value = '';
              if (fichier) choisirLogo(fichier);
            }}
          />
          <div className="flex flex-wrap items-center gap-2">
            {apercu && (
              <span className="rounded-sm border border-border bg-white p-1">
                <img alt="Aperçu du logo" src={apercu} className="h-12 w-28 rounded-sm bg-accent-ink/50 object-contain" />
              </span>
            )}
            <Button type="button" variant="secondary" disabled={logoOccupe}
              aria-describedby="settings-profile-logo-desc" onClick={() => fichierLogo.current?.click()}>
              {apercu ? 'Changer le logo' : 'Choisir un logo'}
            </Button>
            {apercu && (
              <Button type="button" variant="ghost" disabled={logoOccupe} onClick={() => {
                setError(null);
                setProfileForm(prev => ({ ...prev, logo: '' }));
              }}>
                Retirer le logo
              </Button>
            )}
          </div>
        </FormField>
      </Carte>

      {/* Seule occurrence des champs de facturation, éditables. */}
      <Carte as="section" aria-labelledby="settings-emetteur-title">
        <CarteTete
          idTitre="settings-emetteur-title"
          icone={<FileText className="h-[18px] w-[18px]" />}
          titre="Profil émetteur des factures"
          meta="SIRET, TVA, adresse et mentions légales, utilisés sur chaque devis et facture."
        />

        <div className="px-4 pb-4">
          <FormField label="Adresse de l’entreprise ou du siège social" htmlFor="settings-profile-address">
            <Input
              id="settings-profile-address"
              type="text"
              value={profileForm.address}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, address: e.target.value }))}
              placeholder="12 rue de l'Exemple, 04100 Manosque"
            />
          </FormField>
        </div>

        <div className="grid grid-cols-1 min-[1024px]:grid-cols-2 gap-x-4 gap-y-4 px-4 pb-4">
          <FormField label="Forme juridique" htmlFor="settings-profile-legal-form" description="EI pour un entrepreneur individuel, sinon la forme de la société (SAS, SARL…) ou association.">
            <Input id="settings-profile-legal-form" value={profileForm.legal_form ?? ''} onChange={(e) => setProfileForm((prev) => ({ ...prev, legal_form: e.target.value }))} placeholder="EI, SAS, SARL…" />
          </FormField>
          <FormField label="Capital social en euros" htmlFor="settings-profile-share-capital" description="À renseigner pour une société. Sans objet pour une entreprise individuelle.">
            <Input id="settings-profile-share-capital" inputMode="decimal" value={profileForm.share_capital ?? ''} onChange={(e) => setProfileForm((prev) => ({ ...prev, share_capital: e.target.value }))} placeholder="1 000" />
          </FormField>
          <FormField label="Adresse de facturation de l’émetteur" htmlFor="settings-profile-billing-address" description="À renseigner seulement si elle diffère de l’adresse de l’entreprise.">
            <Textarea id="settings-profile-billing-address" value={profileForm.billing_address ?? ''} onChange={(e) => setProfileForm((prev) => ({ ...prev, billing_address: e.target.value }))} />
          </FormField>
          <FormField label="SIREN" htmlFor="settings-profile-siren">
            <Input
              id="settings-profile-siren"
              type="text"
              value={profileForm.siren}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, siren: e.target.value }))}
              placeholder="123 456 789"
            />
          </FormField>
          <FormField label="TVA intracommunautaire" htmlFor="settings-profile-tva">
            <Input
              id="settings-profile-tva"
              type="text"
              value={profileForm.tva_intra}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, tva_intra: e.target.value }))}
              placeholder="FR 00 123 456 789"
            />
          </FormField>
          <FormField label="SIRET (requis pour facturer)" htmlFor="settings-profile-siret" error={saisieDuSiret ? undefined : remarqueSiret(profileForm.siret)}>
            <Input
              id="settings-profile-siret"
              type="text"
              value={profileForm.siret}
              onFocus={() => setSaisieDuSiret(true)}
              onBlur={() => setSaisieDuSiret(false)}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, siret: e.target.value }))}
              placeholder="123 456 789 00010"
            />
          </FormField>
          <FormField label="Code APE / NAF" htmlFor="settings-profile-ape">
            <Input
              id="settings-profile-ape"
              type="text"
              value={profileForm.code_ape}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, code_ape: e.target.value }))}
              placeholder="0000Z"
            />
          </FormField>
        </div>

        <FormField
          className="px-4 pb-4"
          htmlFor="settings-profile-iban"
          label="IBAN pour les virements (facultatif)"
          description={demo
            ? 'Compte masqué en mode démo.'
            : 'Sur les prochaines factures, jamais sur les devis. Vide le champ pour le retirer.'}
          error={saisieIban ? undefined : erreur}
        >
          <Input
            id="settings-profile-iban"
            value={demo ? '' : iban}
            disabled={demo || saving}
            autoComplete="off"
            spellCheck={false}
            className="font-mono"
            onFocus={() => setSaisieIban(true)}
            onChange={e => {
              const valeur = e.target.value;
              setProfileForm(prev => ({ ...prev, iban: valeur }));
              setError(null);
            }}
            onBlur={() => {
              setSaisieIban(false);
              if (!erreur && profileForm.iban !== undefined) {
                setProfileForm(prev => ({ ...prev, iban: ibanSurPapier(ibanCompact(iban)) }));
              }
            }}
          />
        </FormField>

        {/* P-119 : sans régime déclaré, la mention légale (franchise ou
            exonération) ne pouvait pas s'imprimer sur les factures. */}
        <div className="px-4 pb-4">
          <FormField
            label="Régime de TVA"
            htmlFor="settings-profile-regime-tva"
            description="Il choisit la mention légale imprimée quand une facture ne porte aucune TVA."
          >
            <Select
              id="settings-profile-regime-tva"
              value={profileForm.regime_tva}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, regime_tva: e.target.value as api.RegimeTva }))}
              options={[
                { value: 'normal', label: 'Assujetti à la TVA' },
                { value: 'franchise', label: 'Franchise en base (art. 293 B du CGI)' },
                { value: 'exoneration_formation', label: 'Exonéré : formation professionnelle continue (art. 261, 4, 4° a du CGI)' },
              ]}
            />
          </FormField>
        </div>

        <div className="px-4 pb-4">
          <FormField
            label="N° de déclaration d'activité (organisme de formation)"
            htmlFor="settings-profile-nda"
          >
            <Input
              id="settings-profile-nda"
              type="text"
              value={profileForm.nda}
              onChange={(e) => setProfileForm((prev) => ({ ...prev, nda: e.target.value }))}
              placeholder="00 00 00000 00"
            />
          </FormField>
        </div>
      </Carte>

      {/* Mode Démo */}
      <DemoModeSection />
    </div>
  );
}

// Section Mode Démo - masque les données réelles
// Exporté pour que le test de périmètre (B-131) puisse lire ce que la section promet.
export function DemoModeSection() {
  const demoEnabled = useDemoStore((s) => s.enabled);
  const toggleDemo = useDemoStore((s) => s.toggle);
  const isMac = navigator.platform.toUpperCase().indexOf('MAC') >= 0;

  return (
    // Troisième carte de la rubrique, comme « Profil » et « Profil émetteur
    // des factures » : un `h3` laissé ici faisait du mode démo une
    // SOUS-section de la facturation pour qui navigue par titres, les deux
    // autres titres étant passés en `h2` avec `CarteTete`.
    <Carte
      as="section"
      aria-labelledby="settings-demo-title"
      className="space-y-3 pb-4"
      data-testid="mode-demo-section"
    >
      {/* Sans `type`, l'interrupteur valait `submit` ; sans rôle ni nom, le
          lecteur d'écran annonçait « bouton », sans dire quoi ni dans quel
          état. Piste 40 x 24 et curseur 20, comme l'interrupteur du mode
          contributeur. En `actions`, il prend une ligne entière sous le titre
          en dessous de 840 px plutôt que de le comprimer. */}
      <CarteTete
        idTitre="settings-demo-title"
        icone={<Eye className="h-[18px] w-[18px]" />}
        titre="Mode Démo"
        meta="Remplace par des personas fictifs les noms, sociétés et e-mails de tes fiches contacts"
        actions={(
          <button
            type="button"
            role="switch"
            aria-checked={demoEnabled}
            aria-label="Mode démo"
            onClick={toggleDemo}
            className={`relative w-10 h-6 rounded-full transition-colors ${
              demoEnabled ? 'bg-accent' : 'bg-border'
            }`}
          >
            <span
              className={`absolute top-0.5 left-0.5 w-5 h-5 bg-ink-on-fill rounded-full transition-transform ${
                demoEnabled ? 'translate-x-4' : 'translate-x-0'
              }`}
            />
          </button>
        )}
      />

      {/* B-131 : le masque est bâti depuis les fiches contacts (et les projets
          quand une vue les a chargés). Un nom propre qu'aucune fiche ne porte
          lui est invisible, et l'utilisateur qui filme sa démonstration n'avait
          aucun moyen de le savoir : le réglage promettait « les données
          clients », sans dire où la promesse s'arrête. */}
      <p className="px-4 text-sm text-text-muted">
        Ce qui reste en clair : ce que tu as tapé toi-même ailleurs. Un nom de société
        écrit à la main dans le titre d'une tâche ou d'une conversation n'est dans aucune
        fiche contact, donc le masque ne le connaît pas. Relis l'écran avant de filmer.
      </p>

      {demoEnabled && (
        <p role="status" className="px-4 text-sm text-accent-cyan-ink">
          Mode démo actif - {isMac ? '⌘' : 'Ctrl'}⇧D pour basculer
        </p>
      )}
    </Carte>
  );
}
