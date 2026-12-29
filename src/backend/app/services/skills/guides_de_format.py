"""Consignes d'écriture par format, tirées du banc du 21/12/2026 (0.93).

Méthode de Ludo : écrire la référence d'un document exigeant, comparer ce que
rendent les petits modèles, garder les consignes génériques qui rapprochent.
Aucune ne parle d'une demande du banc. Elles partent dans la consigne système
seulement quand la personne parle du format : les autres messages ne les
paient pas.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.services.oreille import entendu

_COMMUN = """
- Écris le document fini, tel que son lecteur le lira. Aucun commentaire sur le document, aucune consigne de mise en page : si l'utilisateur demande un aspect (couleurs, fond, police), il va dans `style`.
- Reprends chaque chiffre, date et nom donnés, exactement. Calcule totaux, écarts et pourcentages, et relis-les un par un avant d'envoyer.
- Conserve les unités de chaque tarif. Pour des durées, additionne les heures indiquées sans inventer de pause ou de retenue. Un nombre sans unité ne désigne pas des minutes à soustraire.
- Le lecteur du document est un tiers : vouvoie-le, même si tu tutoies l'utilisateur, sauf s'il demande le tutoiement.
- N'invente ni prix, ni unité (« de l'heure » non dit), ni référence, ni engagement, ni article de loi, ni délai, ni garantie, ni assurance, ni taux de satisfaction ou de ponctualité : le lecteur les croirait. Reprends les mots de la personne quand ils suffisent, sans inventer de précision. Omets toute mention facultative inconnue. Ce qui manque se demande dans ta réponse, jamais dans le document, même entre crochets. Pour un modèle à remplir, laisse des pointillés ou des cases vides.
- Une demande courte suffit presque toujours : prépare le document maintenant avec ce que tu as, puis propose en une phrase ce qui l'améliorerait. Ne pose une question d'abord que si le sujet lui-même manque.
"""

GUIDE_POWERPOINT = f"""
## Bien écrire un PowerPoint
L'application compose et dessine les diapositives à partir de `content`.
- Une diapositive = un bloc entre deux lignes ---, ouvert par un seul titre ##. Le premier bloc est la couverture : le titre, puis une ou deux lignes courtes. Un nombre demandé compte la couverture ; pas de diapositive « Merci ».
- Un titre dit l'idée (« Un quatrième trimestre record »), sauf si l'utilisateur a nommé ses diapositives : garde alors ses noms.
- Une idée par diapositive. Quand il y a autant d'idées que de diapositives demandées, la couverture présente la première idée avec son titre et sa donnée clé. Réserve ensuite un bloc entier à chacune des autres idées. Cinq points au plus, douze mots au plus par point.
- Change de forme d'une diapositive à l'autre, selon l'idée :
  - chiffres clés, de deux à quatre : `- **12 500 €** : chiffre d'affaires de mai`
  - points forts, de deux à quatre : `- **Un seul interlocuteur** : une phrase courte`
  - étapes ou dates : `- **Mars 2027** : ouverture`, ou une liste 1. 2. 3.
  - une seule phrase forte, ou une citation entre « » quand il faut dire des mots précis
  - un tableau Markdown pour comparer
  - un graphique : le tableau des valeurs, puis dessous la ligne `Graphique : barres ; X = Mois ; Y = Ventes (€)` (barres, courbe ou secteurs). Un par diapositive, dès que l'utilisateur en veut un ou donne une série de chiffres.{_COMMUN}"""

GUIDE_WORD = f"""
## Bien écrire un Word
- `# Titre` une seule fois, puis des parties en ##. Trois à six parties, des paragraphes courts.
- Ce qui se compare, se chiffre ou se répartit (prix, qui fait quoi pour quand, horaires) va dans un tableau Markdown, une seule fois : ne le répète pas dans le texte. Montants écrits 1 250,00 € ; les dernières lignes portent Total HT, TVA et Total TTC.
- `> ` met une phrase importante en encadré, une ou deux par document.
- Un courrier n'a ni titre ni parties. Dans l'ordre, séparés par une ligne vide : les lignes de l'expéditeur, celles du destinataire, « Ville, le date », « Objet : … », « Madame, Monsieur, », trois à cinq paragraphes, la formule de politesse, la signature. Il tient sur une page.
- La longueur demandée, sinon la plus courte qui répond : une page pour un courrier ou une fiche, deux pour une proposition ou un compte rendu.{_COMMUN}"""

GUIDE_EXCEL = f"""
## Bien écrire un Excel
- Un tableau Markdown par onglet, précédé de `## Nom court`. La première colonne a son propre en-tête (Désignation, Mois, Poste), jamais le titre du document.
- Ce qui peut changer (prix, quantité, taux, salaire) a sa cellule, et les formules la lisent : aucun de ces nombres écrit dans une formule. Au-delà de cinq hypothèses, un onglet Hypothèses.
- Garde tous les accents, noms d'onglets compris : 'Prévisionnel mensuel'!B4.
- L'unité est dans l'en-tête, « Total HT (€) », et les nombres sont nus : 1250.5. Un taux s'écrit 20 %. Pas de colonne pour répéter « € ».
- Une ligne Total ferme le tableau. Un récapitulatif (TVA par taux, synthèse) vient après une ligne vide, avec les mêmes colonnes.
- Un total par personne, par client ou par mois s'écrit en formule sur les lignes d'origine : =SUMIF(Heures!B2:B37,"Ada",Heures!D2:D37). Jamais additionné de tête.
- Un graphique se demande sous le tableau : `Graphique : courbe ; X = Mois ; Y = Ventes, Achats` (courbe, barres ou secteurs), une ligne par graphique voulu.
- Un planning ou un tableau de présence se lit en grille : une ligne par personne et une colonne par jour, ou l'inverse. Jamais une liste d'une ligne par personne et par jour.
- Un modèle à remplir (planning, suivi) a toutes ses lignes et ses colonnes, des cases vides et des formules qui l'acceptent : =IF(OR(B2="",C2=""),0,C2-B2). Une case de calcul ne contient jamais de texte comme « Repos ».{_COMMUN}"""

_FORMATS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:power\s?-?points?|pptx?|diaporamas?|diapos?|diapositives?|slides?|présentation (?:projet|visuelle|de \d|pour|à)|"
                r"support de présentation)\b", re.IGNORECASE), GUIDE_POWERPOINT),
    (re.compile(r"\b(?:excel|xlsx?|tableurs?|classeurs?|feuille de calcul)\b", re.IGNORECASE), GUIDE_EXCEL),
    (re.compile(r"\b(?:word|docx?|pdf)\b", re.IGNORECASE), GUIDE_WORD),
)

_MOTS_DE_FORMAT = ("powerpoint", "diaporama", "diapo", "diapositive", "excel", "tableur", "classeur", "word")


def guide_pour(messages: Sequence[str]) -> str:
    """Le guide du format dont parle la personne, dans son dernier message qui
    en nomme un (« vas-y » après « fais-moi un PowerPoint » le garde)."""
    signature = ""
    for message in messages:
        guides = [guide for motif, guide in _FORMATS if entendu(motif, message or "", _MOTS_DE_FORMAT)]
        if re.search(r"\b(?:[àa] (?:faire )?signer|on (?:le |la )?signe|signons)\b", message or "", re.I):
            signature = "\n- Un papier où chacun s’engage porte la signature de chacun."
        if guides:
            return "\n".join(guides[:2]) + (signature if GUIDE_WORD in guides[:2] else "")
    return signature
