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


def contenu_relu(extra_data: str | None) -> str:
    """La suite à relire après la trace du reçu, ou une chaîne vide."""
    try:
        donnees = json.loads(extra_data or "{}")
    except (TypeError, ValueError):
        return ""
    contenu = donnees.get(CLE_CONTENU) if isinstance(donnees, dict) else None
    if not isinstance(contenu, str) or not contenu.strip():
        return ""
    coupe = len(contenu) > PLAFOND_CARACTERES
    texte = contenu[:PLAFOND_CARACTERES]
    fin = "\n[Contenu coupé ici : la suite n'est pas relue.]" if coupe else ""
    return "\n[Contenu que tu as transmis pour créer ce fichier, tel quel :]\n" + texte + fin
