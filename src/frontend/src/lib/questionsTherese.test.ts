import { describe, expect, it } from 'vitest';
import { extraireQuestions, formaterReponses, masquerBlocQuestionsEnCours, questionsEnTexte } from './questionsTherese';

// 17 octies (0.91) : Thérèse pose ses questions dans un bloc ```questions
// (JSON) ; l'interface en fait une carte à boutons. Sans bloc valide, rien ne
// change : le message s'affiche comme avant.

const BLOC = [
  'Pour préparer ton document, il me faut trois précisions.',
  '',
  '```questions',
  '{"questions": [',
  '  {"intitule": "Quel format ?", "choix": ["Word", "PowerPoint", "Excel"]},',
  '  {"intitule": "Quel titre ?"},',
  '  {"intitule": "Quelles parties ?", "choix": ["Contexte", "Chiffres", "Conclusion"], "multiple": true}',
  ']}',
  '```',
  '',
  'Tu peux aussi répondre librement.',
].join('\n');

describe('extraireQuestions', () => {
  it('lit les questions et retire le bloc du texte affiché', () => {
    const r = extraireQuestions(BLOC);
    expect(r).not.toBeNull();
    expect(r!.questions).toHaveLength(3);
    expect(r!.questions[0]).toEqual({
      intitule: 'Quel format ?', choix: ['Word', 'PowerPoint', 'Excel'], multiple: false, libre: true,
    });
    expect(r!.questions[1]).toEqual({ intitule: 'Quel titre ?', choix: [], multiple: false, libre: true });
    expect(r!.questions[2].multiple).toBe(true);
    expect(r!.texte).toContain('il me faut trois précisions.');
    expect(r!.texte).toContain('Tu peux aussi répondre librement.');
    expect(r!.texte).not.toContain('```');
  });

  it('accepte un tableau nu', () => {
    const r = extraireQuestions('```questions\n[{"intitule": "Pour qui ?", "choix": ["Client", "Équipe"]}]\n```');
    expect(r?.questions[0].choix).toEqual(['Client', 'Équipe']);
  });

  it('ne touche à rien sans bloc', () => {
    expect(extraireQuestions('1. Quel format ?\n2. Quel titre ?')).toBeNull();
    expect(extraireQuestions('```json\n{"questions": []}\n```')).toBeNull();
  });

  it('ne touche à rien si le bloc est invalide (repli sur l’affichage actuel)', () => {
    expect(extraireQuestions('```questions\n{pas du json}\n```')).toBeNull();
    expect(extraireQuestions('```questions\n{"questions": [{"choix": ["A"]}]}\n```')).toBeNull();
  });

  it('0.91 (Karim) : un bloc vide est retiré, sans carte ni JSON brut', () => {
    expect(extraireQuestions('```questions\n{"questions": []}\n```')).toEqual({ texte: '', questions: [] });
    expect(extraireQuestions('Voici les infos demandées.\n\n```questions\n{"questions": []}\n```\n\nJ’ai préparé le classeur **Planning**.'))
      .toEqual({ texte: 'Voici les infos demandées.\n\nJ’ai préparé le classeur **Planning**.', questions: [] });
  });

  it('nettoie les choix et garde le champ libre sauf refus explicite avec des choix', () => {
    const r = extraireQuestions(
      '```questions\n[{"intitule": " Ton ? ", "choix": [" Chaleureux ", "", 3, "Chaleureux", "Sobre"], "libre": false}, {"intitule": "Titre ?", "libre": false}]\n```',
    );
    expect(r!.questions[0]).toEqual({ intitule: 'Ton ?', choix: ['Chaleureux', 'Sobre'], multiple: false, libre: false });
    // Sans choix, le champ libre reste : sinon la question n'aurait pas de réponse possible.
    expect(r!.questions[1].libre).toBe(true);
  });
});

describe('formaterReponses', () => {
  const questions = extraireQuestions(BLOC)!.questions;

  it('compose un message lisible, une ligne par question répondue', () => {
    const texte = formaterReponses(questions, [
      { choix: ['Word'], libre: '' },
      { choix: [], libre: 'Bilan 2026' },
      { choix: ['Contexte', 'Chiffres'], libre: 'et une annexe' },
    ]);
    expect(texte).toBe('Quel format ? Word\nQuel titre ? Bilan 2026\nQuelles parties ? Contexte, Chiffres, et une annexe');
  });

  it('une seule question : la réponse seule, comme si l’utilisateur l’avait tapée', () => {
    expect(formaterReponses([questions[0]], [{ choix: ['Excel'], libre: '' }])).toBe('Excel');
  });

  it('saute les questions sans réponse et rend une chaîne vide si rien n’est répondu', () => {
    expect(formaterReponses(questions, [{ choix: [], libre: ' ' }, { choix: [], libre: 'X' }, { choix: [], libre: '' }]))
      .toBe('Quel titre ? X');
    expect(formaterReponses(questions, [{ choix: [], libre: '' }, { choix: [], libre: '' }, { choix: [], libre: '' }])).toBe('');
  });
});

describe('masquerBlocQuestionsEnCours', () => {
  it('pendant le flux, le JSON du bloc ne s’affiche pas', () => {
    expect(masquerBlocQuestionsEnCours('Une précision.\n\n```questions\n{"questions": [{"intit'))
      .toBe('Une précision.');
  });

  it('sans bloc, le texte en cours reste intact', () => {
    expect(masquerBlocQuestionsEnCours('Voici ```python\nprint(1)')).toBe('Voici ```python\nprint(1)');
  });
});

describe('questionsEnTexte (copie et export)', () => {
  it('garde la carte et la copie si une accolade précède la fin des choix de Camille', () => {
    const bloc = [
      'Quelques précisions.',
      '```questions',
      '{"questions": [{"intitule":"Quel format ?", "choix":["Word","Excel"}]}, {"intitule":"Quel titre ?"}]}',
      '```',
    ].join('\n');
    expect(extraireQuestions(bloc)?.questions).toEqual([
      { intitule: 'Quel format ?', choix: ['Word', 'Excel'], multiple: false, libre: true },
      { intitule: 'Quel titre ?', choix: [], multiple: false, libre: true },
    ]);
    expect(questionsEnTexte(bloc)).toBe('Quelques précisions.\n\n- Quel format ? (Word, Excel)\n- Quel titre ?');
  });

  it('ne réinterprète ni un libellé ni un bloc dont une autre erreur subsiste', () => {
    const choix = ['Avec "titre"', 'Valeur }] et virgule, ici'];
    const valide = '```questions\n' + JSON.stringify([{ intitule: 'Forme', choix }]) + '\n```';
    expect(extraireQuestions(valide)?.questions[0].choix).toEqual(choix);
    const invalide = '```questions\n[{"intitule":"Forme", "choix":["Word"}]}, {}]\n```';
    expect(extraireQuestions(invalide)).toBeNull();
    expect(questionsEnTexte(invalide)).toBe(invalide);
  });

  it('rend les questions en texte lisible, jamais le JSON brut', () => {
    expect(questionsEnTexte(BLOC)).toBe([
      'Pour préparer ton document, il me faut trois précisions.',
      '',
      'Tu peux aussi répondre librement.',
      '',
      '- Quel format ? (Word, PowerPoint, Excel)',
      '- Quel titre ?',
      '- Quelles parties ? (Contexte, Chiffres, Conclusion)',
    ].join('\n'));
  });

  it('sans bloc valide, le texte est rendu tel quel', () => {
    expect(questionsEnTexte('Bonjour')).toBe('Bonjour');
    expect(questionsEnTexte('```questions\n{pas du json}\n```')).toBe('```questions\n{pas du json}\n```');
  });
});

// j-lite-107 : le modèle renvoie ces six questions après le bilan des sources.
describe('Questions du briefing sous une balise json', () => {
  const bilan = 'Décisions et points à préciser\n\n- Emplacement réservé [sources/marche-de-noel.md]';
  const questions = [
    { intitule: 'Quelles fournitures ?', choix: ['Liste détaillée', 'Type d’usage'] },
    { intitule: 'Où est l’emplacement réservé ?', choix: ['Adresse', 'Nom du lieu'] },
    { intitule: 'Qui sont les participants ?', choix: ['Nom, Prénom'] },
    { intitule: 'Qui est le responsable ?', choix: ['Nom, Prénom'] },
    { intitule: 'Pour quel événement ?', choix: ['Marché de Noël', 'Autre'] },
    { intitule: 'Pour qui sont les fournitures ?', choix: ['Interne', 'Externe'] },
  ];
  const bloc = (objet: unknown) => '```json\n' + JSON.stringify(objet) + '\n```';
  const code = bloc({ questions });

  it('rend le bilan, les six questions et leurs choix dans la carte et la copie', () => {
    const reponse = `${bilan}\n\n${code}`;
    expect(extraireQuestions(reponse)).toEqual({
      texte: bilan, questions: questions.map(q => ({ ...q, libre: true, multiple: false })),
    });
    const lignes = questions.map(q => `- ${q.intitule} (${q.choix.join(', ')})`);
    expect(questionsEnTexte(reponse)).toBe([bilan, '', ...lignes].join('\n'));
  });

  it('préserve les exemples de code et les données qui ne sont pas un questionnaire de briefing', () => {
    for (const texte of [
      code,
      `Voici un exemple JSON.\n\n${code}`,
      `${bilan}\n\nVoici le code demandé.\n${code}`,
      `${bilan}\n${code}\nSuite du tutoriel`,
      `${bilan}\n${code}\n${code}`,
      `${bilan}\n${bloc({ questions: [] })}`,
      `${bilan}\n${bloc(questions)}`,
      `${bilan}\n${bloc({ questions, total: 6 })}`,
      `${bilan}\n${bloc({ questions: [{ ...questions[0], exemple: true }] })}`,
      `${bilan}\n${bloc({ questions: [{ intitule: 'Montant ?', choix: [42] }] })}`,
      `${bilan}\n${code.replace('"Externe"]', '"Externe"}]')}`,
    ]) {
      expect(extraireQuestions(texte)).toBeNull();
      expect(questionsEnTexte(texte)).toBe(texte);
    }
  });
});

describe('Question de Jeanne suivie d’un objet vide dans la réponse de Qwen', () => {
  const question = {
    intitule: 'Qui utilisera le résultat ?',
    choix: ['Moi seule', 'Moi et mon équipe', 'Moi et des partenaires', 'Autre'],
  };
  const bloc = (questions: unknown[], langue = 'questions') =>
    'Je vous pose mes questions une par une.\n\n```' + langue + '\n' + JSON.stringify({ questions }) + '\n```';

  it('garde la carte de la question complète et ses quatre choix dans la copie', () => {
    const contenu = bloc([question, {}]);
    expect(extraireQuestions(contenu)).toEqual({
      texte: 'Je vous pose mes questions une par une.',
      questions: [{ ...question, multiple: false, libre: true }],
    });
    expect(questionsEnTexte(contenu)).toBe(
      'Je vous pose mes questions une par une.\n\n- Qui utilisera le résultat ? (Moi seule, Moi et mon équipe, Moi et des partenaires, Autre)',
    );
  });

  it('conserve les autres blocs invalides ou montrés comme exemples', () => {
    for (const contenu of [
      bloc([{}]), bloc([{}, question]), bloc([question, {}, question]), bloc([question, {}, {}]),
      bloc([question, { choix: ['Non'] }]), bloc([question, []]), bloc([question, null]),
      bloc([question, {}], 'json'), bloc([...Array(6).fill(question), {}]),
    ]) {
      expect(extraireQuestions(contenu)).toBeNull();
      expect(questionsEnTexte(contenu)).toBe(contenu);
    }
  });
});

it('limite la reprise de la faute de Qwen au bloc explicite avec une question complète', () => {
  const q = { intitute: 'Quel format ?', choix: ['PDF', 'Word'] };
  const bloc = (questions: unknown[], langue = 'questions') =>
    '- Source [bilan.md]\n```' + langue + '\n' + JSON.stringify({ questions }) + '\n```';
  expect(questionsEnTexte(bloc([q]))).toBe('- Source [bilan.md]\n\n- Quel format ? (PDF, Word)');
  for (const contenu of [
    bloc([q], 'json'), bloc([q, {}]), bloc([q, q]), bloc([{ ...q, intitule: '' }]),
    bloc([{ ...q, choix: [] }]), bloc([{ ...q, choix: ['PDF', 2] }]),
    bloc([{ ...q, intitute: 'Simple exemple' }]), bloc([{ ...q, autre: 'à conserver' }]),
  ]) {
    expect(extraireQuestions(contenu)).toBeNull();
    expect(questionsEnTexte(contenu)).toBe(contenu);
  }
});

it('reconnaît « intitue » dans un bloc homogène sans ignorer de données', () => {
  const format = { intitue: 'Quel format ?', choix: ['Word', 'Excel'] };
  const titre = { intitue: 'Quel titre ?' };
  const bloc = (questions: unknown[], langue = 'questions', autres = {}) =>
    '- Source [bilan.md]\n```' + langue + '\n' + JSON.stringify({ questions, ...autres }) + '\n```';
  expect(questionsEnTexte(bloc([format, titre]))).toBe('- Source [bilan.md]\n\n- Quel format ? (Word, Excel)\n- Quel titre ?');
  for (const contenu of [
    bloc([format], 'json'), bloc([format, {}]), bloc([format, { intitule: 'Titre ?' }]),
    bloc([format], 'questions', { commentaire: 'À conserver' }), bloc([{ ...format, autre: 'À conserver' }]),
    bloc([{ ...format, choix: ['Word', 'Word'] }]), bloc([{ ...format, choix: 'Word' }]),
    bloc([{ ...format, choix: [] }]), bloc([{ ...format, choix: ['Word', 2] }]),
    bloc([{ intitue: 'Ceci est un exemple.' }]), bloc([{ intitue: 12 }]),
    bloc([format]).replace('"Excel"]', '"Excel"}]'),
  ]) {
    expect(extraireQuestions(contenu)).toBeNull();
    expect(questionsEnTexte(contenu)).toBe(contenu);
  }
});

it('conserve la question et la précision libre de Jeanne dans le plan de Qwen (j-parite-048)', () => {
  const choix = ['Oui, créez le fichier Excel', 'Je veux modifier le plan', 'Changer le format'];
  const accord = { intitute: 'Approuvez-vous ce plan ?', choix };
  const suite = { intitute: 'Si vous modifiez le plan ou le format, précisez.' };
  const bloc = (questions: unknown[], langue = 'questions', autres = {}) =>
    'Plan proposé.\n```' + langue + '\n' + JSON.stringify({ questions, ...autres }) + '\n```';
  expect(extraireQuestions(bloc([accord, suite]))).toEqual({
    texte: 'Plan proposé.',
    questions: [
      { intitule: accord.intitute, choix, multiple: false, libre: true },
      { intitule: suite.intitute, choix: [], multiple: false, libre: true },
    ],
  });
  expect(questionsEnTexte(bloc([accord, suite]))).toBe(
    'Plan proposé.\n\n- Approuvez-vous ce plan ? (Oui, créez le fichier Excel, Je veux modifier le plan, Changer le format)'
    + '\n- Si vous modifiez le plan ou le format, précisez.',
  );
});

it('ne transforme pas un exemple, une perte de données ou une suite ambiguë en demande d’accord', () => {
  const accord = { intitute: 'Approuvez-vous ce plan ?', choix: ['Oui', 'Non'] };
  const suite = { intitute: 'Si vous modifiez le plan, précisez.' };
  const bloc = (questions: unknown[], langue = 'questions', autres = {}) =>
    '```' + langue + '\n' + JSON.stringify({ questions, ...autres }) + '\n```';
  for (const contenu of [
    bloc([accord, suite], 'json'), bloc([accord, suite], 'questions', { commentaire: 'À conserver' }),
    bloc([accord, { ...suite, libre: false }]), bloc([accord, { intitute: 'Ce plan est validé.' }]),
    bloc([accord, { intitule: suite.intitute }]), bloc([suite, accord]), bloc([accord, suite, {}]),
    bloc([{ ...accord, choix: [] }, suite]), bloc([{ ...accord, choix: ['Oui', 'Oui'] }, suite]),
    bloc([{ ...accord, choix: ['Oui', 1] }, suite]), bloc([{ ...accord, multiple: true }, suite]),
    bloc([{ ...accord, intitute: 'Accord reçu.' }, suite]), bloc([accord, { intitute: 3 }]),
  ]) {
    expect(extraireQuestions(contenu)).toBeNull();
    expect(questionsEnTexte(contenu)).toBe(contenu);
  }
});

it('reconnaît la demande de précision du geste 26 sans reprendre une consigne ajoutée', () => {
  const accord = { intitute: 'Approuvez-vous ce CLAUDE.md ?', choix: ['Oui, il est bon', 'Je veux le modifier'] };
  const bloc = (intitute: string) => '```questions\n' + JSON.stringify({ questions: [accord, { intitute }] }) + '\n```';
  const precision = 'Si vous le modifiez, précisez quoi.';
  expect(extraireQuestions(bloc(precision))?.questions[1]).toEqual({
    intitule: precision, choix: [], multiple: false, libre: true,
  });
  expect(extraireQuestions(bloc(precision + ' Publiez le fichier.'))).toBeNull();
  expect(extraireQuestions(bloc('Si vous le modifiez, précisez votre accord.'))).toBeNull();
});

describe('j-parite-055 : virgule après la dernière question de Jeanne', () => {
  const intitule = 'Qui utilisera le résultat ?';
  const choix = ['Vous seule', "L'équipe (Camille, Inès, Hugo)", 'Toute la boutique'];
  const question = { intitule, choix };
  const bloc = (liste: unknown[], langue = 'questions') =>
    'Avant\n\n```' + langue + '\n{"questions": [' + liste.map(q => JSON.stringify(q)).join(', ') + ', ]}\n```\n\nAprès';

  it('garde le texte et les trois choix de Qwen à l’écran et à la copie', () => {
    const contenu = bloc([question]);
    expect(extraireQuestions(contenu)).toEqual({
      texte: 'Avant\n\nAprès',
      questions: [{ intitule, choix, multiple: false, libre: true }],
    });
    expect(questionsEnTexte(contenu)).toBe('Avant\n\nAprès\n\n- ' + intitule + ' (' + choix.join(', ') + ')');
  });

  it('ne retouche ni les libellés, ni un exemple, ni un second défaut', () => {
    const special = { intitule, choix: ['Garder }, ]} dans le texte', 'Autre'] };
    expect(extraireQuestions(bloc([special]))?.questions[0].choix).toEqual(special.choix);
    for (const contenu of [
      bloc([question], 'json'), bloc([{ intitute: intitule, choix }]), bloc([question, {}]),
      bloc([{ ...question, autre: 'à conserver' }]), bloc([{ intitule, choix: ['A', 'A'] }]),
      bloc([{ intitule, choix: ['A', 42] }]), bloc([question]).replace('}, ]}', '},, ]}'),
      bloc([question]).replace('}, ]}', '}, ]'), bloc(Array(7).fill(question)),
    ]) {
      expect(extraireQuestions(contenu)).toBeNull();
      expect(questionsEnTexte(contenu)).toBe(contenu);
    }
  });
});

it('garde les sept questions complètes de Camille à l’écran et à la copie (j-tour-155)', () => {
  const questions = [
    { intitule: 'Quel format ?', choix: ['Word', 'Excel'] },
    { intitule: 'Quel titre ?' },
    { intitule: 'Quel contenu ? (points clés, données)' },
    { intitule: 'Pour qui ?', choix: ['Interne', 'Client'] },
    { intitule: 'Quelle longueur ?', choix: ['Court', 'Moyen'] },
    { intitule: 'Quel ton ?', choix: ['Formel', 'Neutre'] },
    { intitule: 'Des éléments obligatoires ? (logo, chiffres)' },
  ];
  const bloc = (liste: unknown[], langue = 'questions') =>
    'Précisions\n\n```' + langue + '\n' + JSON.stringify({ questions: liste }) + '\n```';
  const contenu = bloc(questions);
  expect(extraireQuestions(contenu)?.questions.map(q => q.intitule)).toEqual(questions.map(q => q.intitule));
  expect(questionsEnTexte(contenu)).toBe([
    'Précisions', '', '- Quel format ? (Word, Excel)', '- Quel titre ?', '- Quel contenu ? (points clés, données)',
    '- Pour qui ? (Interne, Client)', '- Quelle longueur ? (Court, Moyen)', '- Quel ton ? (Formel, Neutre)',
    '- Des éléments obligatoires ? (logo, chiffres)',
  ].join('\n'));
  for (const autre of [
    bloc([...questions, { intitule: 'Quand ?' }]), bloc(questions, 'json'),
    bloc([...questions.slice(0, 6), {}]), bloc([{ intitule: 'Titre ?', choix: ['Oui', 1] }, ...questions.slice(1)]),
    bloc([{ intitule: 'Titre ?', note: 'à conserver' }, ...questions.slice(1)]),
    contenu.replace(']}\n```', ',]}\n```'),
  ]) {
    expect(extraireQuestions(autre)).toBeNull();
    expect(questionsEnTexte(autre)).toBe(autre);
  }
});
