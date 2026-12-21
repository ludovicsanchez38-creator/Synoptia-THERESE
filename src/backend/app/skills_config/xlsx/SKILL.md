# Skill : classeur Excel (xlsx-pro)

## Ce qu'il fait

Transforme des tableaux Markdown en classeur : un onglet par tableau, des formules qui se recalculent, les graphiques demandés, une page A4 à l'impression.

## Ce que le modèle écrit

```markdown
## Ventes
| Mois | Quantité | Prix (€) | Total (€) |
| --- | --- | --- | --- |
| Avril | 12 | 48 | =B2*C2 |
| Mai | 15 | 48 | =B3*C3 |
| Total | | | =SUM(D2:D3) |
Graphique : courbe ; X = Mois ; Y = Total (€)
```

Formules en anglais avec des virgules ; l'en-tête est la ligne 1. Un graphique par ligne `Graphique : …`.

## Aspect

Dans cet ordre : ce que l'utilisateur demande, la charte enregistrée dans les Paramètres, puis le défaut ci-dessous.

- **En-têtes** : fond #0F1E6D, texte blanc ; totaux en gras sur fond clair
- **Cases à modifier** : fond #FFF8E1
- **Police corps** : Calibri 11pt
