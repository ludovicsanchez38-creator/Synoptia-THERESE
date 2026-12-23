"""Retoucher le fichier de la personne, sans le refaire (0.93, Plateau, passe 3).

« Mets la caution à 300 €, le reste ne bouge pas » rendait un Word au gabarit
de THÉRÈSE : couleurs, police, en-tête et pied de page perdus, titre en double.
Même chose pour un classeur ou une présentation joints.

Le modèle continue d'écrire le document entier. Le moteur compare ce texte à
celui du fichier d'origine et ne reporte que les différences, dans une copie :
le reste garde sa mise en page, au caractère près. L'original n'est jamais
modifié. Quand les deux textes ne se correspondent pas assez, rien n'est
deviné : le gabarit fait un document neuf, et le reçu le dit.
"""

from app.services.retouche.commun import Bilan, NonRetouchable
from app.services.retouche.geste import (
    CLE_A_REVOIR,
    CLE_RETOUCHE,
    poser_la_demande_du_fil,
    poser_la_retouche,
    retoucher,
)
from app.services.retouche.recoloriage import CLE_REFUS

__all__ = ["CLE_A_REVOIR", "CLE_REFUS", "CLE_RETOUCHE", "Bilan", "NonRetouchable", "poser_la_demande_du_fil", "poser_la_retouche", "retoucher"]
