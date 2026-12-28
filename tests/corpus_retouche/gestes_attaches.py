"""Les gestes du carnet où tout s'attache : au début, au milieu et à la fin, une ligne ou une colonne de plus ou de moins."""

from tests.corpus_retouche.gestes import A, C, R, S
from tests.corpus_retouche.gestes import Geste as G

A1 = "A01 carnet de clients.xlsx"
TETE = "N° | Client | Ville | Contact | Statut | Montant | Photo"
LIGNES = {
    "Roux": "C-01 | Roux | Manosque | roux@exemple.test | fini | 1 200,00 € | ",
    "Haddad": "C-03 | Haddad | Pierrevert | haddad@exemple.test | à faire | 1 850,00 € | ",
    "Pascal": "C-05 | Pascal | Villeneuve | pascal@exemple.test | à faire | 1 450,00 € | ",
}
VIDAL = "C-06 | Vidal | Volx | vidal@exemple.test | à faire | 500,00 € | "


def _sans(nom, reste):
    return [R(LIGNES[nom]), S("Total | 5450", f"Total | {reste}")], {"reprise": "corriger", "a_retirer": [LIGNES[nom].rstrip(" |")]}, {"Clients": {"Total": {"Montant": reste}}}


PLUS = {"Clients": {"Total": {"Montant": 5950}}}
GESTES = [
    G(A1, "retirer", "Enlève M. Haddad, c’est fini.", *_sans("Haddad", 3600)),
    G(A1, "retirer2", "Roux est parti, enlève-le.", *_sans("Roux", 4250)),
    G(A1, "retirer3", "Retire Pascal.", *_sans("Pascal", 4000)),
    G(A1, "ligne", "Ajoute Vidal, à Volx, 500 €, en tête de liste.", [A(TETE, VIDAL), S("Total | 5450", "Total | 5950")], calcul=PLUS),
    G(A1, "ligne2", "Ajoute Vidal, à Volx, 500 €, tout en bas.", [A(LIGNES["Pascal"], VIDAL), S("Total | 5450", "Total | 5950")], calcul=PLUS),
    G(A1, "colonne", "Ajoute une colonne Suivi, vide sauf « relancé » pour Roux.", [C(TETE, ["Suivi", "relancé", "", "", "", "", ""])]),
]
