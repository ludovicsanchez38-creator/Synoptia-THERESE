# Skill : document Word (docx-pro)

## Ce qu'il fait

Transforme un contenu en Markdown en document Word au format A4, prêt à envoyer : titres et styles modifiables dans Word, tableaux composés, courrier disposé comme une lettre.

## Ce que le modèle écrit

- `# Titre` une fois, `##` pour les parties, `###` pour les sous-parties.
- Listes `-` ou `1.`, `**gras**`, `*italique*`, `> ` pour un encadré.
- Tableaux Markdown : l'en-tête, une ligne `| --- |`, les données, les totaux en dernier.
- `[saut de page]`, seul sur sa ligne, commence une nouvelle page.
- Un courrier n'a pas de titre : expéditeur, destinataire, date, objet, appel, corps, politesse, signature.

Les consignes complètes sont dans `guides_de_format.py` et `prompts_de_code.py`.

## Aspect

Dans cet ordre : ce que l'utilisateur demande, la charte enregistrée dans les Paramètres, puis le défaut ci-dessous.

- **Police** : Calibri (titres), Calibri (corps)
- **Titres** : #0F1E6D, texte #1A1A2E, papier blanc
