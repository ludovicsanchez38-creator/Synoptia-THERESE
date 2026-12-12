/** 17 octies (0.91) : un bloc ```questions devient une carte ; sans bloc, rien ne change. */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { EVENEMENT_REPONDRE_QUESTIONS } from '../../lib/questionsTherese';
import { MessageBubble } from './MessageBubble';

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, downloadSkillFile: vi.fn(), fetchImageObjectUrl: vi.fn() };
});

const BLOC = 'Il me faut une précision.\n\n```questions\n[{"intitule": "Quel format ?", "choix": ["Word", "PowerPoint", "Excel"]}]\n```';

function messageAssistant(contenu: string) {
  useChatStore.setState({ conversations: [], currentConversationId: null });
  useChatStore.getState().createConversation();
  const id = useChatStore.getState().addMessage({ role: 'assistant', content: contenu });
  return useChatStore.getState().currentConversation()!.messages.find((m) => m.id === id)!;
}

const ecouteur = vi.fn();
afterEach(() => { window.removeEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur); ecouteur.mockReset(); });

it('affiche la carte à la place du bloc, et un clic envoie la réponse', () => {
  window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur);
  render(<MessageBubble message={messageAssistant(BLOC)} />);
  expect(screen.getByRole('group', { name: 'Questions de THÉRÈSE' })).toBeInTheDocument();
  expect(screen.getByText('Il me faut une précision.')).toBeInTheDocument();
  expect(screen.queryByText(/"intitule"/)).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Excel' }));
  expect(ecouteur).toHaveBeenCalledTimes(1);
  expect((ecouteur.mock.calls[0][0] as CustomEvent<string>).detail).toBe('Excel');
});

it('sans bloc questions, le message s’affiche comme avant', () => {
  render(<MessageBubble message={messageAssistant('1. Quel format ?\n2. Quel titre ?')} />);
  expect(screen.queryByRole('group', { name: 'Questions de THÉRÈSE' })).toBeNull();
  expect(screen.getByText('Quel format ?')).toBeInTheDocument();
});

it('0.91 (Karim) : un bloc questions vide ne montre ni carte ni code, et le gras se rend', () => {
  const { container } = render(<MessageBubble message={messageAssistant(
    'Voici les infos demandées.\n\n```questions\n{"questions": []}\n```\n\nJ’ai préparé le classeur **Planning**.',
  )} />);
  expect(screen.queryByRole('group', { name: 'Questions de THÉRÈSE' })).toBeNull();
  expect(screen.queryByText(/"questions"/)).toBeNull();
  expect(container.querySelector('pre')).toBeNull();
  expect(container.querySelector('strong')?.textContent).toBe('Planning');
});

it('la carte se fige quand la conversation a continué', () => {
  const message = messageAssistant(BLOC);
  useChatStore.getState().addMessage({ role: 'user', content: 'Word' });
  render(<MessageBubble message={message} />);
  expect(screen.getByRole('button', { name: 'Word' })).toBeDisabled();
});

it('pendant le flux, le bloc en cours d’écriture ne s’affiche pas en JSON brut', () => {
  const message = { ...messageAssistant(BLOC), isStreaming: true };
  render(<MessageBubble message={message} />);
  expect(screen.getByText('Il me faut une précision.')).toBeInTheDocument();
  expect(screen.queryByText(/intitule/)).toBeNull();
});

it('le bouton Copier rend les questions en texte lisible, jamais le JSON du bloc', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  render(<MessageBubble message={messageAssistant(BLOC)} />);
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: /copier/i })); });
  expect(writeText).toHaveBeenCalledWith('Il me faut une précision.\n\n- Quel format ? (Word, PowerPoint, Excel)');
});

it('copie sans interprétation le JSON fourni par l’utilisateur avec ses sources', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  const exemple = '- Emplacement réservé [sources/stand.md]\n\n```json\n'
    + '{"questions":[{"intitule":"Où ?","choix":["Adresse","Nom"]}]}\n```';
  const message = { ...messageAssistant(exemple), role: 'user' as const };
  render(<MessageBubble message={message} />);
  expect(screen.queryByRole('group', { name: 'Questions de THÉRÈSE' })).toBeNull();
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: /copier/i })); });
  expect(writeText).toHaveBeenCalledWith(exemple);
});

it('attend la réponse dans le fil avant d’annoncer son envoi et rend les choix si elle est retirée', () => {
  window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur);
  render(<MessageBubble message={messageAssistant(BLOC)} />);
  const choix = screen.getByRole('button', { name: 'Excel' });
  fireEvent.click(choix);
  expect(ecouteur).toHaveBeenCalledTimes(1);
  expect(screen.queryByText('Réponses envoyées')).toBeNull();
  expect(choix).toBeEnabled();

  let id = '';
  act(() => { id = useChatStore.getState().addMessage({ role: 'user', content: 'Excel' }); });
  expect(screen.getByText('Réponses envoyées')).toBeInTheDocument();
  expect(choix).toBeDisabled();
  act(() => useChatStore.getState().removeMessage(id));
  expect(screen.queryByText('Réponses envoyées')).toBeNull();
  expect(choix).toBeEnabled();
});

it('ne confond pas la réponse de la carte et un autre message envoyé à sa place', () => {
  window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur);
  render(<MessageBubble message={messageAssistant(BLOC)} />);
  const choix = screen.getByRole('button', { name: 'Excel' });
  fireEvent.click(choix);
  act(() => { useChatStore.getState().addMessage({ role: 'user', content: 'Finalement, un PDF.' }); });
  expect(choix).toBeDisabled();
  expect(screen.queryByText('Réponses envoyées')).toBeNull();
  expect(screen.getByText(/La conversation a continué/)).toBeInTheDocument();
});

it('laisse Jeanne répondre à la question complète de Qwen malgré un objet vide à la fin', async () => {
  const contenu = '```questions\n{"questions":[{"intitule":"Qui utilisera le résultat ?",'
    + '"choix":["Moi seule","Moi et mon équipe","Moi et des partenaires","Autre"]},{}]}\n```';
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur);
  render(<MessageBubble message={messageAssistant(contenu)} />);
  await waitFor(() => expect(screen.getByText('Qui utilisera le résultat ?')).toBeVisible());
  expect(screen.queryByText(/"intitule"/)).toBeNull();
  for (const nom of ['Moi seule', 'Moi et mon équipe', 'Moi et des partenaires', 'Autre']) {
    expect(screen.getByRole('button', { name: nom })).toBeEnabled();
  }
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Copier le message' })); });
  expect(writeText).toHaveBeenCalledWith(
    '- Qui utilisera le résultat ? (Moi seule, Moi et mon équipe, Moi et des partenaires, Autre)',
  );
  fireEvent.click(screen.getByRole('button', { name: 'Moi et mon équipe' }));
  expect(ecouteur).toHaveBeenCalledTimes(1);
  expect((ecouteur.mock.calls[0][0] as CustomEvent<string>).detail).toBe('Moi et mon équipe');
});

it('présente les cinq choix d’Éric malgré la faute de Qwen dans le nom du champ', async () => {
  const contenu = 'Bien noté.\n\n```questions\n{"questions":[{"intitute":"Sous quel format se présentent vos comptes rendus ?",'
    + '"choix":["PDF","Word","E-mail","Notes","Autre"]}]}\n```\n\nUn compte rendu récent.';
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur);
  render(<MessageBubble message={messageAssistant(contenu)} />);
  await waitFor(() => expect(screen.getByText('Sous quel format se présentent vos comptes rendus ?')).toBeVisible());
  expect(screen.queryByText(/"intitute"/)).toBeNull();
  for (const nom of ['PDF', 'Word', 'E-mail', 'Notes', 'Autre']) {
    expect(screen.getByRole('button', { name: nom })).toBeEnabled();
  }
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Copier le message' })); });
  expect(writeText).toHaveBeenCalledWith(
    'Bien noté.\n\nUn compte rendu récent.\n\n- Sous quel format se présentent vos comptes rendus ? (PDF, Word, E-mail, Notes, Autre)',
  );
  fireEvent.click(screen.getByRole('button', { name: 'Word' }));
  expect(ecouteur).toHaveBeenCalledTimes(1);
  expect((ecouteur.mock.calls[0][0] as CustomEvent<string>).detail).toBe('Word');
});

it('laisse Camille choisir le format et remplir les deux champs malgré « intitue » de Qwen', async () => {
  const contenu = 'Il me manque quelques précisions.\n\n```questions\n' + JSON.stringify({
    questions: [
      { intitue: 'Quel format de fichier ?', choix: ['Word (DOCX)', 'PowerPoint (PPTX)', 'Excel (XLSX)'] },
      { intitue: 'Quel est le sujet du document ? (contenu, objectif)' },
      { intitue: 'Quel titre donner au document ?' },
    ],
  }) + '\n```';
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur);
  render(<MessageBubble message={messageAssistant(contenu)} />);
  await waitFor(() => expect(screen.getByRole('group', { name: 'Questions de THÉRÈSE' })).toBeVisible());
  expect(screen.queryByText(/"intitue"/)).toBeNull();
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Copier le message' })); });
  expect(writeText).toHaveBeenCalledWith(
    'Il me manque quelques précisions.\n\n- Quel format de fichier ? (Word (DOCX), PowerPoint (PPTX), Excel (XLSX))'
    + '\n- Quel est le sujet du document ? (contenu, objectif)\n- Quel titre donner au document ?',
  );
  fireEvent.click(screen.getByRole('button', { name: 'Word (DOCX)' }));
  fireEvent.change(screen.getByRole('textbox', { name: /Quel est le sujet/ }), { target: { value: 'Le bilan' } });
  fireEvent.change(screen.getByRole('textbox', { name: /Quel titre/ }), { target: { value: 'Budget' } });
  expect(ecouteur).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Envoyer les réponses' }));
  expect(ecouteur).toHaveBeenCalledTimes(1);
  expect((ecouteur.mock.calls[0][0] as CustomEvent<string>).detail).toBe(
    'Quel format de fichier ? Word (DOCX)\nQuel est le sujet du document ? (contenu, objectif) : Le bilan'
    + '\nQuel titre donner au document ? Budget',
  );
});

it('laisse Jeanne demander une modification du plan sans envoyer d’accord à sa place (j-parite-048)', async () => {
  const choix = ['Oui, créez le fichier Excel', 'Je veux modifier le plan', 'Changer le format'];
  const precision = 'Si vous modifiez le plan ou le format, précisez.';
  const contenu = "Je n'ai pas encore créé de fichier.\n\n```questions\n" + JSON.stringify({
    questions: [{ intitute: 'Approuvez-vous ce plan ?', choix }, { intitute: precision }],
  }) + '\n```';
  window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur);
  render(<MessageBubble message={messageAssistant(contenu)} />);
  const envoyer = await screen.findByRole('button', { name: 'Envoyer les réponses' });
  expect(envoyer).toBeDisabled();
  expect(screen.queryByText(/"intitute"/)).toBeNull();
  for (const name of choix) expect(screen.getByRole('button', { name })).toBeEnabled();
  fireEvent.click(screen.getByRole('button', { name: 'Je veux modifier le plan' }));
  fireEvent.change(screen.getByRole('textbox', { name: precision }), { target: { value: 'Ajouter le statut Reporté.' } });
  expect(ecouteur).not.toHaveBeenCalled();
  fireEvent.click(envoyer);
  expect(ecouteur).toHaveBeenCalledTimes(1);
  expect((ecouteur.mock.calls[0][0] as CustomEvent<string>).detail).toBe(
    'Approuvez-vous ce plan ? Je veux modifier le plan\n' + precision + ' : Ajouter le statut Reporté.',
  );
});

it('préserve le texte à copier avant les deux questions de Jeanne sur le fichier du projet (j-parite-048)', async () => {
  const contenu = '```markdown\n# CLAUDE.md\n\n## Vérification\nComparer chaque ligne à sa source.\n```\n\n'
    + '```questions\n' + JSON.stringify({
      questions: [
        { intitute: 'Approuvez-vous ce CLAUDE.md ?', choix: ['Oui, il est bon', 'Je veux le modifier'] },
        { intitute: 'Si vous le modifiez, précisez quoi.' },
      ],
    }) + '\n```';
  window.addEventListener(EVENEMENT_REPONDRE_QUESTIONS, ecouteur);
  render(<MessageBubble message={messageAssistant(contenu)} />);
  const envoyer = await screen.findByRole('button', { name: 'Envoyer les réponses' });
  // La bulle est montée avant que son animation ne la rende visible.
  await waitFor(() => {
    expect(screen.getByText('Copier', { exact: true })).toBeVisible();
    expect(screen.getByText(/Comparer chaque ligne à sa source/)).toBeVisible();
  });
  expect(screen.getByRole('button', { name: 'Oui, il est bon' })).toBeEnabled();
  expect(envoyer).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Je veux le modifier' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Si vous le modifiez, précisez quoi.' }), {
    target: { value: 'Préciser que la copie reste locale.' },
  });
  expect(ecouteur).not.toHaveBeenCalled();
  fireEvent.click(envoyer);
  expect(ecouteur).toHaveBeenCalledTimes(1);
  expect((ecouteur.mock.calls[0][0] as CustomEvent<string>).detail).toBe(
    'Approuvez-vous ce CLAUDE.md ? Je veux le modifier\nSi vous le modifiez, précisez quoi. : Préciser que la copie reste locale.',
  );
});
