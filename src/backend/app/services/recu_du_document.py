"""Ce que le modèle relit d'un document qu'il a fait créer (0.91, lot docs6).

Camille, sixième vague (Synthetic, trois essais sur trois) : après « Ajoute une
colonne « Justificatif fourni » », les six lignes d'exemple revenaient avec
d'autres motifs, collaborateurs et montants (290,04 € TTC devenait 521,76),
et la réponse affirmait les avoir « reprises telles quelles ». Le modèle ne
pouvait pas les reprendre : l'appel d'outil n'est gardé nulle part, et le
reçu relu au tour suivant ne disait que « Document XLSX créé : … ». Le
contenu de l'appel confirmé est désormais gardé avec le reçu et relu avec
lui. Le filtre de provenance décide comme avant : un reçu retiré ne
transmet que sa trace fixe, sans un mot de ce contenu.
"""

from __future__ import annotations

import json
from typing import Any

#: Clé de `Message.extra_data` qui garde le contenu de l'appel confirmé.
CLE_CONTENU = "contenu_de_l_appel"

#: Au-delà, la relecture est coupée, et elle le dit.
PLAFOND_CARACTERES = 30_000

#: 0.90.2 (décision de Ludo du 08/12) : seul le dernier document créé dans la
#: conversation est relu, pour le coût des conversations longues. Un plus
#: ancien garde son reçu et cette mention : sans elle, le modèle inventerait
#: son contenu, ou nierait le fichier (défaut corrigé le 08/12 au matin).
MENTION_CONTENU_NON_RELU = (
    "\n[Le contenu de ce fichier n'est pas relu ici : seul celui du dernier document créé "
    "dans la conversation l'est. Le fichier existe bien. Ne réécris pas son contenu de mémoire ; "
    "pour le reprendre, demande à l'utilisateur de le télécharger puis de le joindre à son message.]"
)


def extra_du_recu(fichiers: list[dict[str, Any]], arguments: dict[str, Any]) -> str | None:
    """`extra_data` du reçu d'un document créé : le fichier, et le contenu
    que le modèle a transmis pour le créer (seulement si un fichier existe)."""
    if not fichiers:
        return None
    donnees: dict[str, Any] = {"skill_files": fichiers}
    contenu = arguments.get("content")
    if isinstance(contenu, str) and contenu.strip():
        donnees[CLE_CONTENU] = contenu
    return json.dumps(donnees, ensure_ascii=False)


#: 0.90.2 (rejeu du 08/12, Mistral, geste 5) : « retrouve-le » juste après un
#: document créé recevait parfois « le fichier se trouve dans tes
#: téléchargements », sans recherche. Le reçu dit où le fichier se retrouve.
OU_RETROUVER_LE_FICHIER = (
    "\n[Où l'utilisateur retrouve ce fichier : sur sa carte « Fichier généré » dans cette "
    "conversation (« Télécharger », « Afficher dans le dossier »). Il n'est pas dans "
    "Téléchargements tant qu'il ne l'y a pas enregistré.]"
)


def ou_retrouver_le_fichier(extra_data: str | None) -> str:
    """La phrase d'emplacement, seulement si le reçu porte un fichier créé."""
    try:
        donnees = json.loads(extra_data or "{}")
    except (TypeError, ValueError):
        return ""
    fichiers = donnees.get("skill_files") if isinstance(donnees, dict) else None
    return OU_RETROUVER_LE_FICHIER if isinstance(fichiers, list) and fichiers else ""


def _contenu_garde(extra_data: str | None) -> str:
    try:
        donnees = json.loads(extra_data or "{}")
    except (TypeError, ValueError):
        return ""
    contenu = donnees.get(CLE_CONTENU) if isinstance(donnees, dict) else None
    return contenu if isinstance(contenu, str) and contenu.strip() else ""


def a_un_contenu_garde(extra_data: str | None) -> bool:
    """Vrai si le reçu garde le contenu de l'appel qui a créé son fichier."""
    return bool(_contenu_garde(extra_data))


def contenu_relu(extra_data: str | None, *, relire: bool = True) -> str:
    """La suite à relire après la trace du reçu, ou une chaîne vide.

    `relire=False` (document plus ancien que le dernier créé) : la mention
    courte à la place du contenu, seulement si un contenu est gardé.
    """
    contenu = _contenu_garde(extra_data)
    if not contenu:
        return ""
    if not relire:
        return MENTION_CONTENU_NON_RELU
    coupe = len(contenu) > PLAFOND_CARACTERES
    texte = contenu[:PLAFOND_CARACTERES]
    fin = "\n[Contenu coupé ici : la suite n'est pas relue.]" if coupe else ""
    return "\n[Contenu que tu as transmis pour créer ce fichier, tel quel :]\n" + texte + fin
