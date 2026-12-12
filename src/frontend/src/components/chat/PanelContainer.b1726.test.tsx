/** B-1726 : la bibliothèque ouverte est un vrai dialogue modal. */
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../memory/ContactModal', () => ({ ContactModal: () => null }));
vi.mock('../memory/ProjectModal', () => ({ ProjectModal: () => null }));
vi.mock('../settings/SettingsModal', () => ({ SettingsModal: () => null }));
vi.mock('../atelier/AtelierPanel', () => ({ AtelierPanel: () => null }));
vi.mock('../../services/api/commands', () => ({
  createUserCommand: vi.fn(),
  listUserCommands: vi.fn(),
}));
vi.mock('../prompts/PromptLibrary', () => ({
  PromptLibrary: ({ onClose }: { onClose: () => void }) => (
    <><input aria-label="Rechercher un prompt" /><button onClick={onClose}>Fermer la bibliothèque</button></>
  ),
}));

import { usePanelStore } from '../../stores/panelStore';
import { createUserCommand, listUserCommands } from '../../services/api/commands';
import { PanelContainer } from './PanelContainer';

describe('B-1726 : bibliothèque modale', () => {
  beforeEach(() => {
    usePanelStore.setState({ showPromptLibrary: false, showSaveCommand: false, saveCommandData: null });
  });
  afterEach(() => {
    cleanup();
    act(() => usePanelStore.setState({ showPromptLibrary: false }));
  });

  it('isole le fond, piège le clavier et restitue le focus à la fermeture', async () => {
    render(<><button type="button">Déclencheur</button><PanelContainer onUserCommandsRefresh={() => {}} /></>);
    const declencheur = screen.getByRole('button', { name: 'Déclencheur' });
    declencheur.focus();
    act(() => usePanelStore.getState().openPromptLibrary());

    const dialogue = await screen.findByRole('dialog', { name: 'Bibliothèque de prompts' });
    expect(dialogue).toHaveAttribute('aria-modal', 'true');
    expect(declencheur.closest('[inert]')).not.toBeNull();
    expect(dialogue).toContainElement(document.activeElement as HTMLElement);

    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Bibliothèque de prompts' })).toBeNull());
    expect(declencheur).toHaveFocus();
    expect(declencheur.closest('[inert]')).toBeNull();
  });
});

it('B-1056 : la commande reçoit le focus, le piège et nomme sa fermeture', async () => {
  usePanelStore.setState({ showSaveCommand: true, saveCommandData: { userPrompt: 'Résume ce document.', assistantContent: 'Résumé factice' } });
  render(<PanelContainer onUserCommandsRefresh={vi.fn()} />);
  const dialogue = await screen.findByRole('dialog', { name: 'Enregistrer comme commande' });
  expect(dialogue).toContainElement(document.activeElement as HTMLElement);
  expect(screen.getByRole('button', { name: 'Fermer la commande' })).toBeInTheDocument();
});

it.each(['Résumer ce courrier', 'Relire le devis', 'Préparer un rendez-vous', 'Expliquer la facture', 'Classer cette note', 'Lister les travaux', 'Traduire le paragraphe', 'Comparer les offres', 'Rédiger une relance', 'Préparer la visite'])('Rejeu B-1056 : %s', async (userPrompt) => {
  usePanelStore.setState({ showPromptLibrary: false, showSaveCommand: true, saveCommandData: { userPrompt, assistantContent: 'Réponse factice capturée' } });
  render(<PanelContainer onUserCommandsRefresh={vi.fn()} />);
  const dialogue = await screen.findByRole('dialog', { name: 'Enregistrer comme commande' });
  expect(dialogue).toContainElement(document.activeElement as HTMLElement);
  expect(screen.getByRole('button', { name: 'Fermer la commande' })).toHaveAttribute('type', 'button');
  fireEvent.keyDown(document, { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Enregistrer comme commande' })).toBeNull());
});

const methodeEnDeuxParties = '## Partie 1 - La méthode\n\n1. Demande les sources.\n2. Vérifie chaque décision.';
const rubriquesSkill = '## Quand l’utiliser\n- En préparation d’un marché de Noël.\n\n'
  + '## Questions à poser\n- Quelle est la date de début et de fin ?\n\n'
  + '## Sources nécessaires\n- Notes de projet.\n\n'
  + '## Étapes\n1. Récolter les informations de base.\n2. Identifier les besoins.\n\n'
  + '## Format du résultat\n- Un document structuré.\n\n'
  + '## Contrôles\n- Vérifier la cohérence entre les sources.';
let numeroRubrique = 0;
const validation = '```questions\n{"questions":[{"intitule":"Validez-vous ce skill tel quel ?","choix":["Oui","Non"]}]}\n```';
const choixEnregistrement = '```questions\n{"questions":[{"intitule":"Sous quel format enregistrer le skill ?","choix":["Word","PDF","Ne pas enregistrer, le chat suffit"]}]}\n```';
const rubriquesNumerotees = rubriquesSkill.replace(/^## (.+)$/gm, (_ligne, titre) => `**${++numeroRubrique}. ${titre}**`);

it.each([
  ['démonstration hors skill après les contrôles', rubriquesNumerotees + '\n**7. Séparation méthode / données**\n- Garder les données à part.',
    "**Démonstration de la séparation (données de l'exemple, hors skill)**\n- Inès tiendra le stand.\n\n"
    + 'Si vous validez, je génère le fichier du skill à l’étape suivante.\n\n' + choixEnregistrement],
  ['démonstration hors méthode sans carte', methodeEnDeuxParties,
    '## Démonstration (données de cet exemple, hors méthode)\n- Bouquets à 12 euros.'],
  ['démonstration incluse dans les étapes', rubriquesSkill.replace('## Étapes', '## Étapes\n### Démonstration de la séparation\n- Comparer deux documents.'), ''],
  ['format d’enregistrement du skill', rubriquesSkill, choixEnregistrement],
  ['format de la pièce à produire', rubriquesSkill + '\n' + choixEnregistrement.replace('le skill', 'le tableau'), ''],
  ['carte finale de Jeanne', '**Skill : Synthèse**\n\n' + rubriquesSkill, 'Titre supposé : « Synthèse ».\n\n' + validation],
  ['carte finale sans titre suggéré', rubriquesSkill, validation],
  ['exemple de carte dans les étapes', rubriquesSkill.replace('## Étapes', '## Étapes\n' + validation), ''],
  ['exemple de code incomplet', rubriquesSkill + '\n```questions\n{exemple}\n```', ''],
  ['question finale sur les sources', rubriquesSkill
    + '\n```questions\n{"questions":[{"intitule":"Quelles notes faut-il relire ?"}]}\n```', ''],
  ['méthode de Jeanne dans un bloc Markdown', '# Skill : Synthèse de réunion\n\n' + rubriquesSkill
    + '\n## Règles\n- Ne rien écrire sans accord.',
    '```\n\n**Séparation méthode / données**\n- Aucun nom.\n\nPuis-je enregistrer le skill ?',
    '```markdown\n'],
  ['méthode en deux parties', methodeEnDeuxParties,
    '---\n\n## Partie 2 - Les données de cet exemple (à garder hors du skill)\n\nMarché de Noël.'],
  ['skill intitulé par Synthetic', '# Skill : Démarche de préparation de marché de Noël\n\n' + rubriquesSkill,
    '---\n\nDès que vous validez, je générerai le document final selon vos choix.'],
  ['skill sans titre proposé par Synthetic', rubriquesSkill, ''],
  ['exemple appliqué après les contrôles de Qwen', "**Skill \u2014 Suivi de réunion en Excel**\n\n"
    + rubriquesSkill.replace(/^## /gm, '').replace('Contrôles', 'Contrôles avant livraison'),
    "Exemple appliqué (cet échange)\n- Marché de Noël, 11 lignes.\n\nPour l'enregistrement, validez la fiche."],
  ['exemple appliqué dans une étape', rubriquesSkill + '\n- Conserver un exemple appliqué au devis en cours.', ''],
  ['exemple appliqué à la suite de la méthode', methodeEnDeuxParties,
    '## Exemple appliqué (cet échange)\n- Atelier du mardi.'],
  ['exemple appliqué sous un titre Markdown', rubriquesSkill, '## Exemple appliqué\n- Atelier du mardi.'],
  ['section non réutilisable de Qwen', "**Skill : Synthèse de réunion à partir de notes sources**\n\n"
    + rubriquesSkill.replace(/^## /gm, ''),
    "Ce qui n'est pas réutilisable (données de l'exemple)\n- Le marché de Noël, les personnes, les dates.\n\n"
    + "Proposition d'enregistrement : skills/synthese-reunion.md. Validez ou corrigez, puis je l'enregistre."],
  ['encadré des données de l’exemple', methodeEnDeuxParties,
    '## Ce qui n’est pas réutilisable (données de cet exemple)\n- Les personnes et le stand.'],
  ['consigne de contrôle réutilisable', rubriquesSkill
    + '\n- Indique ce qui n’est pas réutilisable dans chaque exemple.', ''],
  ['rubriques sans Markdown proposées par Synthetic', rubriquesSkill.replace(/^## /gm, ''),
    'Exemple (données de la démarche validée)\n- Point : collecte des notes du marché de Noël.'],
  ['rubriques développées par Synthetic', '## Skill : Préparation du marché\n\n'
    + rubriquesSkill.replace('## Étapes', '### Étapes de la méthode')
      .replace('## Sources nécessaires', '### Sources nécessaires (à préciser pour chaque projet)'),
    '### Données de l’exemple (marché de Noël)\n- Point : Fournitures à confirmer.'],
  ['rubrique propre à l’exemple de Mistral', '**Skill : Préparer une synthèse**\n\n' + rubriquesSkill,
    "**Ce qui est propre à l'exemple (à ne pas réutiliser tel quel)**\n- Camille et Inès, 35 euros."],
  ['données de l’exemple après une méthode', methodeEnDeuxParties,
    '## Ce qui est propre à l’exemple\n- Camille et Inès, 35 euros.'],
  ['question sur les données dans une étape', rubriquesSkill
    + '\n- Ce qui est propre à l’exemple doit être indiqué dans la synthèse.', ''],
  ['bloc de code à garder dans la méthode', rubriquesSkill + '\n```csv\nSource,Point\n```\n- Relire le tableau.', ''],
  ['rubriques numérotées en gras par Synthetic', rubriquesNumerotees,
    '**7. Données de l’exemple**\n- Marché de Noël.'],
])('enregistre la méthode et la prépare pour le menu / (%s, gestes Lite 39 et 41)', async (_cas, methode, suite, ouverture = '') => {
  const demande = 'À partir de la démarche que nous venons de valider, propose un skill réutilisable. '
    + 'Il doit préciser quand l’utiliser, les questions à poser, les sources nécessaires, les étapes, '
    + 'le format du résultat et les contrôles. Sépare la méthode des données de cet exemple. '
    + 'Montre-moi le skill avant de l’enregistrer.';
  const reponse = `Voici le skill proposé. Rien n'est enregistré pour l'instant.\n\n${ouverture}${methode}`;
  usePanelStore.getState().openSaveCommand(demande, suite ? `${reponse}\n\n${suite}` : reponse);
  const actualiser = vi.fn();
  vi.mocked(listUserCommands).mockImplementation(async () => [
    { name: 'preparer-reunion', description: '', category: 'general', icon: '', show_on_home: false,
      content: vi.mocked(createUserCommand).mock.calls.at(-1)?.[0].content ?? '' },
  ]);
  render(<PanelContainer onUserCommandsRefresh={actualiser} />);

  expect(screen.getByLabelText(/^Prompt \/ Contenu/)).toHaveValue(methode);
  expect(screen.getByLabelText('Description')).toHaveValue('Réutilise la méthode de cette conversation.');
  fireEvent.change(screen.getByLabelText(/^Nom/), { target: { value: 'preparer-reunion' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sauvegarder' }));

  await waitFor(() => expect(createUserCommand).toHaveBeenCalledWith(expect.objectContaining({
    name: 'preparer-reunion', content: methode, show_on_home: false,
  })));
  await waitFor(() => expect(actualiser).toHaveBeenCalledWith([
    expect.objectContaining({ name: 'preparer-reunion', prefix: methode }),
  ]));
});
