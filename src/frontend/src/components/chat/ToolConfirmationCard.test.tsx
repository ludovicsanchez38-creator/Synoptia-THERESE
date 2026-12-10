import { act, render, screen, fireEvent, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { dirname } from '@tauri-apps/api/path';
import { open } from '@tauri-apps/plugin-dialog';
import { ToolConfirmationCard } from './ToolConfirmationCard';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { useChatStore } from '../../stores/chatStore';

vi.mock('../../services/api/chat', () => ({
  confirmTool: vi
    .fn()
    .mockResolvedValue({ status: 'executed', tool_name: 'send_email', result: 'Email envoyé' }),
}));
import { confirmTool } from '../../services/api/chat';

vi.mock('@tauri-apps/api/path', () => ({
  desktopDir: async () => '/essai/Bureau',
  documentDir: async () => 'D:\\Dossiers partagés\\Documents',
  dirname: vi.fn(async (chemin: string) => chemin === '/essai/Bureau' ? '/essai' : 'D:\\Dossiers partagés'),
}));
vi.mock('@tauri-apps/plugin-dialog', () => ({ open: vi.fn() }));

describe('ToolConfirmationCard (US-002)', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
    vi.clearAllMocks();
  });

  it("n'affiche rien sans action en attente", () => {
    render(<ToolConfirmationCard />);
    expect(screen.queryByTestId('tool-confirmation')).toBeNull();
  });

  it('affiche le récap et envoie après clic sur Envoyer', async () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'a', conversationId: 'fil-test',
      tool_name: 'send_email',
      arguments: {
        to: 'x@y.fr',
        subject: 'Sujet',
        body: 'Corps',
        _confirmation_destination: { account: 'b@imap.fr', account_id: 'acc-b' },
      },
    });
    render(<ToolConfirmationCard />);

    expect(screen.queryByText('x@y.fr')).toBeTruthy();
    expect(screen.queryByText('b@imap.fr')).toBeTruthy();

    fireEvent.click(screen.getByText('Envoyer'));

    await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('a', true, { conversation_id: 'fil-test' }));
    await waitFor(() =>
      expect(useToolConfirmationStore.getState().pending).toHaveLength(0)
    );
  });

  it('annule sans exécuter quand on clique Annuler', async () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'b', conversationId: 'fil-test',
      tool_name: 'send_email',
      arguments: { to: 'z@y.fr', subject: 'S', body: 'B' },
    });
    render(<ToolConfirmationCard />);

    fireEvent.click(screen.getByText('Annuler'));

    await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('b', false, { conversation_id: 'fil-test' }));
    await waitFor(() =>
      expect(useToolConfirmationStore.getState().pending).toHaveLength(0)
    );
  });

  it.each([
    ['Confirmer', true],
    ['Annuler', false],
  ])('rend le focus à la saisie après « %s » au clavier', async (choix, approved) => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'word', conversationId: 'fil-test', tool_name: 'generate_document',
      arguments: { format: 'docx', content: '# Relance' },
    });
    render(<><textarea id="chat-input" aria-label="Message à THÉRÈSE" /><ToolConfirmationCard /></>);

    const bouton = screen.getByRole('button', { name: choix });
    bouton.focus();
    fireEvent.click(bouton);

    expect(confirmTool).toHaveBeenCalledExactlyOnceWith('word', approved, { conversation_id: 'fil-test' });
    await waitFor(() => expect(bouton).not.toBeInTheDocument());
    expect(screen.getByRole('textbox', { name: 'Message à THÉRÈSE' })).toHaveFocus();
  });

  it('respecte le focus déplacé pendant la réponse du moteur', async () => {
    let recevoir!: (reponse: Awaited<ReturnType<typeof confirmTool>>) => void;
    vi.mocked(confirmTool).mockImplementationOnce(() => new Promise(resolve => { recevoir = resolve; }));
    useToolConfirmationStore.getState().add({
      confirmation_id: 'word', conversationId: 'fil-test', tool_name: 'generate_document',
      arguments: { format: 'docx', content: '# Relance' },
    });
    render(<>
      <button>Conversations</button><textarea id="chat-input" aria-label="Message à THÉRÈSE" />
      <ToolConfirmationCard />
    </>);

    const bouton = screen.getByRole('button', { name: 'Confirmer' });
    bouton.focus();
    fireEvent.click(bouton);
    const conversations = screen.getByRole('button', { name: 'Conversations' });
    conversations.focus();
    await act(async () => recevoir({ status: 'executed', tool_name: 'generate_document', result: 'Word créé.' }));

    expect(bouton).not.toBeInTheDocument();
    expect(conversations).toHaveFocus();
  });

  it('garde le bouton de choix focalisable pendant le sélecteur et reprend après annulation', async () => {
    let annulerLeSelecteur!: (dossier: null) => void;
    vi.mocked(open).mockImplementationOnce(() => new Promise(resolve => { annulerLeSelecteur = resolve; }));
    useToolConfirmationStore.getState().add({
      confirmation_id: 'choix-bureau', conversationId: 'fil-test',
      tool_name: 'autoriser_dossier_local', arguments: { libelle: 'Bureau' },
    });
    render(<ToolConfirmationCard />);

    const choisir = screen.getByRole('button', { name: 'Choisir le dossier' });
    choisir.focus();
    fireEvent.click(choisir);
    await waitFor(() => expect(open).toHaveBeenCalledTimes(1));
    expect(choisir).not.toBeDisabled();
    expect(choisir).toHaveAttribute('aria-disabled', 'true');
    fireEvent.click(choisir);
    expect(open).toHaveBeenCalledTimes(1);

    await act(async () => annulerLeSelecteur(null));
    expect(choisir).not.toHaveAttribute('aria-disabled');
    expect(choisir).toHaveFocus();
    expect(confirmTool).not.toHaveBeenCalled();
    vi.mocked(open).mockResolvedValueOnce(null);
    fireEvent.click(choisir);
    await waitFor(() => expect(open).toHaveBeenCalledTimes(2));
    expect(confirmTool).not.toHaveBeenCalled();
  });

  it.each([
    ['Bureau', '/essai/Bureau', '/essai', 'Choisir le Bureau'],
    ['Documents', 'D:\\Dossiers partagés\\Documents', 'D:\\Dossiers partagés', 'Choisir Documents'],
  ])('ouvre le sélecteur au niveau où %s peut être sélectionné', async (libelle, dossier, parent, titre) => {
    vi.mocked(open).mockResolvedValueOnce(dossier);
    useToolConfirmationStore.getState().add({
      confirmation_id: 'choix', conversationId: 'fil-test',
      tool_name: 'autoriser_dossier_local', arguments: { libelle },
    });
    render(<ToolConfirmationCard />);

    fireEvent.click(screen.getByRole('button', { name: 'Choisir le dossier' }));

    await waitFor(() => expect(confirmTool).toHaveBeenCalledExactlyOnceWith('choix', true, {
      conversation_id: 'fil-test', dossier_choisi: dossier,
    }));
    expect(open).toHaveBeenCalledExactlyOnceWith({
      directory: true, multiple: false, defaultPath: parent, title: titre,
    });
    expect(dirname).toHaveBeenCalledExactlyOnceWith(dossier);
  });

  it.each([
    ['sur le choix du dossier', false],
    ['sur un autre bouton', true],
  ])('respecte le focus %s quand le moteur propose la création', async (_position, focusDeplace) => {
    const chemin = '/essai/Bureau/TEST';
    let recevoir!: (reponse: Awaited<ReturnType<typeof confirmTool>>) => void;
    vi.mocked(confirmTool).mockImplementationOnce(() => new Promise(resolve => { recevoir = resolve; }));
    vi.mocked(open).mockResolvedValueOnce('/essai/Bureau');
    useToolConfirmationStore.getState().add({
      confirmation_id: 'choix', conversationId: 'fil-test',
      tool_name: 'autoriser_dossier_local', arguments: { libelle: 'Bureau' },
    });
    render(<><button>Conversations</button><ToolConfirmationCard /></>);

    const choisir = screen.getByRole('button', { name: 'Choisir le dossier' });
    choisir.focus();
    fireEvent.click(choisir);
    await waitFor(() => expect(confirmTool).toHaveBeenCalledTimes(1));
    const conversations = screen.getByRole('button', { name: 'Conversations' });
    if (focusDeplace) conversations.focus();

    await act(async () => recevoir({
      status: 'executed', tool_name: 'autoriser_dossier_local', result: 'Accès vérifié.',
      confirmation: { confirmation_id: 'creation', tool_name: 'creer_dossier_local', arguments: { chemin } },
    }));

    const titre = screen.getByText('Confirmer la création du dossier');
    expect(focusDeplace ? conversations : titre).toHaveFocus();
    expect(titre).toHaveAccessibleDescription(`Chemin : ${chemin}`);
    expect(screen.getByRole('button', { name: 'Créer' })).not.toHaveFocus();
    expect(confirmTool).toHaveBeenCalledTimes(1);
  });

  it('garde au titre de la création la typographie des autres cartes (j89-opus-001)', () => {
    // Le titre devenu h2 pour recevoir le focus (j89-bureau-006) prenait la police des titres
    // de globals.css : dans la WebView Linux du Debian, « Confirmerlacréationdudossier » sans
    // espaces, et la porte des premiers gestes ne lisait plus la carte (G01 à G07 sans mesure).
    useToolConfirmationStore.getState().add({
      confirmation_id: 'creation', conversationId: 'fil-test',
      tool_name: 'creer_dossier_local', arguments: { chemin: '/essai/Bureau/TEST' },
    });
    useToolConfirmationStore.getState().add({
      confirmation_id: 'rdv-typo', conversationId: 'fil-test',
      tool_name: 'create_calendar_event',
      arguments: { title: 'Point', start: '2026-12-05T10:00:00', end: '2026-12-05T11:00:00' },
    });
    render(<ToolConfirmationCard />);

    const creation = screen.getByRole('heading', { level: 2, name: 'Confirmer la création du dossier' });
    const agenda = screen.getByText('Confirmer la création du rendez-vous');
    expect(creation).toHaveClass('[font-family:var(--font-family-sans)]', 'tracking-normal');
    for (const classe of agenda.className.split(' ')) expect(creation).toHaveClass(classe);
  });

  it('affiche la destination et confirme une création Agenda', async () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'rdv-1', conversationId: 'fil-test',
      tool_name: 'create_calendar_event',
      arguments: {
        summary: 'Point projet',
        start: '2026-07-14T10:00:00',
        end: '2026-07-14T11:00:00',
        timezone: 'Europe/Paris',
        attendees: 'client@example.com',
        _confirmation_destination: {
          calendar_name: 'Synoptïa', provider: 'google', account: 'ludo@example.com',
        },
      },
    });
    render(<ToolConfirmationCard />);

    expect(screen.getByText('Confirmer la création du rendez-vous')).toBeTruthy();
    expect(screen.getByText('Google Calendar')).toBeTruthy();
    expect(screen.getByText('ludo@example.com')).toBeTruthy();
    expect(screen.getByText('client@example.com')).toBeTruthy();
    fireEvent.click(screen.getByText('Créer'));

    await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('rdv-1', true, { conversation_id: 'fil-test' }));
  });

  it('demande un second accord pour la tâche proposée après le contact', async () => {
    vi.mocked(confirmTool)
      .mockResolvedValueOnce({
        status: 'executed', tool_name: 'create_contact', result: 'Contact créé.',
        confirmation: {
          confirmation_id: 'tache-1', tool_name: 'create_task',
          arguments: { title: 'Rappeler Jeanne', contact_name: 'Jeanne Martin' },
        },
      })
      .mockResolvedValueOnce({ status: 'executed', tool_name: 'create_task', result: 'Tâche créée.' });
    useToolConfirmationStore.getState().add({
      confirmation_id: 'contact-1', conversationId: 'fil-test', tool_name: 'create_contact', arguments: { first_name: 'Jeanne' },
    });
    render(<ToolConfirmationCard />);

    expect(screen.queryByText('Confirmer la création de la tâche')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer' }));
    expect(await screen.findByText('Confirmer la création de la tâche')).toBeVisible();
    expect(screen.getByText(/^Contact\s*:/)).toBeVisible();
    expect(screen.getByText('Jeanne Martin')).toBeVisible();
    expect(confirmTool).toHaveBeenCalledExactlyOnceWith('contact-1', true, { conversation_id: 'fil-test' });

    fireEvent.click(screen.getByRole('button', { name: 'Confirmer' }));
    await waitFor(() => expect(screen.queryByTestId('tool-confirmation')).toBeNull());
    expect(confirmTool).toHaveBeenNthCalledWith(2, 'tache-1', true, { conversation_id: 'fil-test' });
  });

  it('rattache le résultat et la seconde carte au fil initial après une navigation', async () => {
    const chat = useChatStore.getState();
    const origine = chat.createConversation();
    const autre = chat.createConversation();
    chat.loadConversation(origine);
    const resultat: Awaited<ReturnType<typeof confirmTool>> = {
      status: 'executed',
      tool_name: 'create_contact',
      result: 'Contact créé.',
      confirmation: {
        confirmation_id: 'suivi', tool_name: 'create_task', arguments: { title: 'Rappeler Iris' },
      },
    };
    let terminer!: (valeur: typeof resultat) => void;
    vi.mocked(confirmTool).mockImplementationOnce(() => new Promise(resolve => { terminer = resolve; }));
    useToolConfirmationStore.getState().add({
      confirmation_id: 'contact-iris', tool_name: 'create_contact', arguments: { first_name: 'Iris' },
      conversationId: origine,
    });

    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer' }));
    act(() => chat.loadConversation(autre));
    await act(async () => terminer(resultat));

    expect(confirmTool).toHaveBeenCalledExactlyOnceWith('contact-iris', true, { conversation_id: origine });
    expect(screen.queryByText('Confirmer la création de la tâche')).toBeNull();
    const conversations = useChatStore.getState().conversations;
    expect(conversations.find(c => c.id === autre)?.messages).toEqual([]);
    expect(conversations.find(c => c.id === origine)?.messages.at(-1)?.content).toBe('Contact créé.');
    act(() => chat.loadConversation(origine));
    expect(screen.getByText('Confirmer la création de la tâche')).toBeVisible();
  });

  it("n'emprunte pas le titre d'un e-mail pour un outil sortant quelconque", () => {
    // Passe 4 : web_search, create_contact, MCP. La carte ne connaissait
    // que deux formes ; tout le reste s'affichait « Confirmer l'envoi de
    // l'email » avec des champs vides. Confirmer à l'aveugle.
    useToolConfirmationStore.getState().add({
      confirmation_id: 'web-1', conversationId: 'fil-test',
      tool_name: 'web_search',
      arguments: { query: 'adresses du dossier Martin' },
    });
    render(<ToolConfirmationCard />);

    expect(screen.queryByText(/Confirmer l[’']envoi de l[’']email/)).toBeNull();
    // B-1480 : le titre dit l'action en français, sans le nom technique.
    expect(screen.getByText('Confirmer la recherche sur le web')).toBeTruthy();
    expect(screen.getByText('adresses du dossier Martin')).toBeTruthy();
  });

  it('montre le nom MCP et les arguments d’un outil installé', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'slack-1', conversationId: 'fil-test',
      tool_name: 'slack__post_message',
      arguments: { channel: '#general', text: 'facture client' },
    });
    render(<ToolConfirmationCard />);

    expect(screen.queryByText(/Confirmer l[’']envoi de l[’']email/)).toBeNull();
    expect(screen.getAllByText(/slack__post_message/).length).toBeGreaterThan(0);
    expect(screen.getByText('#general')).toBeTruthy();
    expect(screen.getByText('facture client')).toBeTruthy();
  });

  it('affiche le refus documents du moteur sans annoncer une exécution', async () => {
    const refus = 'Ton accord « documents » manque. Rien n’a été envoyé.';
    vi.mocked(confirmTool).mockResolvedValueOnce({
      status: 'refused', tool_name: 'web_search', result: refus,
    });
    const ajout = vi.spyOn(useChatStore.getState(), 'addMessage');
    try {
      useToolConfirmationStore.getState().add({
        confirmation_id: 'web-refuse', conversationId: 'fil-test', tool_name: 'web_search',
        arguments: { query: 'Question publique' },
      });
      render(<ToolConfirmationCard />);
      fireEvent.click(screen.getByText('Confirmer'));
      await waitFor(() => expect(ajout).toHaveBeenCalledWith(expect.objectContaining({ content: refus }), 'fil-test'));
      expect(ajout).not.toHaveBeenCalledWith(expect.objectContaining({ content: 'Action exécutée.' }), 'fil-test');
      expect(useToolConfirmationStore.getState().pending).toHaveLength(0);
    } finally {
      ajout.mockRestore();
    }
  });
});
