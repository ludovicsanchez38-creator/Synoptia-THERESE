import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { listActivities, type ContactResponse } from '../../services/api';
import {
  importerTranscriptionRendezVous, lireDestinationSynthese, proposerSyntheseRendezVous, saisirNoteDatee,
} from '../../services/api/meetingNotes';
import { useContactsStore } from '../../stores/contactsStore';
import { useCRMStore } from '../../stores/crmStore';
import { CRMPanel } from './CRMPanel';

const fiche: ContactResponse = {
  id: 'atelier', first_name: null, last_name: null, company: 'Pompes Exemple', email: null,
  phone: null, address: null, notes: null, tags: null, source: null, stage: 'contact',
  score: 50, last_interaction: null, created_at: '2026-11-29T10:00:00',
  updated_at: '2026-11-29T10:00:00',
};

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api')>()),
  listProjects: vi.fn().mockResolvedValue([]),
  listActivities: vi.fn().mockResolvedValue([]),
}));
vi.mock('../../services/api/prestations', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/prestations')>()),
  listerLesPrestations: vi.fn().mockResolvedValue([]),
}));
vi.mock('../../services/api/meetingNotes', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/meetingNotes')>()),
  importerTranscriptionRendezVous: vi.fn().mockResolvedValue('Débit de 20 m³/h, essai jeudi.'),
  lireDestinationSynthese: vi.fn(),
  proposerSyntheseRendezVous: vi.fn(),
  saisirNoteDatee: vi.fn(),
}));
vi.mock('../../services/api/voice', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api/voice')>()),
  resolveUseLocalForTranscription: vi.fn().mockResolvedValue(true),
  transcribeLocalAudio: vi.fn().mockResolvedValue('Pompe bruyante à 4 bar.'),
  transcribeCloudAudio: vi.fn().mockResolvedValue('Conduite à contrôler.'),
}));

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(saisirNoteDatee).mockReset();
  localStorage.clear();
  useCRMStore.setState({ projects: [], activeTab: 'activities' });
  useContactsStore.setState({
    contacts: [fiche], selectedContactId: fiche.id, truncated: false, loaded: true,
    fetchContacts: vi.fn().mockResolvedValue(undefined),
  });
});

async function ouvrirLaSaisie() {
  render(<CRMPanel standalone />);
  fireEvent.click(await screen.findByRole('button', { name: 'Note après rendez-vous ou appel' }));
  return within(screen.getByRole('dialog', { name: 'Note après rendez-vous ou appel' }));
}

it('importe la source Teams, attend la validation et affiche le jour de la visite', async () => {
  vi.mocked(saisirNoteDatee).mockImplementationOnce(async (id, note) => {
    const activite = {
      id, contact_id: fiche.id, type: 'note', title: note.titre, description: note.texte,
      date_metier: note.date, prochaines_etapes: note.prochaines_etapes,
      extra_data: null, created_at: '2026-12-01T10:00:00Z',
    };
    vi.mocked(listActivities).mockResolvedValueOnce([activite]);
    return activite;
  });
  const dialogue = await ouvrirLaSaisie();
  expect(dialogue.getByText('Pompes Exemple')).toBeVisible();
  const fichier = new File(['WEBVTT'], 'atelier.vtt', { type: 'text/vtt' });
  fireEvent.change(dialogue.getByLabelText('Importer une transcription Teams (.vtt, .docx)'), { target: { files: [fichier] } });
  expect(await dialogue.findByText('Débit de 20 m³/h, essai jeudi.')).toBeVisible();
  expect(importerTranscriptionRendezVous).toHaveBeenCalledWith(fichier, expect.any(AbortSignal));
  expect(saisirNoteDatee).not.toHaveBeenCalled();
  fireEvent.change(dialogue.getByLabelText('Jour de l’échange'), { target: { value: '2026-11-26' } });
  fireEvent.change(dialogue.getByLabelText('Titre'), { target: { value: 'Visite de l’atelier' } });
  fireEvent.change(dialogue.getByLabelText('Résumé'), { target: { value: 'Essai à refaire.' } });
  fireEvent.change(dialogue.getByLabelText('Informations techniques'), { target: { value: 'Débit de 20 m³/h.' } });
  fireEvent.change(dialogue.getByLabelText('Prochaines étapes'), { target: { value: 'Réserver le banc.\n\nConfirmer au client.' } });
  fireEvent.click(dialogue.getByRole('button', { name: 'Enregistrer la note' }));
  await waitFor(() => expect(saisirNoteDatee).toHaveBeenCalledWith(expect.any(String), {
    fiche_id: 'atelier', date: '2026-11-26', titre: 'Visite de l’atelier',
    texte: 'Essai à refaire.\n\nInformations techniques\nDébit de 20 m³/h.',
    prochaines_etapes: ['Réserver le banc.', 'Confirmer au client.'],
  }));
  await waitFor(() => expect(screen.getByText('Visite de l’atelier')).toBeVisible());
  expect(screen.getByText('26 novembre 2026')).toBeVisible();
  expect(screen.getByText('Réserver le banc.')).toBeVisible();
});

it('transcrit le fichier audio localement sur un clic et propose un rappel facultatif', async () => {
  const { transcribeLocalAudio, transcribeCloudAudio } = await import('../../services/api/voice');
  vi.mocked(saisirNoteDatee).mockRejectedValueOnce(new Error('Échec simulé.'));
  const dialogue = await ouvrirLaSaisie();
  const fichier = new File(['audio'], 'compte-rendu.wav', { type: 'audio/wav' });
  fireEvent.change(dialogue.getByLabelText('Importer mon compte rendu audio'), { target: { files: [fichier] } });
  expect(transcribeLocalAudio).not.toHaveBeenCalled();
  fireEvent.click(await dialogue.findByRole('button', { name: 'Transcrire sur cet ordinateur' }));
  expect(await dialogue.findByText('Pompe bruyante à 4 bar.')).toBeVisible();
  expect(transcribeLocalAudio).toHaveBeenCalledWith(fichier, fichier.name, expect.any(AbortSignal));
  expect(transcribeCloudAudio).not.toHaveBeenCalled();
  fireEvent.change(dialogue.getByLabelText('Titre'), { target: { value: 'Appel de suivi' } });
  fireEvent.change(dialogue.getByLabelText('Résumé'), { target: { value: 'Contrôler le bruit.' } });
  fireEvent.change(dialogue.getByLabelText('Prochaines étapes'), { target: { value: 'Appeler le bureau d’études.' } });
  const rappel = dialogue.getByRole('checkbox', { name: 'Créer aussi une tâche de rappel' });
  expect(rappel).not.toBeChecked();
  fireEvent.click(rappel);
  expect(dialogue.getByLabelText('Titre du rappel')).toHaveValue('Appeler le bureau d’études.');
  fireEvent.change(dialogue.getByLabelText('Jour du rappel'), { target: { value: '2026-12-03' } });
  fireEvent.click(dialogue.getByRole('button', { name: 'Enregistrer la note et le rappel' }));
  expect(await dialogue.findByRole('alert')).toHaveTextContent('Échec simulé.');
  expect(dialogue.getByLabelText('Résumé')).toHaveValue('Contrôler le bruit.');
  expect(vi.mocked(saisirNoteDatee).mock.calls[0]?.[1].rappel).toEqual({
    titre: 'Appeler le bureau d’études.', date: '2026-12-03',
  });
});

it('nomme Groq avant de demander l’accord et attend le geste d’envoi de l’audio', async () => {
  const { resolveUseLocalForTranscription, transcribeCloudAudio, transcribeLocalAudio } = await import('../../services/api/voice');
  vi.mocked(resolveUseLocalForTranscription).mockResolvedValue(false);
  try {
    const dialogue = await ouvrirLaSaisie();
    const fichier = new File(['audio'], 'rapport.wav', { type: 'audio/wav' });
    fireEvent.change(dialogue.getByLabelText('Importer mon compte rendu audio'), { target: { files: [fichier] } });
    expect(await dialogue.findByText('L’audio sera envoyé à Groq pour transcription.')).toBeVisible();
    expect(dialogue.queryByRole('button', { name: 'Envoyer à Groq et transcrire' })).not.toBeInTheDocument();
    expect(transcribeCloudAudio).not.toHaveBeenCalled();
    fireEvent.click(dialogue.getByRole('button', { name: 'Autoriser l’envoi de l’audio à Groq' }));
    expect(transcribeCloudAudio).not.toHaveBeenCalled();
    fireEvent.click(dialogue.getByRole('button', { name: 'Envoyer à Groq et transcrire' }));
    expect(await dialogue.findByText('Conduite à contrôler.')).toBeVisible();
    expect(transcribeCloudAudio).toHaveBeenCalledWith(fichier, fichier.name, expect.any(AbortSignal));
    expect(transcribeLocalAudio).not.toHaveBeenCalled();
  } finally {
    vi.mocked(resolveUseLocalForTranscription).mockResolvedValue(true);
  }
});

it('demande confirmation pour la synthèse cloud et joint le croquis uniquement avec la note relue', async () => {
  vi.mocked(lireDestinationSynthese).mockResolvedValue({ destination: 'destination', fournisseur: 'openai', libelle: null });
  vi.mocked(proposerSyntheseRendezVous).mockResolvedValue({
    resume: 'Refaire l’essai jeudi.', technique: 'Débit de 20 m³/h.', prochaines_etapes: ['Réserver le banc.'],
  });
  vi.mocked(saisirNoteDatee).mockImplementationOnce(async (id, note) => ({
    id, contact_id: fiche.id, type: 'note', title: note.titre, description: note.texte, extra_data: null,
    created_at: '2026-12-01T10:00:00Z', avec_illustration: true,
  }));
  const dialogue = await ouvrirLaSaisie();
  const confirmation = () => dialogue.getByRole('alertdialog', { name: 'Envoyer la transcription à OpenAI ?' });
  await dialogue.findByText('Transcription sur cet ordinateur.');
  fireEvent.change(dialogue.getByLabelText('Importer une transcription Teams (.vtt, .docx)'), {
    target: { files: [new File(['WEBVTT'], 'atelier.vtt', { type: 'text/vtt' })] },
  });
  const proposer = await dialogue.findByRole('button', { name: 'Proposer une synthèse' });
  fireEvent.click(proposer);
  await dialogue.findByRole('alertdialog');
  expect(proposerSyntheseRendezVous).not.toHaveBeenCalled();
  fireEvent.click(within(confirmation()).getByRole('button', { name: 'Annuler' }));
  expect(proposerSyntheseRendezVous).not.toHaveBeenCalled();
  fireEvent.click(dialogue.getByRole('button', { name: 'Proposer une synthèse' }));
  await dialogue.findByRole('alertdialog');
  fireEvent.click(within(confirmation()).getByRole('button', { name: 'Autoriser et envoyer' }));
  const proposition = await dialogue.findByRole('region', { name: 'Proposition de synthèse' });
  expect(proposerSyntheseRendezVous).toHaveBeenCalledWith(
    'Débit de 20 m³/h, essai jeudi.', 'destination', expect.any(AbortSignal),
  );
  expect(dialogue.getByLabelText('Résumé')).toHaveValue('');
  expect(saisirNoteDatee).not.toHaveBeenCalled();
  fireEvent.click(within(proposition).getByRole('button', { name: 'Reprendre la proposition' }));
  expect(dialogue.getByLabelText('Informations techniques')).toHaveValue('Débit de 20 m³/h.');
  expect(dialogue.getByLabelText('Prochaines étapes')).toHaveValue('Réserver le banc.');
  expect(dialogue.getByRole('checkbox', { name: 'Créer aussi une tâche de rappel' })).not.toBeChecked();
  fireEvent.change(dialogue.getByLabelText('Résumé'), { target: { value: 'Refaire l’essai vendredi.' } });
  fireEvent.change(dialogue.getByLabelText('Titre'), { target: { value: 'Visite atelier' } });
  const croquis = new File(['image'], 'croquis.png', { type: 'image/png' });
  fireEvent.change(dialogue.getByLabelText('Joindre une photo ou un croquis'), { target: { files: [croquis] } });
  fireEvent.click(dialogue.getByRole('button', { name: 'Enregistrer la note' }));
  await waitFor(() => expect(saisirNoteDatee).toHaveBeenCalledWith(
    expect.any(String),
    expect.objectContaining({ texte: 'Refaire l’essai vendredi.\n\nInformations techniques\nDébit de 20 m³/h.' }),
    croquis,
  ));
});
