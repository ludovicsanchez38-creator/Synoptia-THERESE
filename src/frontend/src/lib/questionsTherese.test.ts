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
