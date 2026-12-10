/**
 * US-010 : tableaux markdown rendus (remark-gfm) + memo réparé.
 *
 * Avant : react-markdown sans remark-gfm ne parse PAS la syntaxe de tableau
 * GFM (| a | b |) → les tableaux arrivaient en texte brut. Et le memo de
 * MessageBubble était cassé par la prop onSaveAsCommand recréée à chaque
 * rendu (closure inline dans MessageList).
 */
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { MessageBubble, arePropsEqual } from './MessageBubble';
import type { Message } from '../../stores/chatStore';
import { useStatusStore } from '../../stores/statusStore';

const { downloadSkillFileMock, fetchImageObjectUrlMock } = vi.hoisted(() => ({
  downloadSkillFileMock: vi.fn(),
  fetchImageObjectUrlMock: vi.fn(),
}));
const invokeMock = vi.hoisted(() => vi.fn());

vi.mock('@tauri-apps/api/core', async (importOriginal) => ({
  ...await importOriginal<typeof import('@tauri-apps/api/core')>(),
  invoke: invokeMock,
}));

vi.mock('../../services/api', async () => {
  const actual = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return {
    ...actual,
    downloadSkillFile: downloadSkillFileMock,
    fetchImageObjectUrl: fetchImageObjectUrlMock,
  };
});

function makeMessage(over: Partial<Message> = {}): Message {
  return {
    id: 'm1',
    role: 'assistant',
    content: 'Bonjour',
    timestamp: new Date(),
    ...over,
  } as Message;
}

it('garde les retours à la ligne de la signature dans un paragraphe Markdown', () => {
  const signature = 'Camille Durand\nPlomberie Durand\nAix-en-Provence\n[Téléphone] · [Email]';
  render(<MessageBubble message={makeMessage({ content: `Cordialement,\n\n${signature}` })} />);

  const paragraphe = screen.getByText(/Camille Durand/);
  expect(paragraphe.textContent).toBe(signature);
  expect(paragraphe).toHaveClass('whitespace-pre-line');
});

describe('Fichiers générés visibles (suggestion Dr_logic, 10/07)', () => {
  const skillFile = {
    skill_id: 'xlsx-pro',
    file_id: 'f1',
    file_name: 'scoring.xlsx',
    file_size: 4917,
    format: 'xlsx',
    local_dir: '/Users/toto/.therese/outputs',
  };

  it('affiche un bloc « Fichier généré » avec nom et taille lisible', () => {
    render(<MessageBubble message={makeMessage({ skillFile })} />);
    expect(screen.getByText(/fichier généré/i)).toBeInTheDocument();
    expect(screen.getByText('scoring.xlsx')).toBeInTheDocument();
    expect(screen.getByText(/4,8 ?Ko/)).toBeInTheDocument();
    expect(screen.queryByText(/mise en page standard/)).not.toBeInTheDocument();
  });

  it('annonce la mise en page standard pour le fichier concerné', () => {
    render(
      <MessageBubble message={makeMessage({
        skillFiles: [skillFile, { ...skillFile, file_id: 'f2', gabarit_standard: true }],
      })} />
    );
    expect(screen.getByText(/créé avec une mise en page standard/i)).toBeInTheDocument();
  });

  it('ouvre le dossier des livrables du profil sans transmettre le chemin du message', async () => {
    invokeMock.mockResolvedValueOnce(undefined);
    render(<MessageBubble message={makeMessage({ skillFile })} />);
    fireEvent.click(screen.getByRole('button', { name: /afficher dans le dossier/i }));
    await waitFor(() => expect(invokeMock).toHaveBeenLastCalledWith('ouvrir_dossier_livrables'));
  });

  it('sans chemin local (contexte web), pas de bouton dossier', () => {
    render(
      <MessageBubble
        message={makeMessage({ skillFile: { ...skillFile, local_dir: undefined } })}
      />
    );
    expect(
      screen.queryByRole('button', { name: /afficher dans le dossier/i })
    ).not.toBeInTheDocument();
  });
});

describe('MessageBubble - sources d’une recherche approfondie', () => {
  it('affiche les sources persistées, pas seulement le texte de synthèse', () => {
    render(
      <MessageBubble
        message={makeMessage({
          content: 'Synthèse.',
          webSources: [{ title: 'Article', url: 'https://exemple.test/a', snippet: 'Extrait' }],
        })}
      />,
    );
    expect(screen.getByText('Sources')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Article/ })).toHaveAttribute('href', 'https://exemple.test/a');
  });
});

describe('MessageBubble - tableaux GFM (US-010)', () => {
  it('rend un tableau markdown GFM en vrai <table>', () => {
    const md = [
      '| Offre | Prix |',
      '| --- | --- |',
      '| FORGER | 490 |',
      '| PROPULSER | 2490 |',
    ].join('\n');
    render(<MessageBubble message={makeMessage({ content: md })} />);

    const table = screen.getByRole('table');
    expect(table).toBeTruthy();
    expect(screen.getByText('FORGER')).toBeTruthy();
    expect(screen.getAllByRole('columnheader').length).toBe(2);
  });

  it('rend le texte barré GFM (~~)', () => {
    render(<MessageBubble message={makeMessage({ content: 'prix ~~2990~~ 2490' })} />);
    const del = document.querySelector('del');
    expect(del?.textContent).toBe('2990');
  });
});

describe('MessageBubble - BUG-131 fichier de skill (bouton de téléchargement réel)', () => {
  beforeEach(() => {
    downloadSkillFileMock.mockClear();
    downloadSkillFileMock.mockResolvedValue(undefined);
  });

  const skillMsg = makeMessage({
    content: 'Voici votre présentation.',
    skillFile: {
      skill_id: 'pptx-pro',
      file_id: '8d9226e6-690f-43bd-9623-a18e88a8e297',
      file_name: 'Presentation-Therese.pptx',
      file_size: 12345,
      format: 'pptx',
    },
  });

  it('affiche un bouton de téléchargement avec le nom du fichier, sans lien relatif mort', () => {
    render(<MessageBubble message={skillMsg} />);
    expect(screen.getByText('Presentation-Therese.pptx')).toBeTruthy();
    expect(screen.getByText('Télécharger')).toBeTruthy();
    // L'ancien lien markdown vers l'URL relative /api/skills/download/... ne doit plus exister.
    expect(document.querySelector('a[href*="/api/skills/download/"]')).toBeNull();
  });

  it('clic -> downloadSkillFile(file_id, file_name)', () => {
    render(<MessageBubble message={skillMsg} />);
    fireEvent.click(screen.getByTitle(/Télécharger Presentation-Therese\.pptx/i));
    expect(downloadSkillFileMock).toHaveBeenCalledWith(
      '8d9226e6-690f-43bd-9623-a18e88a8e297',
      'Presentation-Therese.pptx'
    );
  });

  it('échec de téléchargement (fichier introuvable) -> notification erreur', async () => {
    // Revue adversariale : au reload d'une conversation dont le fichier a été
    // purgé, le clic ne doit pas rester silencieux.
    const notifSpy = vi.fn();
    useStatusStore.setState({ addNotification: notifSpy });
    downloadSkillFileMock.mockRejectedValueOnce(new Error('404'));

    render(<MessageBubble message={skillMsg} />);
    fireEvent.click(screen.getByTitle(/Télécharger Presentation-Therese\.pptx/i));

    await waitFor(() => expect(notifSpy).toHaveBeenCalled());
    expect(notifSpy).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'error' })
    );
  });
});

describe('MessageBubble - BUG-130 code du générateur masqué quand un fichier est produit', () => {
  const codeMsg = makeMessage({
    content: [
      'Voici le tableau demandé.',
      '',
      '```python',
      'from openpyxl import Workbook',
      'wb = Workbook()',
      'ws = wb.active',
      'ws.append(["Offre", "Prix"])',
      'wb.save("offres.xlsx")',
      '```',
      '',
      'Bonne journée.',
    ].join('\n'),
    skillFile: {
      skill_id: 'xlsx-pro',
      file_id: 'abc-123',
      file_name: 'Offres.xlsx',
      file_size: 4917,
      format: 'xlsx',
    },
  });

  it('masque le mur de code openpyxl mais garde la prose et le bouton', () => {
    render(<MessageBubble message={codeMsg} />);
    // Le mur de code du générateur ne doit plus s'afficher.
    expect(document.body.textContent).not.toContain('openpyxl');
    expect(document.body.textContent).not.toContain('wb.save');
    // La prose du modèle, elle, reste visible.
    expect(screen.getByText(/Voici le tableau demandé/)).toBeTruthy();
    expect(screen.getByText(/Bonne journée/)).toBeTruthy();
    // Le bouton de téléchargement porte le fichier généré.
    expect(screen.getByText('Offres.xlsx')).toBeTruthy();
    expect(screen.getByText('Télécharger')).toBeTruthy();
  });

  it('code seul (sans prose) -> message de repli au lieu du code brut', () => {
    const codeOnly = makeMessage({
      content: '```python\nfrom openpyxl import Workbook\nwb = Workbook()\nwb.save("x.xlsx")\n```',
      skillFile: {
        skill_id: 'xlsx-pro',
        file_id: 'def-456',
        file_name: 'Donnees.xlsx',
        file_size: 1234,
        format: 'xlsx',
      },
    });
    render(<MessageBubble message={codeOnly} />);
    expect(document.body.textContent).not.toContain('openpyxl');
    expect(screen.getByText('Voici ton fichier.')).toBeTruthy();
    expect(screen.getByText('Donnees.xlsx')).toBeTruthy();
  });

  it('pendant le streaming, le code reste visible (retour de progression)', () => {
    const streaming = makeMessage({
      content: '```python\nfrom openpyxl import Workbook',
      isStreaming: true,
    });
    render(<MessageBubble message={streaming} />);
    // Le fichier n'est pas encore produit : on ne masque rien, l'utilisateur
    // voit la génération avancer.
    expect(document.body.textContent).toContain('openpyxl');
  });
});

describe('MessageBubble - comparateur memo (US-010)', () => {
  const msg = makeMessage();

  it('égal quand seul onSaveAsCommand change d identité (closure recréée)', () => {
    expect(
      arePropsEqual(
        { message: msg, onSaveAsCommand: () => {} },
        { message: msg, onSaveAsCommand: () => {} }
      )
    ).toBe(true);
  });

  it('inégal quand le message change (nouveau contenu streamé)', () => {
    expect(
      arePropsEqual(
        { message: msg },
        { message: { ...msg, content: 'Bonjour le monde' } }
      )
    ).toBe(false);
  });

  it('inégal quand onSaveAsCommand apparaît ou disparaît', () => {
    expect(arePropsEqual({ message: msg }, { message: msg, onSaveAsCommand: () => {} })).toBe(
      false
    );
  });
});

describe('BUG-136 - plusieurs fichiers par tour', () => {
  it('rend une carte par fichier généré', () => {
    const message = {
      id: 'm-multi',
      role: 'assistant' as const,
      content: 'Deux fichiers créés.',
      timestamp: new Date(),
      skillFiles: [
        {
          skill_id: 'docx-pro', file_id: 'f1', file_name: 'un.docx',
          file_size: 1000, format: 'docx', local_dir: '/tmp',
        },
        {
          skill_id: 'docx-pro', file_id: 'f2', file_name: 'deux.docx',
          file_size: 2000, format: 'docx', local_dir: '/tmp',
        },
      ],
    };
    render(<MessageBubble message={message as never} />);
    expect(screen.getAllByText('Fichier généré')).toHaveLength(2);
    expect(screen.getByText('un.docx')).toBeInTheDocument();
    expect(screen.getByText('deux.docx')).toBeInTheDocument();
  });

  it('repli legacy : skillFile seul rend une carte', () => {
    const message = {
      id: 'm-legacy',
      role: 'assistant' as const,
      content: 'Un fichier.',
      timestamp: new Date(),
      skillFile: {
        skill_id: 'docx-pro', file_id: 'f9', file_name: 'legacy.docx',
        file_size: 500, format: 'docx',
      },
    };
    render(<MessageBubble message={message as never} />);
    expect(screen.getAllByText('Fichier généré')).toHaveLength(1);
    expect(screen.getByText('legacy.docx')).toBeInTheDocument();
  });
});

// F4/N1/N2 contre-vérif 0.41.2 : la CSP https: (opt-in images d'emails) ne
// doit pas profiter au Markdown du chat ; les images LOCALES (générées) sont
// servies avec authentification (fetch + objectURL, un <img> direct = 401) ;
// ReactMarkdown vide les src data:/blob: (defaultUrlTransform) -> placeholder.
describe('images Markdown du chat', () => {
  it('ne charge pas une image https externe (placeholder inerte)', () => {
    const { container } = render(
      <MessageBubble message={makeMessage({ content: '![pixel](https://tracker.example/x.gif)' })} />
    );

    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByText(/Image externe non chargée/)).toBeInTheDocument();
  });

  it('F4 : ne charge pas une URL protocol-relative (//)', () => {
    const { container } = render(
      <MessageBubble message={makeMessage({ content: '![pixel](//tracker.example/x.gif)' })} />
    );

    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByText(/Image externe non chargée/)).toBeInTheDocument();
  });

  it('N1 : charge une image locale via le fetch authentifié (objectURL)', async () => {
    fetchImageObjectUrlMock.mockResolvedValue('blob:mock-object-url');

    const { container } = render(
      <MessageBubble message={makeMessage({
        content: '![générée](http://127.0.0.1:17293/api/images/download/abc)',
      })} />
    );

    await waitFor(() => {
      expect(fetchImageObjectUrlMock).toHaveBeenCalledWith('http://127.0.0.1:17293/api/images/download/abc');
      expect(container.querySelector('img[src="blob:mock-object-url"]')).not.toBeNull();
    });
  });

  it('N2 : un src vidé par ReactMarkdown (data:) devient un placeholder, pas un img cassé', () => {
    const { container } = render(
      <MessageBubble message={makeMessage({ content: '![x](data:image/png;base64,AAAA)' })} />
    );

    expect(container.querySelector('img[src=""]')).toBeNull();
    expect(container.querySelector('img')).toBeNull();
  });
});

describe('BUG-173 : lien de téléchargement markdown redirigé vers le save natif', () => {
  beforeEach(() => {
    downloadSkillFileMock.mockClear();
  });

  it('intercepte le clic sur un lien /api/skills/download historique', async () => {
    const message = makeMessage({
      content:
        'Document généré : [Télécharger](/api/skills/download/48ed1acf-9f99-41e8-a540-76467fec571f)',
    });
    render(<MessageBubble message={message} />);

    const lien = screen.getByRole('link', { name: 'Télécharger' });
    // le lien ne doit PAS partir en navigateur externe (tauri.localhost)
    expect(lien.getAttribute('target')).not.toBe('_blank');

    fireEvent.click(lien);
    await waitFor(() => {
      expect(downloadSkillFileMock).toHaveBeenCalledWith(
        '48ed1acf-9f99-41e8-a540-76467fec571f',
        expect.any(String),
      );
    });
  });
});

describe('P5-4 : la redirection ne capture pas les liens externes', () => {
  it('laisse un lien web externe contenant le motif partir en externe', () => {
    downloadSkillFileMock.mockClear();
    const message = makeMessage({
      content:
        'Voir la [doc](https://docs.example.com/api/skills/download/guide-2026)',
    });
    render(<MessageBubble message={message} />);

    const lien = screen.getByRole('link', { name: 'doc' });
    expect(lien.getAttribute('target')).toBe('_blank');
    fireEvent.click(lien);
    expect(downloadSkillFileMock).not.toHaveBeenCalled();
  });
});

describe("D2 : l'origine interne de l'app desktop est aussi interceptée", () => {
  beforeEach(() => {
    downloadSkillFileMock.mockClear();
  });

  // Dr_logic, 25/08 : « le lien proposé ouvre le navigateur web avec
  // http://tauri.localhost/api/skills/download/… mais ça ne fonctionne pas ».
  // tauri.localhost est l'origine INTERNE de la fenêtre Tauri (Windows/Linux) ;
  // ouverte dans un navigateur externe elle ne résout rien. La garde BUG-173
  // ne connaissait que 127.0.0.1 et localhost.
  it.each([
    ['http://tauri.localhost', 'http://tauri.localhost'],
    ['https://tauri.localhost', 'https://tauri.localhost'],
  ])('intercepte un lien absolu sur %s', async (_nom, origine) => {
    downloadSkillFileMock.mockClear();
    const message = makeMessage({
      content: `Document : [Télécharger](${origine}/api/skills/download/48ed1acf-9f99-41e8-a540-76467fec571f)`,
    });
    const { unmount } = render(<MessageBubble message={message} />);

    const lien = screen.getByRole('link', { name: 'Télécharger' });
    expect(lien.getAttribute('target')).not.toBe('_blank');

    fireEvent.click(lien);
    await waitFor(() => {
      expect(downloadSkillFileMock).toHaveBeenCalledWith(
        '48ed1acf-9f99-41e8-a540-76467fec571f',
        expect.any(String),
      );
    });
    unmount();
  });

  // Le schéma tauri:// (origine macOS) n'a pas besoin d'interception : react-markdown
  // vide l'href des protocoles non autorisés, le lien est déjà inerte. On l'ancre pour
  // que personne ne le croie cliquable ni ne le voie partir en navigateur externe.
  it('laisse le schéma tauri:// inerte, jamais ouvert en externe', () => {
    downloadSkillFileMock.mockClear();
    const message = makeMessage({
      content: 'Document : [Télécharger](tauri://localhost/api/skills/download/48ed1acf)',
    });
    render(<MessageBubble message={message} />);

    expect(screen.queryByRole('link', { name: 'Télécharger' })).toBeNull();
    expect(document.querySelector('a[target="_blank"]')).toBeNull();
  });

  // Garde P5-4 conservée : un hôte externe qui se TERMINE par tauri.localhost
  // sans en être (sous-domaine pirate) doit partir en externe.
  it('ne capture pas un hôte externe imitant l’origine interne', () => {
    downloadSkillFileMock.mockClear();
    const message = makeMessage({
      content:
        'Voir [doc](https://tauri.localhost.exemple.com/api/skills/download/guide-2026)',
    });
    render(<MessageBubble message={message} />);

    const lien = screen.getByRole('link', { name: 'doc' });
    expect(lien.getAttribute('target')).toBe('_blank');
    fireEvent.click(lien);
    expect(downloadSkillFileMock).not.toHaveBeenCalled();
  });
});


it('R1-12 : utilise le portrait de Thérèse commun aux parcours', () => {
  const { container } = render(<MessageBubble message={makeMessage()} />);
  expect(container.querySelector('[style*="therese-character-atlas-v1.png"]')).not.toBeNull();
});
