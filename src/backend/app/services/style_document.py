"""Style des documents produits : demande, puis charte, puis défaut (0.93).

Avant la 0.93, « fond blanc, accent terracotta » était perdu : le PowerPoint
sortait toujours sur fond marine et le Word toujours en bleu, quel que soit le
modèle. La charte des Paramètres (« Profil d'export ») ne pilotait que les
exports Word de l'Atelier.

La règle est ici, à un seul endroit, pour Word, PowerPoint et Excel :

1. ce que la personne demande dans ses messages ;
2. la charte des Paramètres, si elle a été enregistrée ;
3. le thème par défaut.

La lecture de la demande est faite par le moteur, dans les mots de la
personne. Elle ne retient une couleur que dans une tournure de style
(« fond… », « accent… », « titres en… », « couleurs du salon : … ») : une
façade à repeindre ou des poubelles jaunes ne colorent pas le document.
"""

from __future__ import annotations

import colorsys
import copy
import math
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from app.services.export_profile import ExportProfile, export_profile_path, load_export_profile

# --- Couleurs nommées ---------------------------------------------------------

#: Nom sans accent -> couleur. Les nuances (« foncé », « clair ») s'ajoutent.
COULEURS: dict[str, str] = {
    "blanc": "FFFFFF", "blanc casse": "FAF7F2", "creme": "FBF5EA", "ivoire": "FBF8EF", "ecru": "F5EFE0",
    "beige": "E8DCC8", "sable": "E3D3B4", "noir": "111111", "anthracite": "2F343B", "gris anthracite": "2F343B",
    "ardoise": "3F4A56", "gris ardoise": "3F4A56", "gris": "6B7280", "gris perle": "D5D8DC", "argent": "A8ADB4",
    "taupe": "8B7D6B", "bleu": "1F5FBF", "bleu nuit": "0F1B3D", "bleu marine": "14284B", "marine": "14284B",
    "bleu roi": "1E40AF", "bleu ciel": "5BA7DB", "bleu canard": "0F6674", "bleu petrole": "12525E",
    "petrole": "12525E", "bleu electrique": "1D4ED8", "bleu acier": "3B6C94", "bleu lavande": "7C83C9",
    "lavande": "8A7FC4", "indigo": "3F3D9E", "turquoise": "14A39A", "cyan": "0891B2", "azur": "2B7FC9",
    "vert": "2E7D4F", "vert sapin": "1E4D37", "sapin": "1E4D37", "vert foret": "1F5B3A", "vert olive": "6B7440",
    "olive": "6B7440", "vert sauge": "7D9179", "sauge": "7D9179", "vert d'eau": "7FB8A4", "vert pomme": "6FA82B",
    "vert menthe": "5DB89A", "menthe": "5DB89A", "vert emeraude": "0F7F5C", "emeraude": "0F7F5C", "kaki": "6E6A45",
    "vert bouteille": "17472F", "rouge": "C2282D", "rouge brique": "A3422C", "brique": "A3422C",
    "bordeaux": "6E1B2E", "lie de vin": "5E1B2F", "grenat": "7A1E2C", "carmin": "9E1B32", "corail": "E2674F",
    "saumon": "E48F77", "terracotta": "B8532F", "terre cuite": "B8532F", "rouille": "A4501F", "ocre": "C0882D",
    "ocre jaune": "CF9A2F", "ocre rouge": "A4552F", "orange": "D9680F", "abricot": "E79A5C", "mandarine": "E0701A",
    "jaune fluo": "FFFF00", "jaune fluorescent": "FFFF00",
    "jaune": "E3B019", "jaune moutarde": "C4921A", "moutarde": "C4921A", "dore": "C9A24A", "or": "C9A24A",
    "miel": "CB8E22", "cuivre": "A9643A", "bronze": "8A6A3B", "marron": "6B4226", "brun": "5E3E2A",
    "chocolat": "4E3023", "caramel": "A9683A", "camel": "B68A57", "rose": "C8447A", "rose poudre": "DDB0AE",
    "vieux rose": "B5727A", "fuchsia": "C01F7A", "magenta": "BE1A78", "framboise": "B3224F", "violet": "6D3FA8",
    "prune": "5A2A52", "aubergine": "45243F", "mauve": "9A78B8", "lilas": "A892CF", "parme": "A892CF",
}

_NUANCES = {
    "fonce": -0.36, "foncee": -0.36, "sombre": -0.42, "profond": -0.32, "profonde": -0.32,
    "clair": 0.42, "claire": 0.42, "pale": 0.55, "pastel": 0.55, "doux": 0.3, "douce": 0.3,
}


def _plat(texte: str) -> str:
    """Minuscules sans accents, longueur et apostrophes régularisées."""
    texte = unicodedata.normalize("NFKD", texte.replace("’", "'").replace("œ", "oe"))
    return "".join(c for c in texte if not unicodedata.combining(c)).lower()


_NOMS = "|".join(re.escape(nom).replace(r"\ ", r"[\s-]+") for nom in sorted(COULEURS, key=len, reverse=True))
#: « vert foncé », « rouges », « #B8532F ».
_COULEUR = (
    # « Encore », « trésor » : le mot « or » ne s'y lit pas.
    rf"(?:#[0-9a-f]{{6}}\b|(?<!\w)(?:{_NOMS})(?:e?s|e)?(?:[\s-]+(?:{'|'.join(_NUANCES)}|vif|vive|uni|mat)s?)?(?![\w-]))"
)
_LIEN = r"(?:\s*(?:,|/|\+|&|\bet\b|\bavec\b|\bou\b)\s*(?:(?:du|de la|le|la|un|une|en|touches? de|des touches de)\s+)?)"
_SUITE_DE_COULEURS = rf"{_COULEUR}(?:{_LIEN}{_COULEUR})*"
_ARTICLE = r"(?:\s+(?:en|de|un|une|le|la|du|est|sont|soit|:|couleur|tout|bien|sur)\b|\s*[:=(])*\s*"

#: Les lieux dont les couleurs sont celles du document. « Couleurs de la
#: façade », « couleur des volets » décrivent le sujet, pas le document.
_PORTEURS = (
    "salon|entreprise|boite|societe|boutique|marque|charte|logo|club|asso|association|restaurant|resto|gite|cabinet|"
    "agence|ecole|equipe|commune|mairie|maison|magasin|atelier|garage|hotel|commerce|enseigne|domaine|ferme|studio|"
    "site|etablissement|structure|activite|vitrine|epicerie|boulangerie|camping|mas|bureau|centre|institut"
)
_DOCUMENTS = (
    "presentation|powerpoint|ppt|pptx|diaporama|slides?|diapos?|diapositives?|document|word|docx|excel|xlsx|"
    "tableau|classeur|livret|fichier|rapport|dossier|plaquette|deck|support"
)

_FOND_RE = re.compile(rf"\bfonds?{_ARTICLE}(?P<c>{_COULEUR})")
#: « Fond blanc et vert sauge », « fond crème, bordeaux » : ce qui suit le fond est l'accent, pas un détail à taire.
_APRES_LE_FOND_RE = re.compile(rf"\bfonds?{_ARTICLE}{_COULEUR}(?P<c>(?:{_LIEN}{_COULEUR})+)")
_FOND_CLAIR_RE = re.compile(r"\b(?:fonds?|theme|mode|version)\s+(?:bien\s+|plutot\s+)?(?P<t>clairs?|sombres?|fonces?|noirs?)\b")
_ACCENT_RE = re.compile(
    rf"\baccents?{_ARTICLE}(?P<c>{_SUITE_DE_COULEURS})"
    rf"|\b(?:couleur|teinte)s?\s+(?:principale|dominante|d'accent)s?{_ARTICLE}(?P<c2>{_SUITE_DE_COULEURS})"
    rf"|\b(?:touches?|pointes?|details?|filets?|rehauts?)\s+(?:de\s+|en\s+)?(?P<c3>{_SUITE_DE_COULEURS})"
)
_TITRES_RE = re.compile(
    rf"\b(?:titres?|sous-titres?|en-?tetes?|bandeaux?|intitules?)\b[^.;:\n]{{0,30}}?\b(?:en|de couleur|couleur)\s+(?P<c>{_COULEUR})"
    rf"|\b(?:titres?|en-?tetes?|bandeaux?)\s*:?\s+(?P<c2>{_COULEUR})"
)
_COULEURS_DE_RE = re.compile(
    rf"\bcouleurs?\s+(?:du|de la|de l'|de l|de mon|de ma|de mes|de notre|de nos|de votre|des)\s*(?:{_PORTEURS})s?"
    rf"[^.;\n]{{0,40}}?(?P<c>{_SUITE_DE_COULEURS})"
    rf"|\b(?:mes|nos|vos|aux)\s+couleurs?\b[^.;\n]{{0,30}}?(?P<c2>{_SUITE_DE_COULEURS})"
    # « Ajoute une colonne Couleur : vert, bleu, rouge » : le contenu d'une colonne, pas l'aspect du fichier.
    rf"|(?<!colonne )(?<!colonne « )(?<!colonne \")(?<!ligne )(?<!champ )\bcouleurs?\s*(?:a utiliser|souhaitees?|voulues?|du (?:document|powerpoint|fichier|word))?\s*[:=]\s*(?P<c3>{_SUITE_DE_COULEURS})"
)
#: Entre le mot de style et la couleur, seuls ces mots passent : « ton pierre
#: et blanc cassé » (une façade) ou « maison provençale, volets bleus »
#: décrivent le sujet.
_ADJECTIFS_DE_STYLE = (
    "sobres?|epuree?s?|aeree?s?|modernes?|simples?|elegante?s?|chics?|chaleureu(?:x|ses?)|claire?s?|lumineu(?:x|ses?)|"
    "sombres?|minimalistes?|classiques?|professionnel(?:le)?s?|raffinee?s?|naturel(?:le)?s?|douce?s?|doux"
)
_ENTRE = (
    rf"(?:[\s:,=()-]|\b(?:en|dans|les?|la|des?|du|et|avec|une?|tres|plutot|assez|bien|tons?|teintes?|couleurs?|"
    rf"{_ADJECTIFS_DE_STYLE}|{_DOCUMENTS}|{_PORTEURS})\b){{0,14}}"
)
_STYLE_RE = re.compile(
    rf"\b(?:styles?|themes?|charte|palette|design|ambiance|look|tons?|teintes?|graphisme)\b{_ENTRE}(?P<c>{_SUITE_DE_COULEURS})"
    rf"|\b(?:{_DOCUMENTS})\s+(?:tout\s+)?en\s+(?P<c2>{_COULEUR}(?:{_LIEN}{_COULEUR})+)"
)
#: « Gros caractères, bordeaux » : la couleur suit ce qu'elle colore.
_ECRITURE_RE = re.compile(
    rf"\b(?:caracteres|lettres|ecriture)\s*,?\s*(?:en\s+|couleur\s+)?(?P<c>{_SUITE_DE_COULEURS})"
    rf"|(?P<c2>{_SUITE_DE_COULEURS})\s*,?\s*(?:et\s+|en\s+)?(?:tres\s+)?(?:gros|grands?)\s+(?:caracteres|lettres)\b"
)
#: « Fond noir et texte jaune » : une couleur vive de texte est l'accent ; « texte noir » n'en est pas un.
_TEXTE_RE = re.compile(rf"\btextes?\s+(?:(?:en|de couleur|couleur)\s+)?(?P<c>{_COULEUR})")
#: Une retouche nomme la couleur, pas ce qu'elle colore : « mets-le en vert »,
#: « la même chose en orange », « remplace le bleu par du vert ». « Mets en
#: rouge les montants négatifs » vise autre chose que le document.
_LE_DOCUMENT = rf"(?:{_DOCUMENTS}|lettre|courrier|affiche|page|fiche|mise en page|tout|ca|cela)"
_RETOUCHE_RE = re.compile(
    rf"\b(?:re)?(?:mets|mettre|met|mettez|passe[rz]?|fais|faire|faites)(?:[-\s]+(?:le|la|les|moi|ca|cela|tout))+\s+(?:plutot\s+)?en\s+"
    rf"(?P<c>{_SUITE_DE_COULEURS})(?!\s+(?:les?|la|l'|ce|ces|mon|ma|mes|si|quand|tout|toutes?|tous|sur)\b)"
    rf"|\b(?:re)?(?:mets|mettre|met|mettez|passe[rz]?)\s+(?:(?:le|la|les|mon|ma|mes|ce|cette|tout)\s+)*{_LE_DOCUMENT}\s+(?:plutot\s+)?en\s+(?P<c1>{_SUITE_DE_COULEURS})"
    rf"|\b(?:la|le) meme(?:\s+(?:chose|document|lettre|{_DOCUMENTS}))?\s+(?:mais\s+)?en\s+(?P<c2>{_SUITE_DE_COULEURS})"
    rf"|(?:^|[.!?\n]\s*)(?:(?:et|mais|non|finalement|en fait)\s*,?\s+)?plutot\s+en\s+(?P<c3>{_SUITE_DE_COULEURS})"
    rf"|\b(?:change[rz]?|remplace[rz]?)\s+(?:le|la|les)\s+(?:{_COULEUR}|couleurs?)\s*(?:,|:|par|en|pour|et)\s*(?:mets\s+)?(?:du\s+|le\s+|de la\s+|en\s+)?(?P<c4>{_COULEUR})"
)
#: « Mets « Volpi Plomberie » en vert », « mets le total en rouge » : un
#: passage du document, pas le document.
_ENTRE_GUILLEMETS_RE = re.compile(r"[«“\"]\s*(?P<t>[^«»“”\"\n]{2,120}?)\s*[»”\"](?=(?P<suite>[^\n]{0,160}))")
#: « « Total (h) » et « Total » en rouge » : la couleur vaut pour toute la liste.
_AUTRES_CITES_RE = re.compile(r"^(?:\s*(?:,|et|ou)\s*[«“\"][^«»“”\"\n]{2,60}[»”\"])+")
#: « en rouge », « en gras et en rouge », « souligné » : l'aspect d'un passage.
_ASPECT = rf"(?:en\s+(?:{_COULEUR}|gras|italiques?)|gras\b|italiques?\b|soulignee?s?\b)"
_ASPECTS = rf"{_ASPECT}(?:\s*(?:,|et|\+)\s*(?:aussi\s+)?{_ASPECT})*"
_ASPECT_APRES_RE = re.compile(rf"\s*\)?\s*,?\s*(?:(?:soit|est|sera|ecrit|bien|plutot|et|aussi)\s+){{0,3}}(?P<a>{_ASPECTS})")
#: « En rouge foncé : « Foie gras », « Bûche » » : la liste suit son aspect.
_ASPECT_AVANT_RE = re.compile(
    rf"(?:^|[\s(])(?P<a>{_ASPECTS}|{_COULEUR})\s*(?:(?:pour|sur)\s+)?(?:(?:les?|la|l'|ces|chaque|chacun des?)\s*[a-z' ]{{0,40}}?)?\s*[:=(-]?\s*$")
_CITES_AVANT_RE = re.compile(r"(?:[«“\"][^«»“”\"\n]{2,120}[»”\"]\s*(?:,\s*et|,|et|ou|puis|ainsi que|/|-)?\s*)+$")
_FIN_DE_CONSIGNE_RE = re.compile(r"[.;!?\n](?=[^«»“”]*$)")
_PASSAGE_RE = re.compile(
    rf"(?:^|[.;,!?\n]\s*|\b(?:et|puis|mais)\s+)(?:mets|mettez|ecris|affiche|colore)\s+(?P<t>[^.;,:!?\n«»\"]{{2,60}}?)\s+(?:en (?P<g>gras) et\s+)?en\s+(?P<c>{_COULEUR}|gras\b)"
)
#: « … et la colonne Statut en vert » : la suite d'une énumération.
_PASSAGE_SUIVANT_RE = re.compile(rf"\s*(?:,|et|,\s*et)\s+(?P<t>(?:le |la |les |l')[^.;,:!?\n«»\"]{{2,60}}?|(?:mon|ma|mes|notre|nos) [^.;,:!?\n«»\"]{{2,60}}?)\s+en\s+(?P<c>{_COULEUR}|gras\b)")
#: « Mon nom », « la phrase sur les devis » : le modèle, qui a le document,
#: donne les mots exacts dans l'argument `style`.
_PASSAGE_A_TRADUIRE_RE = re.compile(r"^(?:mon|ma|mes|notre|nos)\b|^(?:la |les |ce |cette |le )?(?:phrases?|passages?|paragraphes?|parties?|dates?|adresses?|montants?|prix|noms?)\b")
#: « Les prix en rouge », « souligne les tarifs » : tous les montants écrits, sans attendre le modèle.
_LES_PRIX = r"(?:tous\s+)?(?:les|mes)\s+(?:prix|tarifs|montants)"
_PRIX_RE = re.compile(
    rf"\b(?:mets|mettez|mettre|ecris|affiche|colore)\s+(?:aussi\s+|bien\s+)?{_LES_PRIX}\s+(?P<a>{_ASPECTS})|\b(?P<s>souligne)[rz]?\s+(?:aussi\s+|bien\s+)?{_LES_PRIX}(?=\s*(?:[,.;!?\n]|$|et\b|en\b))"
    rf"|(?:,|\bet|\bavec)\s+{_LES_PRIX}\s+(?P<a2>{_ASPECTS})")
PRIX = "les prix"
_MONTANT_ECRIT_RE = re.compile(r"(?<![\w,.])\d[\d\u00a0\u202f ]*(?:[.,]\d{1,2})?\s?(?:€|euros?\b)")
_ARTICLES_RE = re.compile(r"^(?:(?:le|la|les|l'|un|une|ce|cette|moi|mots?|ligne|colonne|cases?)\s*(?:de\s+|du\s+)?(?<=[\s'])\s*)+")
#: Un document qui se lit de loin : une affiche, une consigne au mur.
_GRAND_RE = re.compile(
    r"\b(?:gros|grands?)\s+(?:caracteres|texte|lettres)\b|\b(?:grosse|grande)\s+(?:police|ecriture|taille de (?:texte|police))\b"
    r"|\b(?:ecri(?:t|te|s|re)|police|texte|caracteres)\s+(?:en\s+)?(?:tres\s+|bien\s+|assez\s+)?(?:gros|grands?)\b"
    r"|\bli(?:se|sent|re|sible|sibles)\s+(?:meme\s+)?de\s+loin\b"
    # Une retouche compare : « écris plus gros », « le texte est trop petit ».
    r"|\becri(?:s|t|re|te|vez)\s+(?:(?:le|la|les|tout|ca|en|un peu|beaucoup|encore|bien)\s+){0,3}plus\s+(?:gros|grand)\b"
    r"|\b(?:texte|police|ecriture|caracteres|lettres)\s+(?:(?:en|un peu|beaucoup|encore|bien)\s+){0,2}plus\s+(?:gros(?:se)?s?|grande?s?)\b"
    r"|\bmets(?:[-\s](?:le|la|les|moi|ca|tout))*\s+en\s+(?:(?:un peu|beaucoup|encore)\s+)?plus\s+(?:gros|grand)\b"
    r"|\bagrandi(?:s|r|ssez|t)?\s+(?:un peu\s+|encore\s+)?(?:le texte|la police|l'ecriture|les caracteres|les lettres|tout)\b"
    r"|\baugmente[rz]?\s+(?:un peu\s+)?la\s+(?:taille|police)\b"
    r"|\b(?:texte|police|ecriture|caracteres|lettres)\s+(?:(?:est|sont|un peu|beaucoup|encore|bien)\s+){0,2}trop\s+petite?s?\b"
    # « Le local est trop petit » parle du sujet ; « C'est trop petit », seul, parle du document.
    r"|(?:^|[.!?\n]\s*)c'est\s+(?:(?:un peu|beaucoup|encore|bien|vraiment)\s+)?(?:ecrit\s+)?trop\s+petit(?=\s*(?:$|[.,;!?]|a lire|pour (?:lire|l'imprim)))"
)
#: Le retour : « finalement c'est trop gros », « remets une taille normale ».
_PETIT_RE = re.compile(
    r"\btaille\s+(?:normale|habituelle|standard)\b|\b(?:texte|police|ecriture|caracteres|lettres|c'est|est)\s+(?:(?:est|sont|un peu|beaucoup|vraiment)\s+){0,2}trop\s+(?:gros(?:se)?s?|grande?s?)\b"
    r"|\b(?:ecri(?:s|t|re|te|vez)|texte|police|ecriture|caracteres|lettres)\s+(?:(?:en|un peu|beaucoup|encore)\s+){0,2}plus\s+petite?s?\b"
)
#: « Centre tout », « le texte centré », « au milieu de la page ». « Le centre de
#: formation », « centre-ville » ou « centre la réunion sur le budget » n'en sont pas.
_A_CENTRER = r"(?:tout|toutes?\s+les\s+lignes|le\s+tout|l'ensemble|le\s+texte|les\s+textes|le\s+contenu|la\s+page|le\s+document|le\s+menu|la\s+lettre|l'affiche)"
_CENTRER_RE = re.compile(
    rf"\bcentre[rz]?(?:[-\s]moi)?\s+{_A_CENTRER}\b|(?:^|[.;,!?\n]\s*|\bet\s+)centre[rz]?-(?:le|la|les)\b"
    rf"|\b(?:{_A_CENTRER}|texte|contenu|mise\s+en\s+page|document|menu)\s+(?:soit\s+|bien\s+|entierement\s+)?centree?s?\b(?!-|\s+(?:de|du|d'|commercial|sur|social))"
    r"|\bau\s+(?:centre|milieu)\s+de\s+la\s+(?:page|feuille)\b"
    # « Écris gros, centré, souligne les prix » : le mot seul, entre deux virgules.
    # « Rosé 9,90. centrée, titres en lie de vin » : le mot ouvre aussi la phrase (0.94).
    r"|(?:(?:,|\bet|\ben)\s+|(?:^|[.;!?\n])\s*)(?:tout\s+|bien\s+)?centree?s?(?=\s*(?:[,.;!?\n]|$|et\b))"
)
_CENTRER_LE_TITRE_RE = re.compile(r"\bcentre[rz]?(?:[-\s]moi)?\s+(?:le|les|mon)\s+(?:grand\s+)?titres?\b|\btitres?\s+(?:soit\s+|bien\s+)?centree?s?\b(?!-|\s+(?:de|du|d'|sur))")
_ALIGNER_RE = re.compile(r"\b(?:aligne\w*|remets?|remettre|cale\w*)\b[^.;\n]{0,30}?\ba\s+gauche\b|\b(?:enleve|retire|annule)\w*\s+le\s+centrage\b|\b(?:pas|plus|ne\s+\w+\s+plus)\s+centree?s?\b")
_UNE_COULEUR_RE = re.compile(_COULEUR)
_RETRAIT_RE = re.compile(r"\b(?:enleve[rz]?|retire[rz]?|supprime[rz]?|vire[rz]?|change[rz]?|remplace[rz]?|ote[rz]?)\s+(?:[^.;\n]{0,60}\b(?:et|,)\s+)?(?:moi\s+)?(?:ce |le |la |les |ces )?$")
_NEGATION_RE = re.compile(r"(?:\bpas de|\bpas d'|\bpas en|\bsans|\bevite[rsz]?|\bni|\bjamais de|\bplus de|\bnon,?|\bau lieu d[eu])\s+(?:\w+\s+){0,2}$")
_POLICE_RE = re.compile(r"\b(?:police|typo(?:graphie)?|font)\s+(?:de caracteres?\s+)?(?:en\s+|:\s*|=\s*)?(?P<p>arial|calibri|cambria|garamond|georgia|helvetica|verdana|trebuchet(?: ms)?|times(?: new roman)?|tahoma|century gothic|segoe ui|aptos|candara|corbel|constantia|palatino(?: linotype)?|book antiqua|rockwell|futura|gill sans(?: mt)?|didot|optima)\b")
#: « Reprends ma charte » : la demande précédente ne vaut plus.
_RETOUR_CHARTE_RE = re.compile(r"\b(?:ma|notre|la)\s+charte\b(?![^.\n]{0,60}#)|\bmes couleurs habituelles\b|\bstyle habituel\b|\bstyle par defaut\b")
#: Le gras, l'italique ou le souligné demandés : le modèle dit quels mots, sans toucher aux couleurs.
_MISE_EN_VALEUR_RE = re.compile(r"\ben\s+(?:gras|italiques?)\b|\bsoulignee?s?\b|\bsouligne[rz]?\s+(?:«|\"|(?:le|la|les|mon|ma|mes)\s+(?:mots?|titres?|prix|total|totaux|dates?|noms?|montants?|lignes?|phrases?|adresses?|numeros?|telephone|plats?)\b)")
#: Mots qui montrent que la personne parle d'aspect : sans eux, le style que
#: propose le modèle n'est pas celui de la personne.
_PARLE_DE_STYLE_RE = re.compile(
    r"\b(?:couleurs?|styles?|fonds?|themes?|charte|ambiance|tons?|design|look|police|typo|accents?|palette|sobre|"
    r"coloree?s?|elegante?|chic|chaleureu(?:x|se)|esprit|graphi(?:que|sme)|caracteres|lettres|ecriture|"
    r"plus gros|plus grosse|plus grand|trop petit|agrandi[rs]?)\b"
)
_AMBIANCE_RE = re.compile(
    rf"\b(?:styles?|themes?|ambiance|esprit|look|design|rendu|mise en page)\b{_ENTRE}(?P<a>clair|lumineu(?:x|se)|epuree?|"
    r"minimaliste|sobre|professionnel(?:le)?|classique|institutionnel(?:le)?|corporate|sombre|nuit|chaleureu(?:x|se)|"
    r"chaud|artisanal|terroir|provencale?|rustique|nature|naturel(?:le)?|vegetale?|ecologique|elegante?|chic|"
    r"raffinee?|luxe|premium)\b"
    rf"|\b(?:{_DOCUMENTS})\s+(?:tres\s+|plutot\s+|bien\s+|assez\s+)?(?P<b>sombre|sobre|epuree?|elegante?|chic|"
    r"chaleureu(?:x|se)|minimaliste)\b"
)
#: Thèmes nommés par une ambiance : (fond, accent, second accent).
THEMES: dict[str, tuple[str, str, str]] = {
    "clair": ("FFFFFF", "1F4E79", "D9822B"),
    "nuit": ("0B1226", "22D3EE", "E11D8D"),
    "chaleureux": ("FCF7F0", "B8532F", "7D8F69"),
    "nature": ("FFFFFF", "2F6B4F", "C0882D"),
    "elegant": ("FBF9F5", "7A5C2E", "2F343B"),
}
_AMBIANCES = (
    (r"clair|lumineu", "clair"), (r"sombre|nuit", "nuit"),
    (r"chaleureu|chaud|artisanal|terroir|provencal|rustique", "chaleureux"),
    (r"natur|vegetal|ecologique", "nature"), (r"elegant|chic|raffine|luxe|premium", "elegant"),
)
#: « Sobre », « professionnel » : la charte enregistrée y répond déjà.
_THEME_DISCRET = "clair"

POLICE_PAR_DEFAUT = "Calibri"
#: Présente sur Windows, macOS et (par son équivalent de même chasse) Linux :
#: les diapositives gardent la mise en page mesurée par le moteur.
POLICE_DES_DIAPOSITIVES = "Arial"


# --- Calculs de couleur --------------------------------------------------------


def _rvb(couleur: str) -> tuple[float, float, float]:
    c = couleur.lstrip("#")
    return int(c[0:2], 16) / 255, int(c[2:4], 16) / 255, int(c[4:6], 16) / 255


def _hexa(r: float, v: float, b: float) -> str:
    return "".join(f"{round(max(0.0, min(1.0, x)) * 255):02X}" for x in (r, v, b))


def melange(a: str, b: str, part: float) -> str:
    """`part` de b dans a (0 : a seul, 1 : b seul)."""
    (r1, v1, b1), (r2, v2, b2) = _rvb(a), _rvb(b)
    return _hexa(r1 + (r2 - r1) * part, v1 + (v2 - v1) * part, b1 + (b2 - b1) * part)


def luminance(couleur: str) -> float:
    def lineaire(x: float) -> float:
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4

    r, v, b = (lineaire(x) for x in _rvb(couleur))
    return 0.2126 * r + 0.7152 * v + 0.0722 * b


def contraste(a: str, b: str) -> float:
    haut, bas = sorted((luminance(a), luminance(b)), reverse=True)
    return (haut + 0.05) / (bas + 0.05)


def est_sombre(fond: str) -> bool:
    """Le blanc s'y lit mieux que le noir."""
    return contraste(fond, "FFFFFF") >= contraste(fond, "111111")


def _ecart(a: str, b: str) -> float:
    """Distance simple entre deux couleurs, de 0 à 1."""
    carre: float = sum((x - y) ** 2 for x, y in zip(_rvb(a), _rvb(b), strict=True)) / 3
    return math.sqrt(carre)


def lisible_sur(couleur: str, fond: str, minimum: float = 4.5) -> str:
    """La même teinte, foncée ou éclaircie jusqu'à se lire sur ce fond."""
    vers = "FFFFFF" if est_sombre(fond) else "000000"
    for pas in range(0, 21):
        essai = melange(couleur, vers, pas / 20)
        if contraste(essai, fond) >= minimum:
            return essai
    return vers


def _nuance(couleur: str, delta: float) -> str:
    teinte, clarte, saturation = colorsys.rgb_to_hls(*_rvb(couleur))
    clarte = clarte * (1 + delta) if delta < 0 else clarte + (1 - clarte) * delta
    return _hexa(*colorsys.hls_to_rgb(teinte, clarte, saturation))


def _couleur_lue(texte: str) -> str | None:
    """« vert fonce » ou « #b8532f » (texte déjà mis à plat) -> hexadécimal."""
    texte = re.sub(r"[\s-]+", " ", texte.strip())
    if texte.startswith("#"):
        return texte[1:7].upper()
    mots = texte.split(" ")
    delta = 0.0
    if len(mots) > 1 and texte not in COULEURS:
        derniere = mots[-1].rstrip("s")
        if derniere in _NUANCES or mots[-1] in _NUANCES:
            delta = _NUANCES.get(derniere, _NUANCES.get(mots[-1], 0.0))
            mots = mots[:-1]
        elif derniere in ("vif", "vive", "uni", "mat"):
            mots = mots[:-1]
    nom = " ".join(mots)
    for candidat in (nom, re.sub(r"(?:es|s|e)$", "", nom), re.sub(r"s$", "", nom)):
        if candidat in COULEURS:
            return _nuance(COULEURS[candidat], delta) if delta else COULEURS[candidat]
    if nom == "blanche":
        return COULEURS["blanc"]
    return None


# --- La suite d'une couleur : « un vert plus foncé », « remets les couleurs d'avant » ---


@dataclass(frozen=True)
class Nuance:
    """Ce que « plus foncé » change à la couleur du moment : sa clarté, sa vivacité."""

    clarte: float
    vivacite: float
    #: Les mots de la personne : « plus foncé ».
    dite: str
    #: « Un vert plus foncé » nomme la couleur ; « plus foncé » tout court la reprend.
    couleur: str | None = None
    nom: str = ""

    def appliquer(self, couleur: str) -> str:
        teinte, clarte, saturation = colorsys.rgb_to_hls(*_rvb(_nuance(couleur, self.clarte)))
        return _hexa(*colorsys.hls_to_rgb(teinte, clarte, min(1.0, saturation * self.vivacite)))


_PLUS_SOMBRE, _PLUS_CLAIR, _PLUS_DOUX, _PLUS_VIF = (-0.3, 1.0), (0.28, 1.0), (0.2, 0.6), (0.0, 1.5)
#: Adjectif -> (« plus … », « trop … » ou « moins … »).
_SENS = {
    **dict.fromkeys(("fonce", "sombre", "soutenu", "profond", "intense"), (_PLUS_SOMBRE, _PLUS_CLAIR)),
    **dict.fromkeys(("clair", "lumineux", "pale"), (_PLUS_CLAIR, _PLUS_SOMBRE)),
    **dict.fromkeys(("doux", "douce", "discret", "discrete", "sobre", "pastel"), (_PLUS_DOUX, _PLUS_VIF)),
    **dict.fromkeys(("vif", "vive", "flashy", "criard", "fluo", "eclatant", "voyant", "agressif"), (_PLUS_VIF, _PLUS_DOUX)),
    **dict.fromkeys(("terne", "fade"), (_PLUS_DOUX, _PLUS_VIF)),
}
_NUANCE_DITE_RE = re.compile(rf"\b(?:(?P<peu>un (?:tout )?(?:petit )?peu|legerement|un (?:petit )?(?:poil|chouia|cran|tantinet|soupcon|brin|iota)|une (?:petite )?idee|a peine)\s+)?(?:(?:encore|beaucoup|bien|nettement|bcp)\s+)?(?P<sens>plus|moins|trop)\s+(?P<a>{'|'.join(_SENS)})(?:es?|s)?\b")
_MOTS_AUTOUR_D_UNE_NUANCE = frozenset(
    ["un", "une", "le", "la", "les", "l", "de", "du", "d", "en", "dans", "mets", "met", "mettre", "mettez", "fais", "faire", "passe", "passer", "je", "j", "voudrais", "veux", "aimerais", "prefere", "preferais", "tu", "peux", "pourrais", "me", "moi", "svp", "stp", "s", "te", "t", "il", "elle", "plait", "merci", "c", "ce", "ca", "est", "etait", "trop", "mais", "et", "ou", "alors", "donc", "plutot", "juste", "finalement", "encore", "non", "oui", "ok", "bon", "couleur", "teinte", "ton", "vert", "faut", "faudrait", "on", "y", "a", "que", "qu", "soit", "serait", "mieux", "bien", "stp", "the", "ton", "tons", "tout", "toujours", "assez", "pas", "maintenant", "pour", "document", "fichier", "rends", "gout", "mon", "trouve", "peu", "petit", "poil"])
#: « Éclaircis un peu », « fonce-le », « tu peux adoucir ? » : la nuance dans le verbe (0.93, passe 8).
_NUANCE_EN_VERBE_RE = re.compile(r"\b(?:(?P<clair>eclairci(?:s|r|ssez)?)|(?P<fonce>(?:assombri|obscurci)(?:s|r|ssez)?|foncer?(?=\s*-?\s*(?:l[ea]s?\b|un (?:petit )?peu|legerement)))|(?P<doux>adouci(?:s|r|ssez)?|attenue[rz]?)|(?P<vif>raviver?|avive[rz]?))\b")


def _verbes_en_nuances(plat: str) -> str:
    """« Éclaircis un peu » se lit « un peu plus clair »."""
    trouve = _NUANCE_EN_VERBE_RE.search(plat)
    if trouve is None or _NUANCE_DITE_RE.search(plat):
        return plat
    reste = plat[:trouve.start()] + " " + plat[trouve.end():]
    peu = re.search(r"\b(?:un (?:petit )?(?:peu|poil|chouia|brin)|legerement)\b", reste)
    if peu:
        reste = reste[:peu.start()] + " " + reste[peu.end():]
    return f"{'un peu ' if peu else ''}plus {trouve.lastgroup} {reste}"


def nuance_relative(message: str) -> Nuance | None:
    """« Un vert plus foncé », « c'est trop flashy », « plus clair stp » : la couleur du moment change de nuance. None dès que la
    phrase vise autre chose (« écris le total en plus foncé », « une peinture d'un vert plus foncé dans les travaux »)."""
    plat = _verbes_en_nuances(_plat(message or ""))
    dites = list(_NUANCE_DITE_RE.finditer(plat))
    if not dites:
        return None
    couleurs = list(_UNE_COULEUR_RE.finditer(plat))
    reste = _UNE_COULEUR_RE.sub(" ", _NUANCE_DITE_RE.sub(" ", plat))
    if len(couleurs) > 1 or any(m not in _MOTS_AUTOUR_D_UNE_NUANCE for m in re.findall(r"[a-z0-9]+", reste)):
        return None
    # « C'est trop flashy, un vert plus doux » : ce qu'elle veut passe avant ce qu'elle reproche.
    dite = next((d for d in reversed(dites) if d["sens"] != "trop"), dites[-1])
    clarte, vivacite = _SENS[dite["a"]][0 if dite["sens"] == "plus" else 1]
    if dite["peu"]:
        clarte, vivacite = clarte / 2, (1 + vivacite) / 2
    mots = {_PLUS_SOMBRE: "plus foncé", _PLUS_CLAIR: "plus clair", _PLUS_DOUX: "plus doux", _PLUS_VIF: "plus vif"}[_SENS[dite["a"]][0 if dite["sens"] == "plus" else 1]]
    nom = couleurs[0][0] if couleurs else ""
    return Nuance(clarte, vivacite, mots, _couleur_lue(nom) if nom else None, nom)


_COULEURS_D_AVANT = (rf"\b(?:couleurs?|teintes?|{_SUITE_DE_COULEURS})\s+(?:" r"(?P<avant>d'avant|precedentes?|comme avant)|d'origine|de depart|du depart|du debut|initiales?|originales?|de base|"
                     r"qu'il y avait|normales?)\b")
_RETOUR_AUX_COULEURS_RE = re.compile(
    r"\b(?:remet\w*|revien\w*|reveni\w*|retour\w*|rend\w*|redonne\w*|retrouve\w*|repren\w*|repasse\w*|prefer\w*|veux|voudrais)\b[^.;!?\n]{0,40}" + _COULEURS_D_AVANT)
#: « Finalement garde les couleurs d'origine », seul. « Ajoute une ligne et garde les couleurs d'origine » demande une ligne, rien d'autre.
_GARDE_LES_COULEURS_RE = re.compile(
    r"^\W*(?:(?:finalement|en fait|non|bon|ok|euh|mais|plutot)\W+)*(?:garde|laisse)\w*[-\s]+(?:moi\s+)?(?:(?:les|ses|mes|nos)\s+)?" + _COULEURS_D_AVANT + r"\W*(?:stp|svp|merci)?\W*$")


def retour_aux_couleurs(message: str) -> str | None:
    """« avant » (la version d'avant le dernier changement), « origine » (le fichier de la personne), ou None."""
    plat = _plat(message or "")
    trouve = _RETOUR_AUX_COULEURS_RE.search(plat) or _GARDE_LES_COULEURS_RE.search(plat)
    return ("avant" if trouve["avant"] else "origine") if trouve else None


def _couleurs_lues(texte: str) -> list[str]:
    lues = [_couleur_lue(m.group(0)) for m in _UNE_COULEUR_RE.finditer(texte)]
    return list(dict.fromkeys(c for c in lues if c))


# --- Lecture de la demande ------------------------------------------------------

#: « En bleu plus foncé », « un vert très clair », « en bleu, plus foncé » : la nuance suit la couleur, à un mot près.
_NUANCE_A_UN_MOT_RE = re.compile(
    r"\b(?P<c>[^\W\d_]+)(?:\s*,\s*(?=(?:\w+\s+){0,2}plus\b)|\s+)(?:(?:un\s+(?:peu|poil)|bien|tr[eè]s|assez|plut[oô]t|vraiment|beaucoup|encore|nettement)\s+)*(?:plus\s+)?"
    r"(?P<n>fonc[ée]e?s?|sombres?|claire?s?|p[âa]les?|doux|douces?|profonde?s?|pastel)\b", re.IGNORECASE)


def nuances_accolees(message: str) -> str:
    """« Mets-le en bleu plus foncé » -> « Mets-le en bleu foncé »."""
    return _NUANCE_A_UN_MOT_RE.sub(lambda m: f"{m['c']} {m['n']}" if _couleur_lue(_plat(m["c"])) else m[0], message)


def _trouver(motif: re.Pattern[str], texte: str) -> str | None:
    """Premier passage du motif qui n'est pas nié (« pas de fond noir »)."""
    for trouve in motif.finditer(texte):
        if _NEGATION_RE.search(texte[: trouve.start()]) or _RETRAIT_RE.search(texte[: trouve.start()]):
            continue
        return next((g for g in trouve.groups() if g), None) or trouve[0]
    return None


def _fond_retire(texte: str) -> bool:
    """« Enlève le fond noir » : un fond clair, faute d'en nommer un autre."""
    return any(
        _RETRAIT_RE.search(texte[: m.start()]) and (couleur := _couleur_lue(m["c"])) and est_sombre(couleur)
        for m in _FOND_RE.finditer(texte)
    )


def _passages_colores(message: str) -> list[dict[str, Any]]:
    """Les passages dont la personne donne la couleur ou le gras, avec ses mots."""
    lus: dict[str, dict[str, Any]] = {}

    def noter(passage: str, couleur: str | None, gras: bool = False, *, italique: bool = False, souligne: bool = False) -> None:
        if couleur or gras or italique or souligne:
            lus.setdefault(passage, {"texte": passage, **({"couleur": couleur} if couleur else {}), **({"gras": True} if gras else {}),
                                     **({"italique": True} if italique else {}), **({"souligne": True} if souligne else {})})

    for prix in _PRIX_RE.finditer(_plat(message)):
        dit = prix["a"] or prix["a2"] or "souligne"
        couleur = _UNE_COULEUR_RE.search(dit)
        noter(PRIX, _couleur_lue(couleur[0]) if couleur else None, bool(re.search(r"\bgras\b", dit)),
              italique="italique" in dit, souligne="soulign" in dit)
    for cite in _ENTRE_GUILLEMETS_RE.finditer(message):
        apres = _ASPECT_APRES_RE.match(_plat(_AUTRES_CITES_RE.sub("", cite["suite"])))
        avant = _CITES_AVANT_RE.sub("", message[: cite.start()])
        if borne := _FIN_DE_CONSIGNE_RE.search(avant):
            avant = avant[borne.end():]
        if dit := apres or _ASPECT_AVANT_RE.search(_plat(avant)):
            couleur = _UNE_COULEUR_RE.search(dit["a"])
            noter(cite["t"].strip(), _couleur_lue(couleur[0]) if couleur else None, bool(re.search(r"\bgras\b", dit["a"])),
                  italique="italique" in dit["a"], souligne="soulign" in dit["a"])
    plat = _plat(message)
    nommes = []
    for premier in _PASSAGE_RE.finditer(plat):
        nommes.append(premier)
        while suivant := _PASSAGE_SUIVANT_RE.match(plat, nommes[-1].end()):
            nommes.append(suivant)
    for nomme in nommes:
        if _PASSAGE_A_TRADUIRE_RE.match(nomme["t"].strip()):
            continue
        passage = _ARTICLES_RE.sub("", nomme["t"]).strip()
        # « Mets moi tout ça en vert », « les deux fichiers » : le document entier, pas un passage nommé « tout ça ».
        generique = re.fullmatch(rf"(?:(?:{_LE_DOCUMENT}s?|titres?|sous-titres?|en-?tetes?|bandeaux?|textes?|fonds?|accents?|moi|le|la|les|mon|ma|mes|ces?|deux|entiere?|jointe?s?)?[-\s]*)+", passage)
        if len(passage) > 2 and not generique:
            gras = nomme["c"] == "gras" or bool(nomme.groupdict().get("g"))
            noter(passage, None if nomme["c"] == "gras" else _couleur_lue(nomme["c"]), gras)
    return list(lus.values())


_PAYSAGE_RE = re.compile(r"\b(?:en|format|mode|orientation)\s+(?:format\s+)?paysage\b|\ba l['’]horizontale\b")


def style_dans(message: str) -> dict[str, Any] | None:
    """Le style que dit un message, ou None. Clés possibles : fond, accents
    (liste), titres, police, theme, discret (thème qui cède à la charte),
    grand (gros caractères, à lire de loin ; faux quand la personne revient à
    la taille normale), centre (« tout », « titre », vide pour revenir à
    gauche), mots (passages colorés, en gras, en italique ou soulignés)."""
    if not message:
        return None
    message = nuances_accolees(message)
    texte = _plat(message)
    lu: dict[str, Any] = {}
    if mots := _passages_colores(message):
        lu["mots"] = mots
    if fond := _trouver(_FOND_RE, texte):
        lu["fond"] = _couleur_lue(fond)
    elif clarte := _trouver(_FOND_CLAIR_RE, texte):
        lu["theme"] = "clair" if clarte.startswith("clair") else "nuit"
    elif _fond_retire(texte):
        lu["theme"] = "clair"
    if accent := _trouver(_ACCENT_RE, texte):
        lu["accents"] = _couleurs_lues(accent)
    if titres := _trouver(_TITRES_RE, texte):
        lu["titres"] = _couleur_lue(titres)
    if "accents" not in lu:
        generales = (_trouver(_COULEURS_DE_RE, texte) or _trouver(_STYLE_RE, texte) or _trouver(_ECRITURE_RE, texte)
                     or _trouver(_RETOUCHE_RE, texte))
        couleurs = [c for c in _couleurs_lues(generales or "") if c not in (lu.get("fond"), lu.get("titres"))]
        if couleurs:
            lu["accents"] = couleurs
        elif (ecrit := _trouver(_TEXTE_RE, texte)) and not _familles(ecrit) <= _NEUTRES and (vive := _couleur_lue(ecrit)):
            lu["accents"] = [vive]
        elif lu.get("fond") and (suite := _trouver(_APRES_LE_FOND_RE, texte)):
            lu["accents"] = [c for c in _couleurs_lues(suite) if contraste(c, lu["fond"]) >= 1.9]
    if police := _trouver(_POLICE_RE, texte):
        lu["police"] = {"trebuchet": "Trebuchet MS", "times": "Times New Roman", "segoe ui": "Segoe UI",
                        "gill sans": "Gill Sans MT", "palatino": "Palatino Linotype",
                        "trebuchet ms": "Trebuchet MS", "gill sans mt": "Gill Sans MT"}.get(police, police.title())
    if not any(cle in lu for cle in ("fond", "accents", "theme")) and (ambiance := _trouver(_AMBIANCE_RE, texte)):
        theme = next((nom for motif, nom in _AMBIANCES if re.match(motif, ambiance)), None)
        lu["theme"] = theme or _THEME_DISCRET
        lu["discret"] = theme is None
    if _PETIT_RE.search(texte):
        lu["grand"] = False
    elif _GRAND_RE.search(texte):
        lu["grand"] = True
    if _PAYSAGE_RE.search(texte):
        lu["paysage"] = True
    if _ALIGNER_RE.search(texte):
        lu["centre"] = ""
    elif _trouver(_CENTRER_RE, texte):
        lu["centre"] = "tout"
    elif _trouver(_CENTRER_LE_TITRE_RE, texte):
        lu["centre"] = "titre"
    lu = {cle: valeur for cle, valeur in lu.items() if valeur or cle in ("grand", "centre")}
    return lu or None


def _familles(texte: str) -> set[str]:
    """Les couleurs nommées, sans nuance ni accord : « vertes », « vert sapin » -> vert."""
    noms = (re.sub(r"(?:es|s|e)$", "", re.split(r"[\s-]", m[0])[0]) for m in _UNE_COULEUR_RE.finditer(_plat(texte)))
    return {"blanc" if nom == "blanch" else nom for nom in noms}


#: Fond et encre : le modèle les précise sans rien choisir à la place de la personne.
_NEUTRES = _familles("blanc, noir, gris, anthracite, crème, ivoire, écru, beige")


def _reprend_ses_couleurs(proposition: str, siennes: set[str]) -> bool:
    """Le modèle ne propose que des couleurs écrites par la personne : « 5
    diapositives, en vert et blanc » devient « fond blanc, accents vert foncé »."""
    # « Bûche au chocolat », cité, est un passage : son chocolat n'est pas une couleur choisie.
    proposees = _familles(_ENTRE_GUILLEMETS_RE.sub(" ", proposition))
    vives = proposees - _NEUTRES
    return vives <= siennes and (bool(vives) or len(proposees & siennes) >= 2)


_PAYSAGE_AILLEURS = "l'orientation paysage se règle dans le fichier, THÉRÈSE ne sait pas encore la changer"
_AJOUT_D_IMAGE = r"\b(?:ajoute|mets|mettre|insere|place|colle|integre)\w*\s+[^.;\n]{0,24}?\b"
#: Ce que THÉRÈSE ne sait pas faire dans un fichier, à dire plutôt qu'à promettre.
_HORS_DE_PORTEE: tuple[tuple[str, re.Pattern[str]], ...] = (
    (_PAYSAGE_AILLEURS, _PAYSAGE_RE),
    ("les photos et les illustrations s'ajoutent directement dans le fichier", re.compile(
        _AJOUT_D_IMAGE + r"(?:photos?|images?|illustrations?)\b(?!\s+de\s+marque)")),
    ("le logo de l'entreprise se choisit dans Paramètres, Profil. Les autres logos s'ajoutent dans le fichier", re.compile(
        _AJOUT_D_IMAGE + r"logos?\b(?!\s+de\s+marque)")),
    ("les marges et l'interligne se règlent dans le fichier", re.compile(r"\b(?:reduis|reduire|augmente|elargis|agrandi|change|diminue)\w*\s+[^.;\n]{0,16}?\b(?:marges|interlignes?)\b")),
    ("les cadres et les bordures s'ajoutent dans le fichier", re.compile(r"\bencadre[rz]?\s+(?:le|la|les|«|\")|\b(?:ajoute|mets|mettre)\w*\s+(?:un|une|des)\s+(?:cadres?|bordures?|filigranes?)\b")),
    ("le texte en colonnes se règle dans le fichier", re.compile(r"\b(?:texte|menu|page|le|tout|ca)\s+(?:en|sur)\s+(?:deux|trois|2|3)\s+colonnes\b")),
)


def aspects_hors_de_portee(message: str, fmt: str = "") -> list[str]:
    """Les retouches demandées qu'aucun document de THÉRÈSE ne sait porter. Un Word, lui, passe en paysage."""
    plat = _plat(message or "")
    return [nom for nom, motif in _HORS_DE_PORTEE if motif.search(plat) and not (fmt == "docx" and nom == _PAYSAGE_AILLEURS)]


def mise_en_valeur_demandee(message: str) -> bool:
    """« Mets les prix en rouge », « souligne le total » : une retouche, pas un sujet."""
    plat = _plat(message or "")
    # « Logo validé en bleu. Mets qui fait quoi dans un tableau » : la couleur est celle du logo.
    return bool(_MISE_EN_VALEUR_RE.search(plat)) or bool(re.search(
        rf"\bmet(?:s|tre|tez)\b[^.;:!?\n]{{0,90}}\ben\s+(?:{_COULEUR}|gras\b)|\ben\s+(?:{_COULEUR}|gras\b)\s*,?\s+(?:tu |vous )?met(?:s|tre|tez)\b", plat))


def demande_un_aspect(message: str) -> bool:
    """Le message demande, sans doute possible, une couleur, une taille, une police ou un fond."""
    return bool(style_dans(message)) or mise_en_valeur_demandee(message) or bool(aspects_hors_de_portee(message))


def parle_d_aspect(message: str) -> bool:
    """Le message contient un mot d'aspect ; « la couleur à 35 € » d'une coiffeuse en contient un aussi."""
    return demande_un_aspect(message) or bool(_PARLE_DE_STYLE_RE.search(_plat(message or "")))


_EN_UNE_COULEUR_RE = re.compile(r"\b(en|couleur)\s+([^\W\d_]{3,})", re.IGNORECASE)


def _couleurs_bien_ecrites(proposition: str) -> str:
    """« En bordo », que le modèle recopie de la personne : la couleur du même son. Dans sa proposition d'aspect seulement ;
    dans la phrase d'une personne, « bouteilles en verre » s'entend comme « en vert »."""
    from app.services.oreille import cle_sonore

    def lue(m: re.Match[str]) -> str:
        if _couleur_lue(_plat(m[2])):
            return m[0]
        son = cle_sonore(m[2])
        proche = next((nom for nom in COULEURS if " " not in nom and cle_sonore(nom) == son), None)
        return f"{m[1]} {proche}" if proche else m[0]
    return _EN_UNE_COULEUR_RE.sub(lue, proposition)


#: « « M. Dol » : rouge vif, gras » : le modèle présente l'aspect après deux-points.
_CITE_DEUX_POINTS_RE = re.compile(rf"[»”]\s*:\s*(?={_COULEUR}\b)", re.IGNORECASE)
#: « Rouge vif et gras pour « M. Dol » » : la même chose que « en rouge vif et en gras ».
_COULEUR_ET_GRAS_RE = re.compile(rf"(?<!en )(?<![\w-])(?P<c>{_COULEUR})\s*(?:,|et)?\s+(?=(?:en )?gras\b)", re.IGNORECASE)
#: « En rouge : « M. Dol » (207,36 €) ; « M. Imbert » (144 €) » : ce que le modèle glisse entre deux passages d'une même liste.
_ENTRE_DEUX_CITES_RE = re.compile(r"(?<=»)(?:\s*\([^()«»\n]{0,60}\))?\s*;\s*(?=«)|(?<=»)\s*\([^()«»\n]{0,60}\)(?=\s*(?:,|et\b|en\b))")


def mots_a_colorer(liste: Sequence[dict[str, Any]], fmt: str) -> list[dict[str, Any]]:
    """Le champ `a_colorer`, comme le reste du moteur attend ses passages. Dans un Excel, « Payé » et « non » visent chaque ligne où c'est le cas."""
    mots: list[dict[str, Any]] = []
    for element in liste:
        dite = _plat(_couleurs_bien_ecrites(f"en {element.get('couleur') or ''}"))[3:]
        couleur = next(iter(_couleurs_lues(dite)), None) or _couleur_lue(dite)
        # Le jaune du feutre est celui du fond. Garder les nuances demandées et le jaune de la police.
        if fmt == "xlsx" and element.get("surligner") and dite.strip() == "jaune":
            couleur = COULEURS["jaune fluo"]
        grand = {"grand": True} if element.get("plus_grand") else {}
        colonne, valeur, texte = (str(element.get(c) or "").strip(" «»") for c in ("colonne", "valeur", "texte"))
        if couleur is None and not grand:
            continue
        encre = {"couleur": couleur} if couleur else {}
        if fmt == "xlsx" and colonne and (valeur or not texte):
            mots.append({"texte": f"{colonne} : {valeur or 'vide'}", **encre, **grand, "colonne": colonne, "critere": valeur,
                         **({"case": True} if element.get("surligner") else {})})
        elif len(dit := texte or valeur) >= (2 if couleur else 1):
            mots.append({"texte": dit, **encre, **grand, **({"case": True, "ligne": True} if element.get("surligner") and fmt == "xlsx" else {})})
    return mots


#: Ce qui parle du document entier, dans la phrase où le modèle cite des passages : la couleur n'est pas la leur.
_DU_DOCUMENT_ENTIER_RE = re.compile(r"\b(?:accents?|titres?|fonds?|bandeaux?|en-?tetes?|document|partout|general\w*|dominante|theme|palette)\b")


def _cites_en_couleur(proposition: str, lu: dict[str, Any]) -> dict[str, Any]:
    """« Colorer en rouge chacune des 33 lignes suivantes : « … » ; « … » » : la couleur est celle de ce qui est cité, pas du classeur (passe 10)."""
    cites = [c["t"].strip(" |") for c in _ENTRE_GUILLEMETS_RE.finditer(proposition)]
    dehors = _plat(_ENTRE_GUILLEMETS_RE.sub(" ", proposition))
    vives = list(dict.fromkeys(c for m in _UNE_COULEUR_RE.finditer(dehors) if (c := _couleur_lue(m[0]))))
    if "mots" in lu or len(vives) != 1 or not cites or _DU_DOCUMENT_ENTIER_RE.search(dehors):
        return lu
    return {**{c: v for c, v in lu.items() if c not in ("accents", "fond", "titres", "theme")},
            "mots": [{"texte": t, "couleur": vives[0]} for t in dict.fromkeys(cites) if len(t) > 1]}


def _style_propose(proposition: str) -> dict[str, Any]:
    """L'argument `style` ne parle que d'aspect : une couleur vive qu'aucune
    tournure ne place (« vert profond pour les titres ») est l'accent."""
    proposition = _CITE_DEUX_POINTS_RE.sub("» en ", _couleurs_bien_ecrites(proposition))
    proposition = _COULEUR_ET_GRAS_RE.sub(lambda m: f"en {m['c']} et ", proposition)
    # Un seul des trois impayés était coloré quand le modèle séparait les noms par des points-virgules (passe 9).
    proposition = _ENTRE_DEUX_CITES_RE.sub(lambda m: ", " if ";" in m[0] else "", proposition)
    lu = style_dans(proposition) or style_dans(f"style : {proposition}") or {}
    if "accents" not in lu and "titres" not in lu and "mots" not in lu:
        # « Rosé », cité, est un vin : la feuille de tarifs entière en devenait rose (passe 9).
        nommees = [m[0] for m in _UNE_COULEUR_RE.finditer(_plat(_ENTRE_GUILLEMETS_RE.sub(" ", proposition)))]
        vives = [c for nom in nommees if not _familles(nom) <= _NEUTRES and (c := _couleur_lue(nom)) and c != lu.get("fond")]
        if vives:
            lu["accents"] = list(dict.fromkeys(vives))[:2]
    return _cites_en_couleur(proposition, lu)


def _avec_les_nuances(couleurs: Sequence[str], nuances: Sequence[Nuance]) -> list[str]:
    """Les nuances demandées ensuite, de la plus ancienne à la plus récente. « Un bleu plus foncé » après du vert repart du bleu."""
    rendues = [str(c) for c in couleurs]
    for nuance in reversed(nuances):
        if nuance.couleur and abs(_teinte(nuance.couleur) - _teinte(rendues[0])) > 0.09:
            rendues = [nuance.couleur]
        rendues = [nuance.appliquer(c) for c in rendues]
    return rendues


def _teinte(couleur: str) -> float:
    return colorsys.rgb_to_hls(*_rvb(couleur))[0]


def _completer(lu: dict[str, Any], proposition: str | None, siennes: set[str]) -> dict[str, Any]:
    """« Fond blanc, avec du vert sauge par endroits » : le moteur n'a lu que le fond. L'accent que le modèle en tire vaut, s'il
    est d'une couleur que la personne a écrite."""
    if not proposition or lu.get("accents"):
        return lu
    vives = [c for c in _style_propose(proposition).get("accents") or [] if c not in (lu.get("fond"), lu.get("titres"))]
    return {**lu, "accents": vives} if vives and _familles(proposition) - _NEUTRES <= siennes else lu


def style_demande(messages: Iterable[str], proposition_du_modele: str | None = None) -> dict[str, Any] | None:
    """Le style demandé dans la conversation, le message le plus récent d'abord.

    `proposition_du_modele` (argument `style` de l'outil) donne les passages à
    mettre en valeur et la taille du texte. Une couleur générale n'y est lue que si
    la personne a parlé d'aspect ou nommé ces couleurs : le modèle traduit, il ne
    choisit pas à sa place.
    """
    parle_de_style = parle_de_gras = False
    siennes: set[str] = set()
    partiel: dict[str, Any] = {}
    nuances: list[Nuance] = []
    a_oublier = 0
    for message in messages:
        if retour := retour_aux_couleurs(message):
            if retour == "origine":
                return partiel or None
            a_oublier += 1
            continue
        if nuance := nuance_relative(message):
            if a_oublier:
                a_oublier -= 1
            else:
                nuances.append(nuance)
            continue
        if lu := style_dans(message):
            if a_oublier and any(cle in lu for cle in ("fond", "accents", "titres", "theme")):
                a_oublier -= 1  # « Remets les couleurs d'avant » : cette demande-là ne vaut plus.
                continue
            if nuances and lu.get("accents"):
                lu = {**lu, "accents": _avec_les_nuances(lu["accents"], nuances)}
            # « En plus gros » complète les couleurs déjà demandées.
            deja = {mot["texte"] for mot in partiel.get("mots", [])}
            mots = [*partiel.get("mots", []), *(m for m in lu.get("mots", []) if m["texte"] not in deja)]
            partiel = {**lu, **partiel, **({"mots": mots} if mots else {})}
            if any(cle in lu for cle in ("fond", "accents", "titres", "theme")):
                return _completer(partiel, proposition_du_modele, siennes | _familles(message or ""))
        plat = _plat(message or "")
        if _RETOUR_CHARTE_RE.search(plat):
            return partiel or None
        parle_de_style = parle_de_style or bool(_PARLE_DE_STYLE_RE.search(plat))
        parle_de_gras = parle_de_gras or bool(_MISE_EN_VALEUR_RE.search(plat))
        siennes |= _familles(message or "")
    if nommee := next((n for n in reversed(nuances) if n.couleur), None):
        return {**partiel, "accents": _avec_les_nuances([str(nommee.couleur)], nuances)}
    couleurs_admises = bool(proposition_du_modele) and (parle_de_style or _reprend_ses_couleurs(proposition_du_modele or "", siennes))
    if proposition_du_modele:
        # « Met en rouje ceu ki on pa réglé », « les noms en bordo » : le modèle cite les passages et leur aspect, il a compris (passe 9).
        # Une couleur pour tout le document reste celle que la personne nomme, ou que l'outil reçoit dans `couleur_generale`.
        propose = _style_propose(proposition_du_modele)
        if "mots" in partiel or (parle_de_gras and "mots" in propose) or not couleurs_admises:
            # La personne a coloré un passage : le reste du document ne change pas.
            propose = {cle: valeur for cle, valeur in propose.items() if cle in ("mots", "grand", "police", "centre", "paysage")}
        if "mots" in partiel and "mots" in propose:
            # « Mets mon nom en bleu » : le modèle sait quel nom.
            partiel = {**partiel, "mots": [*propose["mots"], *partiel["mots"]]}
        return {**propose, **partiel} or None
    return partiel or None


# --- Passages colorés ----------------------------------------------------------


def _lettre_a_lettre(texte: str) -> str:
    """À plat, une lettre pour une lettre : les positions restent les mêmes."""
    return "".join((_plat(c) or " ")[0] if not c.isspace() else " " for c in texte)


def passages_presents(demande: dict[str, Any] | None, contenu: str) -> tuple[list[str], list[str]]:
    """Les passages à colorer qui sont dans le document, et les absents."""
    plat = _lettre_a_lettre(contenu)
    presents: list[str] = []
    absents: list[str] = []
    for mot in (demande or {}).get("mots") or []:
        # « Payé : non » : une colonne et une valeur, que le fichier départagera.
        trouve = _lettre_a_lettre(mot["colonne"]) in plat if "critere" in mot else _MONTANT_ECRIT_RE.search(contenu) if mot["texte"] == PRIX else _lettre_a_lettre(mot["texte"]) in plat
        (presents if trouve else absents).append(mot["texte"])
    return presents, absents


def noms_de_la_colonne(mots: list[dict[str, Any]], contenu: str, message: str) -> None:
    """Limiter la couleur aux libellés entiers si tous les noms cités occupent la première colonne."""
    demande = _plat(message)
    if not re.search(r"\b(?:noms?|intitules?|libelles?)\b", demande) or re.search(r"\b(?:partout|occurrences?|texte|phrases?)\b", demande):
        return
    noms = {_plat(m["texte"]) for m in mots}
    if len(noms) < 2:
        return
    from app.services.retouche.commun import blocs, sans_marques

    if any(noms <= {_plat(sans_marques(ligne[0]).strip()) for ligne in bloc.lignes[1:] if ligne}
           for bloc in blocs(contenu) if bloc.genre == "tableau"):
        for mot in mots:
            mot["libelle_entier"] = True


def portions_colorees(texte: str, demande: dict[str, Any] | None) -> list[tuple[int, int, dict[str, Any]]]:
    """(début, fin, passage) de chaque passage à colorer ou à graisser dans ce
    texte, sans recouvrement, dans l'ordre."""
    plat = _lettre_a_lettre(texte)
    prises: list[tuple[int, int, dict[str, Any]]] = []
    # Le plus long d'abord : « Rouge », pris avant « Rouge, magnum », laissait « magnum » en noir (0.93, passe 8).
    for mot in sorted((demande or {}).get("mots") or [], key=lambda m: -len(m["texte"])):
        if mot.get("libelle_entier") and plat.strip() != _lettre_a_lettre(mot["texte"]):
            continue
        motif = _MONTANT_ECRIT_RE if mot["texte"] == PRIX else re.compile(rf"(?<!\w){re.escape(_lettre_a_lettre(mot['texte']))}(?!\w)")
        for trouve in motif.finditer(texte if mot["texte"] == PRIX else plat):
            if all(trouve.end() <= a or trouve.start() >= b for a, b, _ in prises):
                prises.append((trouve.start(), trouve.end(), mot))
    return sorted(prises, key=lambda prise: prise[:2])


def _agrandir(run: Any, paragraphe: Any) -> None:
    """« Plus gros, la flèche » : ce passage-là, une fois et demie, le reste garde sa taille."""
    taille, style = run.font.size, getattr(paragraphe, "style", None)
    while taille is None and style is not None and hasattr(style, "font"):
        taille, style = style.font.size, style.base_style
    if taille is not None:
        from docx.shared import Emu

        run.font.size = Emu(int(taille * 1.6))


def colorer_les_passages(paragraphe: Any, demande: dict[str, Any] | None, fond: str, poser: Any) -> bool:
    """Colore dans un paragraphe Word ou PowerPoint les passages demandés :
    les fragments se coupent aux bornes, le reste garde sa mise en forme. Une
    couleur qui se perdrait dans le fond est foncée ou éclaircie."""
    portions = portions_colorees("".join(run.text for run in paragraphe.runs), demande)
    if not portions:
        return False
    for debut, fin, mot in portions:
        for borne in (debut, fin):
            position = 0
            for run in paragraphe.runs:
                longueur = len(run.text)
                if position < borne < position + longueur:
                    element = run._r
                    element.addnext(copy.deepcopy(element))
                    texte = run.text
                    suivant = next(autre for i, autre in enumerate(paragraphe.runs) if i and paragraphe.runs[i - 1]._r is element)
                    run.text, suivant.text = texte[: borne - position], texte[borne - position:]
                    break
                position += longueur
        position = 0
        for run in paragraphe.runs:
            if debut <= position < fin and run.text:
                if mot.get("couleur"):
                    poser(run, lisible_sur(mot["couleur"], fond, 3.0))
                if mot.get("gras"):
                    run.font.bold = True
                if mot.get("italique"):
                    run.font.italic = True
                if mot.get("souligne"):
                    run.font.underline = True
                if mot.get("grand"):
                    _agrandir(run, paragraphe)
            position += len(run.text)
    return True


# --- Palettes --------------------------------------------------------------------


@dataclass(frozen=True)
class Palette:
    """Les couleurs et polices d'un document. Hexadécimal sans « # »."""

    origine: str  # « demande », « charte » ou « defaut »
    fond: str
    surface: str
    texte: str
    doux: str
    filet: str
    accent: str
    #: L'accent quand il porte du texte : assez contrasté pour se lire.
    accent_texte: str
    accent2: str
    titre: str
    police_titre: str = POLICE_PAR_DEFAUT
    police_corps: str = POLICE_PAR_DEFAUT
    #: La personne a nommé deux couleurs qui se voient sur ce fond.
    deux_couleurs: bool = False
    #: En refaisant une présentation, le titre de chaque carte garde l'encre des titres.
    titres_uniformes: bool = False

    @property
    def sombre(self) -> bool:
        return est_sombre(self.fond)

    @property
    def seconde(self) -> str | None:
        """« Rose poudré et doré » : la seconde couleur que la personne a dite, à faire voir aussi."""
        return self.accent2 if self.deux_couleurs and self.origine == "demande" else None

    def suite(self, nombre: int) -> list[str]:
        """Couleurs distinctes des séries ou des parts d'un graphique.

        Une seule couleur demandée : ses nuances et des gris, rien d'autre.
        Sinon l'accent, le second accent, puis des teintes qui s'en écartent."""
        if self.origine == "demande":
            # Deux parts voisines se distinguent, et aucune ne se perd dans le
            # fond : « vert et blanc » sur fond blanc n'a pas de part blanche.
            base = [
                self.accent, *([self.accent2] if self.deux_couleurs else []), melange(self.accent, self.fond, 0.5),
                self.doux, melange(self.accent, self.fond, 0.74), melange(self.doux, self.fond, 0.45),
                melange(self.accent, self.texte, 0.5), melange(self.doux, self.fond, 0.7),
            ]
            base = [c for i, c in enumerate(base)
                    if contraste(c, self.fond) >= 1.3 and all(_ecart(c, autre) > 0.06 for autre in base[:i])] or [self.accent]
        else:
            base = [self.accent, self.accent2, *("E07B2A", "0E8FA8", "7A9E3F", "8A8F98", "B8477F", "D9B23C")]
            gardees: list[str] = []
            for couleur in base:
                # Comparée aux couleurs gardées seulement : une couleur écartée en chassait
                # d'autres, et la quatrième série reprenait la couleur de la première.
                if all(_ecart(couleur, autre) > 0.24 for autre in gardees):
                    gardees.append(couleur)
            base = gardees
        # Douze mois en camembert : quatre teintes en boucle donnaient la même couleur à
        # janvier, mai et septembre. Les suivantes sont des nuances des premières.
        socle = list(base)
        for vers, part in ((self.fond, 0.42), (self.texte, 0.45), (self.fond, 0.66), (self.texte, 0.7)):
            for couleur in socle:
                nuance = melange(couleur, vers, part)
                if len(base) < nombre and contraste(nuance, self.fond) >= 1.25 and all(_ecart(nuance, autre) > 0.05 for autre in base):
                    base.append(nuance)
        return [base[i % len(base)] for i in range(nombre)]


def _palette(
    origine: str, fond: str, accent: str, accent2: str | None = None, *, titre: str | None = None,
    texte: str | None = None, police_titre: str = POLICE_PAR_DEFAUT, police_corps: str = POLICE_PAR_DEFAUT,
) -> Palette:
    sombre = est_sombre(fond)
    encre = texte or ("F3F5F9" if sombre else melange("20242A", accent, 0.08))
    if contraste(encre, fond) < 7:
        encre = "FFFFFF" if sombre else "111111"
    if contraste(accent, fond) < 1.25:
        # « Fond blanc, accent blanc » n'aurait aucun accent visible.
        accent = encre
    deux_couleurs = accent2 is not None and contraste(accent2, fond) >= 1.3 and _ecart(accent, accent2) > 0.12
    if accent2 is not None and not deux_couleurs:
        accent2 = None  # « vert et blanc » sur fond blanc : le blanc est le fond, pas un second accent
    accent2 = accent2 or (melange(accent, encre, 0.55) if not sombre else melange(accent, "FFFFFF", 0.5))
    return Palette(
        origine=origine, fond=fond,
        surface=melange(fond, "FFFFFF", 0.08) if sombre else melange(fond, accent, 0.07),
        texte=encre, doux=lisible_sur(melange(encre, fond, 0.4), fond), filet=melange(encre, fond, 0.8),
        accent=accent, accent_texte=lisible_sur(accent, fond), accent2=accent2,
        titre=lisible_sur(titre, fond) if titre else encre, police_titre=police_titre, police_corps=police_corps,
        deux_couleurs=deux_couleurs,
    )


#: Sans demande ni charte : la palette de THÉRÈSE, celle d'avant la 0.93.
PALETTE_PAR_DEFAUT = Palette(
    origine="defaut", fond="0B1226", surface="141D3A", texte="E6EDF7", doux="A9B8D8", filet="2B3658",
    accent="22D3EE", accent_texte="22D3EE", accent2="E11D8D", titre="E6EDF7",
    police_titre=POLICE_DES_DIAPOSITIVES, police_corps=POLICE_DES_DIAPOSITIVES,
)


def charte_enregistree() -> ExportProfile | None:
    """La charte des Paramètres, seulement si elle a été enregistrée : les
    valeurs d'usine ne sont pas un choix de la personne."""
    try:
        if not export_profile_path().exists():
            return None
        profil, avertissement = load_export_profile()
    except OSError:
        return None
    return None if avertissement else profil


def _hexa_du_profil(valeur: str) -> str:
    return valeur.lstrip("#").upper()


def _de_la_demande(demande: dict[str, Any], charte: ExportProfile | None) -> dict[str, Any]:
    """Fond, accents et titres lus, complétés sans contredire la personne."""
    accents = [str(c) for c in demande.get("accents") or []]
    fond, titres, theme = demande.get("fond"), demande.get("titres"), demande.get("theme")
    accent2 = accents[1] if len(accents) > 1 else None
    if theme and not fond and not accents:
        fond, accents, accent2 = THEMES[theme][0], [THEMES[theme][1]], THEMES[theme][2]
    if not fond and theme:
        fond = THEMES[theme][0]
    if not fond and len(accents) > 1:
        # « Bleu nuit et doré » : la plus sombre fait le fond quand l'autre s'y lit.
        sombre, autre = sorted(accents[:2], key=luminance)
        if luminance(sombre) < 0.035 and contraste(sombre, autre) >= 4.5:
            fond, accents, accent2 = sombre, [autre], melange(autre, "FFFFFF", 0.45)
    fond = fond or "FFFFFF"
    accent = next((c for c in accents if contraste(c, fond) >= 1.25), None) or titres
    if accent is None:
        repli = _hexa_du_profil(charte.h2_color) if charte else ("22D3EE" if est_sombre(fond) else "1F4E79")
        accent = repli if contraste(repli, fond) >= 2 else lisible_sur(repli, fond)
    return {"fond": fond, "accent": accent, "accent2": accent2 if accent2 != accent else None, "titre": titres}


def _polices(
    demande: dict[str, Any] | None, charte: ExportProfile | None, defaut: str = POLICE_PAR_DEFAUT
) -> tuple[str, str]:
    if demande and demande.get("police"):
        return str(demande["police"]), str(demande["police"])
    if charte:
        return charte.heading_font, charte.body_font
    return defaut, defaut


def _porte_des_couleurs(demande: dict[str, Any] | None, charte: ExportProfile | None) -> bool:
    if not demande or (charte and demande.get("discret")):
        return False
    return any(demande.get(cle) for cle in ("fond", "accents", "titres", "theme"))


def fond_de_page(demande: dict[str, Any] | None) -> str | None:
    """Le fond clair d'un Word, « crème », « rose pâle ». Un fond sombre reste aux titres : la page s'imprime sur du blanc."""
    fond = (demande or {}).get("fond")
    return str(fond) if fond and fond != "FFFFFF" and not est_sombre(str(fond)) else None


def palette_des_diapositives(demande: dict[str, Any] | None) -> Palette:
    """La palette d'un PowerPoint : demande, puis charte, puis défaut."""
    charte = charte_enregistree()
    police_titre, police_corps = _polices(demande, charte, POLICE_DES_DIAPOSITIVES)
    if demande and _porte_des_couleurs(demande, charte):
        palette = _palette("demande", **_de_la_demande(demande, charte),
                           police_titre=police_titre, police_corps=police_corps)
        if demande.get("titres_uniformes"):
            return replace(palette, titre=lisible_sur(palette.titre, palette.surface), titres_uniformes=True)
        return palette
    if charte:
        return _palette(
            "charte", "FFFFFF", _hexa_du_profil(charte.h2_color), _hexa_du_profil(charte.heading_color),
            titre=_hexa_du_profil(charte.title_color), texte=_hexa_du_profil(charte.body_color),
            police_titre=police_titre, police_corps=police_corps,
        )
    if police_titre != POLICE_DES_DIAPOSITIVES:
        return replace(PALETTE_PAR_DEFAUT, police_titre=police_titre, police_corps=police_corps)
    return PALETTE_PAR_DEFAUT


def palette_des_pages(demande: dict[str, Any] | None) -> Palette:
    """La palette d'un Word ou d'un Excel : même ordre, toujours sur papier
    blanc. Un fond demandé sombre donne la couleur des titres et des bandeaux."""
    charte = charte_enregistree()
    police_titre, police_corps = _polices(demande, charte)
    if demande and _porte_des_couleurs(demande, charte):
        lu = _de_la_demande(demande, charte)
        accents = [lu["accent"], *([lu["accent2"]] if lu["accent2"] else [])]
        if est_sombre(lu["fond"]):
            accents = [lu["fond"], lu["accent"]]
        if lu["titre"]:
            accents = [lu["titre"], *[c for c in accents if c != lu["titre"]]]
        return _palette("demande", "FFFFFF", accents[0], accents[1] if len(accents) > 1 else None,
                        titre=accents[0], police_titre=police_titre, police_corps=police_corps)
    if charte:
        return _palette(
            "charte", "FFFFFF", _hexa_du_profil(charte.heading_color), _hexa_du_profil(charte.h2_color),
            titre=_hexa_du_profil(charte.title_color), texte=_hexa_du_profil(charte.body_color),
            police_titre=police_titre, police_corps=police_corps,
        )
    return _palette("defaut", "FFFFFF", "0F1E6D", "1733A6", titre="0F1E6D", texte="1A1A2E",
                    police_titre=police_titre, police_corps=police_corps)
