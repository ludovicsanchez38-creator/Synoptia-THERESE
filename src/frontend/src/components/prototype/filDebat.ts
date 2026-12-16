import type {
  BoardSynthesis, CoutDebat, EvenementDebat, FinDebat, ParticipantDebat, TourDebat,
} from '../../services/api/board';

export const etapesDebat: Record<TourDebat, string> = {
  table: 'Tour de table', 'relance-1': 'Relance 1', 'relance-2': 'Relance 2', synthese: 'Synthèse',
};

export const finsDebat: Record<FinDebat, string> = {
  termine: 'Débat terminé', arret: 'Débat arrêté', plafond: 'Débat arrêté par le contrôle des plafonds',
  erreur: 'Débat en erreur', interrompu: 'Débat interrompu',
};

export interface PlaceDebat extends ParticipantDebat {
  etat: 'table' | 'reflexion' | 'main' | 'parole' | 'absent';
  raison?: string;
}

export type Replique = Extract<EvenementDebat, { texte: string }> & { cout?: CoutDebat };

export function ajouterAuFil(fil: EvenementDebat[], evenement: EvenementDebat): EvenementDebat[] {
  const dernier = fil.at(-1);
  if (dernier?.type === 'fin' || evenement.seq <= fil.length) return fil;
  if (evenement.seq !== fil.length + 1) throw new Error('Une partie du débat manque.');
  if ((evenement.type === 'ouverture') !== !dernier) throw new Error('Ouverture du débat invalide.');
  return [...fil, evenement];
}

/** Même lecture pour le direct et pour la décision rouverte, sans modifier le fil enregistré. */
export function lireDebat(fil: readonly EvenementDebat[]) {
  const ouverture = fil[0];
  if (ouverture?.type !== 'ouverture') throw new Error('Ouverture du débat manquante.');
  const places = ouverture.participants.map<PlaceDebat>(p => ({ ...p, etat: p.present ? 'table' : 'absent' }));
  const parId = new Map(places.map(p => [p.id, p]));
  const ecartes = new Set(places.filter(p => !p.present).map(p => p.id));
  const incidents: Extract<EvenementDebat, { type: 'erreur' }>[] = [];
  const repliques: Replique[] = [];
  const coutsEnAttente = new Map<string, CoutDebat>();
  let tour: TourDebat = 'table';
  let orateur: string | undefined;
  let fin: FinDebat | undefined;
  let synthese: BoardSynthesis | undefined;
  let cout: CoutDebat | undefined;
  let tarifInconnu = places.some(p => !p.tarif_connu);

  for (const e of fil) {
    if (e.type === 'ouverture') continue;
    if (e.type === 'fin') {
      fin = e.raison;
      orateur = undefined;
      for (const p of places) {
        if (p.etat !== 'absent') p.etat = 'table';
        p.raison = undefined;
      }
      break;
    }
    if ('tour' in e && e.tour !== tour) {
      tour = e.tour;
      orateur = undefined;
      coutsEnAttente.clear();
      for (const p of places) {
        if (!ecartes.has(p.id)) p.etat = 'table';
        p.raison = undefined;
      }
    }
    if (e.type === 'cout') {
      // Un appel de main ou une seconde chance compte aussi, même sans réplique.
      cout = e;
      tarifInconnu ||= !e.tarif_connu || e.cout_usd == null;
      coutsEnAttente.set(e.agent, e);
      continue;
    }
    const p = parId.get(e.agent);
    if (e.type === 'animation' || e.type === 'donne_parole' || e.type === 'parole' || e.type === 'intervention') {
      const precedent = orateur && parId.get(orateur);
      if (precedent && precedent.etat === 'parole') precedent.etat = 'table';
      orateur = e.agent;
      if (p) {
        p.etat = 'parole';
        p.raison = undefined;
      }
      if (e.type === 'parole' && e.synthese) {
        // Les premiers fils enregistraient aussi le refus comme une synthèse.
        const refus = 'Je n’ai pas pu produire la synthèse.';
        const ancienRefus = e.texte === refus || e.texte.startsWith(refus + ' Avis manqués : ');
        const disponible = e.synthese_disponible ?? !ancienRefus;
        synthese = disponible ? e.synthese : undefined;
      }
      if ('texte' in e) {
        // Un appel interrompu peut coûter sans produire de texte. Les anciens
        // fils ne signalaient pas que la phrase d’arrêt venait du moteur.
        const annonce = e.type === 'animation' && (
          e.issu_appel === false || (e.issu_appel == null && e.texte === 'Le débat est arrêté.')
        );
        repliques.push(annonce ? { ...e, issu_appel: false } : { ...e, cout: coutsEnAttente.get(e.agent) });
        coutsEnAttente.delete(e.agent);
      }
    } else {
      if (orateur === e.agent) orateur = undefined;
      if (e.type === 'erreur') {
        incidents.push(e);
        if (e.ecarte) ecartes.add(e.agent);
        if (p) p.etat = e.agent === 'therese' ? 'table' : 'absent';
      } else if (p) {
        p.etat = e.type === 'reflexion' ? 'reflexion' : e.levee ? 'main' : 'table';
      }
      if (p) p.raison = e.type === 'main' && e.levee ? e.raison : undefined;
      if (e.type !== 'reflexion') coutsEnAttente.delete(e.agent);
    }
  }
  return { ouverture, places, parId, tour, orateur, fin, incidents, repliques, cout, tarifInconnu, synthese };
}

export const categoriesDebat = [
  'question', 'contexte utile', 'profil local utile', 'résultats web',
  'avis des autres conseillers', 'interventions du dirigeant',
] as const;
