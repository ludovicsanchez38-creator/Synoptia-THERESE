import { nomCourtImage } from '../../lib/fournisseurImage';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { usePanelStore } from '../../stores/panelStore';
import {
  AlertCircle,
  Download,
  Image as ImageIcon,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from '../../lib/icones';
import {
  downloadGeneratedImage,
  fetchImageObjectUrl,
  generateImage,
  getImageDownloadUrl,
  getImageStatus,
  listGeneratedImages,
  type ImageProvider,
  type ImageGenerateRequest,
  type ImageProviderStatus,
  type ImageResponse,
} from '../../services/api/images';
import { EVENEMENT_MOTEUR_IMAGES } from '../../services/api/reglagesBot';
import { grantCloudConsent, hasCloudConsent } from '../../lib/consent';
import { useDialogFocusTrap } from '../../hooks/useDialogFocusTrap';
import { usePanneauCouvrant } from '../../hooks/usePanneauCouvrant';
import { useDemoMask } from '../../hooks/useDemoMask';
import { Alerte, Button, Carte, EtatVide, Select, Textarea } from '../ui';
import { Spinner } from '../ui/Spinner';
import { BoutonFermerLePanneau } from './BoutonFermerLePanneau';
import { useRendreLeFocusALaFermeture, useRevelerALApparition } from '../../hooks/useRevelerALApparition';

const PROVIDERS: Array<{ id: ImageProvider; label: string; availability: keyof ImageProviderStatus }> = [
  { id: 'gpt-image-2', label: nomCourtImage('gpt-image-2'), availability: 'openai_available' },
  { id: 'nanobanan-pro', label: nomCourtImage('nanobanan-pro'), availability: 'gemini_available' },
  { id: 'fal-flux-pro', label: nomCourtImage('fal-flux-pro'), availability: 'fal_available' },
];

interface ImageGenerationSnapshot {
  request: Required<Pick<ImageGenerateRequest, 'prompt' | 'provider' | 'size' | 'quality'>>;
  providerLabel: string;
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? 'Date inconnue'
    : date.toLocaleString('fr-FR', { dateStyle: 'medium', timeStyle: 'short' });
}

/** B-814 : le titre de l'alerte nomme ce qui manque ; « indisponible » ne vaut que pour une panne de chargement. */
function titreDeLErreur(contexte: 'load' | 'generation' | null, champ: 'prompt' | 'provider' | null): string {
  if (champ === 'prompt') return 'Description à compléter';
  if (champ === 'provider') return 'Moteur à configurer';
  if (contexte === 'generation') return 'Génération impossible';
  return 'Studio Images indisponible';
}

export function ImagesWorkspaceCanvas({ onClose }: { onClose: () => void }) {
  const { maskText } = useDemoMask();
  const [providerStatus, setProviderStatus] = useState<ImageProviderStatus | null>(null);
  const [images, setImages] = useState<ImageResponse[]>([]);
  const [provider, setProvider] = useState<ImageProvider>('gpt-image-2');
  const moteurManuel = useRef<ImageProvider | null>(null);
  const lectureStatut = useRef(0);
  const [prompt, setPrompt] = useState('');
  const [size, setSize] = useState<'1024x1024' | '1536x1024' | '1024x1536'>('1024x1024');
  const [quality, setQuality] = useState<'low' | 'medium' | 'high'>('medium');
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState(false);
  const [confirmationSnapshot, setConfirmationSnapshot] = useState<ImageGenerationSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorField, setErrorField] = useState<'prompt' | 'provider' | null>(null);
  // B-1032 : le message vit au bas d'une section défilante (part visible 0 en
  // 800 x 800) ; un moteur non configuré donne le focus au geste qui répare.
  const erreurRef = useRevelerALApparition(error, errorField === 'provider' ? 'premier-bouton' : false);
  const [errorContext, setErrorContext] = useState<'load' | 'generation' | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [selected, setSelected] = useState<ImageResponse | null>(null);
  const [imageObjectUrls, setImageObjectUrls] = useState<Record<string, string>>({});
  const [unavailableImageIds, setUnavailableImageIds] = useState<Set<string>>(new Set());
  const generationLocked = useRef(false);
  const dialogRef = useRef<HTMLElement>(null);
  // Hotfix 0.48.1 : isolation seulement quand le panneau RECOUVRE la zone.
  // Revue passe 2 : le clavier reste À LA PAGE en toutes circonstances -
  // le rail et l'en-tête sont actifs, un piège les rendrait inatteignables,
  // et un réarmement au redimensionnement volerait Escape à une modale.
  const estCouvrant = usePanneauCouvrant();
  useDialogFocusTrap(dialogRef, {
    active: true,
    onEscape: onClose,
    isolateBackground: estCouvrant,
    piegeClavier: false,
  });

  // La confirmation d'une action payante remplace le bouton en bas de la colonne
  // scrollable : à 1280×900 elle naissait sous le pli (finding Codex CODEX-09).
  // Elle est amenée à l'écran et, B-1059, reçoit le focus (sur « Annuler ») ;
  // B-1061 : « Annuler » rend le focus à « Préparer la génération ».
  const confirmationRef = useRevelerALApparition(confirmationSnapshot, 'premier-bouton');
  const preparerRef = useRef<HTMLButtonElement>(null);
  useRendreLeFocusALaFermeture(confirmationSnapshot !== null, preparerRef);

  const actualiserStatut = useCallback(async () => {
    const lecture = ++lectureStatut.current;
    const statut = await getImageStatus();
    if (lecture !== lectureStatut.current) return;
    setProviderStatus(statut);
    const disponible = (item: typeof PROVIDERS[number]) => statut[item.availability];
    // B-766 : un moteur choisi dans le Studio reste prioritaire tant qu’il est disponible.
    if (PROVIDERS.some((item) => item.id === moteurManuel.current && disponible(item))) return;
    moteurManuel.current = null;
    const actif = PROVIDERS.find((item) => item.id === statut.active_provider && disponible(item));
    const moteur = actif ?? PROVIDERS.find(disponible);
    if (moteur) setProvider(moteur.id);
  }, []);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    setErrorField(null);
    setErrorContext(null);
    try {
      const [history] = await Promise.all([listGeneratedImages(50), actualiserStatut()]);
      setImages(history.images);
      setSelected((current) => current ?? history.images[0] ?? null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Impossible de charger le studio Images.');
      setErrorContext('load');
    } finally {
      setLoading(false);
    }
  }, [actualiserStatut]);

  useEffect(() => {
    void refresh();
    function suivreReglage() {
      void actualiserStatut().catch(() => {
        // « Actualiser l’historique » permet de réessayer et affiche une erreur si le moteur ne répond toujours pas.
      });
    }
    window.addEventListener(EVENEMENT_MOTEUR_IMAGES, suivreReglage);
    return () => {
      lectureStatut.current += 1;
      window.removeEventListener(EVENEMENT_MOTEUR_IMAGES, suivreReglage);
    };
  }, [actualiserStatut, refresh]);

  // B-756 : `/api/images/download/:id` est protégé par X-Therese-Token.
  // Un `src` nu ne peut pas porter cet en-tête et toutes les vignettes de la
  // 0.72 apparaissaient cassées. Chaque image est donc chargée par fetch
  // authentifié et exposée via une URL objet locale.
  //
  // B-862 : les URL objets vivent dans une table par identifiant. Une
  // génération n'ajoute qu'une image au tableau ; sans cette table, l'effet
  // révoquait puis re-téléchargeait toutes les vignettes (jusqu'à cinquante)
  // à chaque nouvelle image. Seules les images disparues sont révoquées, et
  // tout est révoqué au démontage.
  const vignettesRef = useRef<Map<string, string>>(new Map());
  const vignettesEnCoursRef = useRef<Set<string>>(new Set());
  const idsCourantsRef = useRef<Set<string>>(new Set());
  const demonteRef = useRef(false);

  useEffect(() => {
    const ids = new Set(images.map((image) => image.id));
    idsCourantsRef.current = ids;

    for (const [id, url] of Array.from(vignettesRef.current.entries())) {
      if (!ids.has(id)) {
        URL.revokeObjectURL(url);
        vignettesRef.current.delete(id);
      }
    }
    setImageObjectUrls(Object.fromEntries(vignettesRef.current));
    setUnavailableImageIds((current) => new Set(Array.from(current).filter((id) => ids.has(id))));

    const manquantes = images.filter(
      (image) => !vignettesRef.current.has(image.id) && !vignettesEnCoursRef.current.has(image.id),
    );
    void Promise.all(manquantes.map(async (image) => {
      vignettesEnCoursRef.current.add(image.id);
      try {
        const objectUrl = await fetchImageObjectUrl(getImageDownloadUrl(image.id));
        if (demonteRef.current || !idsCourantsRef.current.has(image.id)) {
          URL.revokeObjectURL(objectUrl);
          return;
        }
        vignettesRef.current.set(image.id, objectUrl);
        setImageObjectUrls((current) => ({ ...current, [image.id]: objectUrl }));
      } catch {
        if (!demonteRef.current && idsCourantsRef.current.has(image.id)) {
          setUnavailableImageIds((current) => new Set(current).add(image.id));
        }
      } finally {
        vignettesEnCoursRef.current.delete(image.id);
      }
    }));
  }, [images]);

  useEffect(() => {
    const vignettes = vignettesRef.current;
    const demonte = demonteRef;
    demonte.current = false;
    return () => {
      demonte.current = true;
      vignettes.forEach((url) => URL.revokeObjectURL(url));
      vignettes.clear();
    };
  }, []);

  const activeProvider = useMemo(
    () => PROVIDERS.find((item) => item.id === provider) ?? PROVIDERS[0],
    [provider],
  );
  const moteurAffiche = confirmationSnapshot?.request.provider ?? provider;

  function choisirMoteur(moteur: ImageProvider) {
    moteurManuel.current = moteur;
    setProvider(moteur);
    setErrorField(null);
    setError(null);
  }

  function requestGeneration() {
    if (prompt.trim().length < 8) {
      setError('Décris le visuel en au moins 8 caractères.');
      setErrorField('prompt');
      setErrorContext(null);
      // Le champ reçoit la frappe sans défiler : le message, amené dans la vue
      // par erreurRef, reste visible (B-1032).
      requestAnimationFrame(() => document.getElementById('image-prompt')?.focus({ preventScroll: true }));
      return;
    }
    if (!providerStatus?.[activeProvider.availability]) {
      setError(`Le moteur ${activeProvider.label} n’est pas configuré.`);
      setErrorField('provider');
      setErrorContext(null);
      // B-1032 : le bouton radio du moteur est désactivé, focus() n'y faisait
      // rien ; erreurRef donne le focus à « Ouvrir les Paramètres ».
      return;
    }
    setError(null);
    setErrorField(null);
    setErrorContext(null);
    setConfirmationSnapshot({
      request: { prompt: prompt.trim(), provider, size, quality },
      providerLabel: activeProvider.label,
    });
  }

  async function confirmGeneration() {
    if (generationLocked.current) return;
    if (!confirmationSnapshot) return;
    const snapshot = confirmationSnapshot;
    const snapshotProvider = PROVIDERS.find((item) => item.id === snapshot.request.provider);
    if (snapshot.request.prompt.trim().length < 8 || !snapshotProvider || !providerStatus?.[snapshotProvider.availability]) {
      setError('L’instantané de génération n’est plus valide. Reprends la préparation.');
      setErrorContext('generation');
      setConfirmationSnapshot(null);
      return;
    }
    generationLocked.current = true;
    setPending(true);
    setConfirmationSnapshot(null);
    setError(null);
    setErrorField(null);
    setErrorContext(null);
    try {
      if (!hasCloudConsent('images', snapshot.request.provider)) {
        grantCloudConsent('images', snapshot.request.provider, [
          'description du visuel', 'format', 'qualité',
        ]);
      }
      const created = await generateImage(snapshot.request);
      setImages((current) => [created, ...current.filter((image) => image.id !== created.id)]);
      setSelected(created);
      setPrompt('');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'La génération a échoué.');
      setErrorContext('generation');
    } finally {
      generationLocked.current = false;
      setPending(false);
    }
  }

  async function saveSelectedImage() {
    if (!selected) return;
    setDownloadError(null);
    try {
      await downloadGeneratedImage(selected.id);
    } catch (reason) {
      setDownloadError(reason instanceof Error ? reason.message : 'L’image n’a pas pu être enregistrée.');
    }
  }

  function markImageUnavailable(imageId: string) {
    const objectUrl = imageObjectUrls[imageId];
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    // B-895 : sortir aussi la vignette de la table, sinon la prochaine
    // génération la remettait à l'écran avec son URL révoquée.
    vignettesRef.current.delete(imageId);
    setImageObjectUrls((current) => {
      const next = { ...current };
      delete next[imageId];
      return next;
    });
    setUnavailableImageIds((current) => new Set(current).add(imageId));
  }

  function renderImagePreview(image: ImageResponse, className: string) {
    const objectUrl = imageObjectUrls[image.id];
    if (objectUrl) {
      return (
        <img
          src={objectUrl}
          alt={maskText(image.prompt)}
          className={className}
          onError={() => markImageUnavailable(image.id)}
        />
      );
    }
    if (unavailableImageIds.has(image.id)) {
      return (
        <div
          role="img"
          aria-label={`Aperçu indisponible : ${maskText(image.prompt)}`}
          className={`${className} grid place-items-center bg-surface-2 p-3 text-center text-sm text-text-muted`}
        >
          <span><ImageIcon className="mx-auto mb-2 h-7 w-7 opacity-40" />Aperçu indisponible</span>
        </div>
      );
    }
    return (
      <div
        role="status"
        aria-label={`Chargement de l’aperçu : ${maskText(image.prompt)}`}
        className={`${className} grid place-items-center bg-surface-2 text-text-muted`}
      >
        <Spinner taille="bouton" />
      </div>
    );
  }

  return (
    <aside ref={dialogRef} role="region" aria-labelledby="images-workspace-title" tabIndex={-1} className="absolute inset-y-0 right-0 z-20 flex h-full w-full flex-col border-l border-border bg-surface-2 shadow-lg sm:w-[calc(100%-48px)] xl:relative xl:w-[62%] xl:min-w-[720px] xl:shadow-none" data-testid="images-workspace-canvas">
      <header className="flex shrink-0 items-start gap-3 border-b border-border bg-surface px-5 py-4 pr-16">
        <span className="grid h-9 w-9 place-items-center rounded-md border border-border bg-domaine-factures-tint text-domaine-factures shadow-sm"><ImageIcon className="h-4 w-4" /></span>
        <div>
          <h2 id="images-workspace-title" data-dialog-autofocus tabIndex={-1} className="text-lg font-bold text-text outline-none">Studio Images</h2>
          <p className="mt-0.5 text-xs text-text-muted">Génération réelle, aperçu local et historique conservé.</p>
        </div>
        <BoutonFermerLePanneau onClose={onClose} nom="Fermer le studio Images" position="right-3 top-3" />
      </header>

      <div className="grid min-h-0 flex-1 lg:grid-cols-[minmax(300px,0.8fr)_minmax(360px,1.2fr)]">
        <section className="overflow-y-auto border-r border-border p-5">
          <h3 className="text-sm font-bold text-text">Nouveau visuel</h3>
          <fieldset disabled={confirmationSnapshot !== null} onChangeCapture={() => setConfirmationSnapshot(null)} className="contents disabled:opacity-70" data-testid="image-generation-fields">
          <label className="mt-4 block text-sm font-semibold text-text">Description
            <Textarea id="image-prompt" aria-label="Description du visuel" error={errorField === 'prompt'} aria-describedby={errorField === 'prompt' ? 'image-generation-error' : undefined} value={prompt} onChange={(event) => { setPrompt(event.target.value); if (errorField === 'prompt') { setError(null); setErrorField(null); } }} rows={6} placeholder="Décris le sujet, la composition, le style et ce qui ne doit pas apparaître…" className="mt-2 font-normal leading-6" />
          </label>

          <fieldset className="mt-4">
            <legend className="text-sm font-semibold text-text">Moteur</legend>
            <div className="mt-2 grid gap-2">
              {PROVIDERS.map((item) => {
                const available = Boolean(providerStatus?.[item.availability]);
                const selectionne = moteurAffiche === item.id;
                const couleurs = selectionne ? 'border-accent bg-accent-tint text-accent' : 'border-border bg-surface text-text-muted';
                const erreurMoteur = errorField === 'provider' && selectionne;
                return (
                  <label key={item.id} className={`flex min-h-9 items-center gap-2 rounded-md border px-3 py-2 text-sm ${couleurs} ${available ? '' : 'opacity-50'}`}>
                    <input id={`image-provider-${item.id}`} type="radio" name="image-provider" value={item.id}
                      checked={selectionne} disabled={!available} aria-invalid={erreurMoteur}
                      aria-describedby={erreurMoteur ? 'image-generation-error' : undefined}
                      onChange={() => choisirMoteur(item.id)} />
                    <span className="font-semibold">{item.label}</span>{' '}
                    <span className="ml-auto text-sm">{available ? 'configuré' : 'non configuré'}</span>
                  </label>
                );
              })}
            </div>
          </fieldset>

          <div className="mt-4 grid grid-cols-2 gap-3">
            <label className="text-sm font-semibold text-text">Format<Select aria-label="Format de l’image" value={size} onChange={(event) => setSize(event.target.value as typeof size)} options={[{ value: '1024x1024', label: 'Carré' }, { value: '1536x1024', label: 'Paysage' }, { value: '1024x1536', label: 'Portrait' }]} className="mt-2 font-normal" /></label>
            <label className="text-sm font-semibold text-text">Qualité<Select aria-label="Qualité de l’image" value={quality} onChange={(event) => setQuality(event.target.value as typeof quality)} options={[{ value: 'low', label: 'Économique' }, { value: 'medium', label: 'Standard' }, { value: 'high', label: 'Haute' }]} className="mt-2 font-normal" /></label>
          </div>

          <div className="mt-4 rounded-md border border-accent-cyan/30 bg-accent-tint p-3 text-sm leading-5 text-accent"><ShieldCheck className="mr-1 inline h-4 w-4" />La demande sera transmise au moteur choisi. Rien ne part avant confirmation.</div>
          </fieldset>
          {error && <Alerte ref={erreurRef} id="image-generation-error" className="mt-3" titre={titreDeLErreur(errorContext, errorField)} icone={<AlertCircle className="h-4 w-4" />} action={errorContext ? <Button type="button" variant="secondary" onClick={() => errorContext === 'load' ? void refresh() : requestGeneration()}>Réessayer</Button> : errorField === 'provider' ? <Button type="button" variant="secondary" onClick={() => usePanelStore.getState().openSettings('services')}>Ouvrir les Paramètres (Services)</Button> : undefined}>{error}</Alerte>}
          {confirmationSnapshot ? <div ref={confirmationRef} className="mt-4" data-testid="image-generation-confirmation"><Alerte ton="attention" titre={`Confirmer la génération avec ${confirmationSnapshot.providerLabel} ?`} action={<div className="flex flex-wrap justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setConfirmationSnapshot(null)}>Annuler</Button><Button type="button" onClick={() => void confirmGeneration()} disabled={pending}>Confirmer et générer</Button></div>}><span className="font-semibold">Prompt : {maskText(confirmationSnapshot.request.prompt)}</span><br />Format {confirmationSnapshot.request.size}, qualité {confirmationSnapshot.request.quality}. Cette action peut consommer un crédit du fournisseur.{!hasCloudConsent('images', confirmationSnapshot.request.provider) ? <> En confirmant ce premier usage cloud, tu consens à transmettre ces données à {confirmationSnapshot.providerLabel}.</> : null}</Alerte></div> : <Button ref={preparerRef} type="button" size="lg" onClick={requestGeneration} disabled={pending || loading} className="mt-4 w-full">{pending ? <Spinner taille="bouton" /> : <Sparkles className="h-4 w-4" />}{pending ? 'Génération en cours…' : 'Préparer la génération'}</Button>}
        </section>

        <section className="min-h-0 overflow-y-auto p-5">
          <div className="flex items-center justify-between gap-3"><div><h3 className="text-sm font-bold text-text">Historique réel</h3><p className="mt-0.5 text-sm text-text-muted">{images.length} image{images.length > 1 ? 's' : ''} chargée{images.length > 1 ? 's' : ''} sur 50 maximum</p></div><Button type="button" variant="secondary" size="icon" onClick={() => void refresh()} disabled={loading} aria-label="Actualiser l’historique"><RefreshCw className={`h-[18px] w-[18px] ${loading ? 'animate-spin' : ''}`} /></Button></div>
          {loading ? <div className="grid min-h-64 place-items-center text-sm text-text-muted" role="status"><Spinner taille="zone" className="mb-2" />Chargement des images…</div> : images.length === 0 ? <EtatVide className="mt-5 grid min-h-64 place-items-center rounded-md border border-dashed border-border bg-surface" titre="Aucune image générée"><ImageIcon className="mx-auto mb-2 h-8 w-8 opacity-40" />Les prochains visuels apparaîtront ici.</EtatVide> : <><div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label="Historique des images">{images.map((image) => <button key={image.id} type="button" aria-pressed={selected?.id === image.id} onClick={() => { setSelected(image); setDownloadError(null); }} className={`overflow-hidden rounded-md border bg-surface text-left transition-colors hover:bg-surface-2 ${selected?.id === image.id ? 'border-accent ring-[3px] ring-ring/30' : 'border-border'}`}>{renderImagePreview(image, 'aspect-square w-full object-cover')}<span className="block truncate px-2 py-2 text-sm font-medium text-text">{maskText(image.prompt)}</span></button>)}</div>{selected && <Carte className="mt-4 p-4" data-testid="selected-generated-image">{renderImagePreview(selected, 'max-h-[420px] min-h-64 w-full rounded-md object-contain')}<div className="mt-3 flex flex-wrap items-start gap-3"><div className="min-w-0 flex-1"><p className="text-sm font-semibold leading-5 text-text">{maskText(selected.prompt)}</p><p className="mt-1 text-sm text-text-muted">{selected.provider} · {formatDate(selected.created_at)}</p></div><Button type="button" variant="secondary" size="lg" onClick={() => void saveSelectedImage()} className="shrink-0"><Download className="h-[18px] w-[18px]" />Enregistrer</Button></div>{downloadError && <Alerte className="mt-3" titre="Enregistrement impossible" action={<Button type="button" variant="secondary" onClick={() => void saveSelectedImage()}>Réessayer</Button>}>{downloadError}</Alerte>}</Carte>}</>}
        </section>
      </div>
    </aside>
  );
}
