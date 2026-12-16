import { useId, useLayoutEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronUp, CircleMinus, Ellipsis, Hand, Speech } from '../../lib/icones';
import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';
import { CharacterPortrait } from '../prototype/DecisionMissionPrototype';
import { Button } from '../ui/Button';
import './SalleDebat.css';

export type PlaceSalle = {
  id: string;
  personnage: string;
  modele: string;
  fournisseur: string;
  etat: 'table' | 'reflexion' | 'main' | 'parole' | 'absent';
  raison?: string | null;
};

const ROLES = ['therese', 'analyst', 'strategist', 'devil', 'pragmatic', 'visionary'];
const VOUS: PlaceSalle = { id: 'vous', personnage: 'Vous', modele: '', fournisseur: '', etat: 'table' };
const ETATS = {
  table: { texte: 'À table', signe: null },
  reflexion: { texte: 'Réfléchit', signe: Ellipsis },
  main: { texte: 'Main levée', signe: Hand },
  parole: { texte: 'A la parole', signe: Speech },
  absent: { texte: 'Absent', signe: CircleMinus },
};

function motif(place: PlaceSalle) {
  return place.etat === 'main' ? place.raison : null;
}

function nomPlace(place: PlaceSalle) {
  if (place.id === 'vous' && place.etat === 'parole') return 'Vous avez la parole';
  return [
    place.personnage, place.modele, libelleDuFournisseur(place.fournisseur),
    ETATS[place.etat].texte, motif(place),
  ].filter(Boolean).join(', ');
}

// Le bouton suivant reçoit le focus dès l’appui. Garder le détail affiché
// jusqu’au relâchement évite de déplacer ce bouton sous le pointeur, même
// si la main se baisse entre-temps. Les places continuent à suivre le fil.
function useDetailPendantAppui(place?: PlaceSalle) {
  const [appui, retenir] = useState<PlaceSalle>();
  const detail = appui ?? place;

  useLayoutEffect(() => {
    if (!detail) return;
    const debut = () => retenir(detail);
    const fin = () => retenir(undefined);
    document.addEventListener('pointerdown', debut, true);
    document.addEventListener('pointerup', fin, true);
    document.addEventListener('pointercancel', fin, true);
    window.addEventListener('blur', fin);
    return () => {
      document.removeEventListener('pointerdown', debut, true);
      document.removeEventListener('pointerup', fin, true);
      document.removeEventListener('pointercancel', fin, true);
      window.removeEventListener('blur', fin);
    };
  }, [detail]);

  return detail;
}

/** La place manque aussi dans le volet d'une grande fenêtre.
 * Seul un changement de format rétablit le repli automatique. */
function useOuvertureSalle() {
  const cadre = useRef<HTMLElement>(null);
  const [ouverte, choisir] = useState(true);

  useLayoutEffect(() => {
    const element = cadre.current;
    if (!element) return;
    let compact: boolean | undefined;
    const mesurer = () => {
      const largeur = element.clientWidth;
      if (!largeur) return;
      // Une salle ouverte peut faire apparaître la barre de défilement du volet.
      // Garder 20 px de marge au repli évite une alternance à chaque mesure.
      const seuil = compact === false ? 380 : 400;
      const manqueDePlace = largeur < seuil || window.innerHeight < 760;
      if (compact !== manqueDePlace) {
        compact = manqueDePlace;
        choisir(!compact);
      }
    };
    mesurer();
    const observation = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(mesurer) : null;
    observation?.observe(element);
    window.addEventListener('resize', mesurer);
    return () => {
      observation?.disconnect();
      window.removeEventListener('resize', mesurer);
    };
  }, []);

  return { cadre, ouverte, choisir };
}

export function SalleDebat({
  places, onOuvrirFiche, vousParlez = false, ficheOuverte,
}: {
  places: readonly PlaceSalle[];
  vousParlez?: boolean;
  ficheOuverte?: { place: string; panneau: string };
  onOuvrirFiche: (id: string) => void;
}) {
  const liste = useId();
  const { cadre, ouverte, choisir } = useOuvertureSalle();
  const [survol, survoler] = useState<string | null>(null);
  const [focus, cibler] = useState<string | null>(null);
  const [sansDecor, masquerDecor] = useState(false);
  const [sansAtlas, masquerPortraits] = useState(false);
  const Chevron = ouverte ? ChevronUp : ChevronDown;
  // L'index de l'atlas appartient au rôle, jamais à l'ordre d'arrivée des avis.
  const dirigeant: PlaceSalle = vousParlez ? { ...VOUS, etat: 'parole' } : VOUS;
  const participants = [...places, dirigeant];
  const detail = useDetailPendantAppui(participants.find(p => p.id === (survol ?? focus)));

  return (
    <section ref={cadre} className="salle-debat" aria-label="Salle du débat">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-1">
        <span className="font-semibold">Participants</span>
        <Button
          type="button" size="sm" variant="ghost" className="gap-1"
          aria-expanded={ouverte} aria-controls={liste}
          onClick={() => choisir(!ouverte)}
        >
          {ouverte ? 'Replier la salle' : 'Voir la salle'}
          <Chevron size={16} aria-hidden="true" />
        </Button>
      </div>
      <div className="salle-cadre" data-ouverte={ouverte}>
        {/* Les six portraits sont des fonds CSS. Une seule image signale leur échec. */}
        <img hidden alt="" src="/prototype/therese-character-atlas-v1.png" onError={() => masquerPortraits(true)} />
        {ouverte && !sansDecor && (
          <picture>
            <source media="(max-width: 820px)" srcSet="/board/table-mobile.webp" />
            <img
              src="/board/table.webp" alt="" decoding="async" draggable={false}
              onError={() => masquerDecor(true)}
            />
          </picture>
        )}
        <ul id={liste} aria-label="Participants">
          {participants.map(place => {
            const { id, personnage, etat } = place;
            const { texte, signe: Signe } = ETATS[etat];
            const index = ROLES.indexOf(id);
            const medaillon = id === 'vous' || (!sansAtlas && index >= 0);
            return (
              <li key={id} data-place={id} data-etat={etat}>
                <button
                  type="button" aria-label={nomPlace(place)}
                  aria-expanded={ficheOuverte?.place === id}
                  aria-controls={ficheOuverte?.place === id ? ficheOuverte.panneau : undefined}
                  onClick={() => onOuvrirFiche(id)}
                  onMouseEnter={() => survoler(id)}
                  onMouseLeave={() => survoler(null)}
                  onFocus={() => { cibler(id); survoler(null); }}
                  onBlur={() => cibler(null)}
                >
                  {medaillon && (
                    <span className="salle-medaillon">
                      {index >= 0
                        ? <CharacterPortrait index={index} className="size-full rounded-full" />
                        : <span>{personnage}</span>}
                      {Signe && <Signe size={20} aria-hidden="true" />}
                    </span>
                  )}
                  {id === 'vous' ? (
                    vousParlez && <span className="salle-legende"><span>Avez la parole</span></span>
                  ) : (
                    <span className="salle-legende">
                      <strong>{personnage}</strong>
                      <span>
                        {!medaillon && Signe && <Signe className="mr-1 inline-block" size={14} aria-hidden="true" />}
                        {texte}
                      </span>
                    </span>
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      </div>
      {detail && (
        <p aria-hidden="true" className="salle-detail">
          <strong className="text-text">{detail.personnage}</strong>
          {detail.id === 'vous'
            ? (detail.etat === 'parole' ? ' avez la parole' : ' · À table')
            : <> · {detail.modele} ({libelleDuFournisseur(detail.fournisseur)}) · {ETATS[detail.etat].texte}</>}
          {motif(detail) && <span className="block text-text">{motif(detail)}</span>}
        </p>
      )}
    </section>
  );
}
