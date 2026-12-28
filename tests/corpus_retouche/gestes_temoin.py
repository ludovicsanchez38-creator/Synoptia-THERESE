"""Les gestes des sept fichiers témoins."""

from tests.corpus_retouche.gestes import AUTRE, COULEUR, GROS, A, C, L, R, S
from tests.corpus_retouche.gestes import Geste as G

T1, T2, T3, T4, T5, T6, T7 = (
    "T01 relance imprimeur.docx",
    "T02 planning pharmacie.docx",
    "T03 savon.docx",
    "T04 devis menuisier.xlsx",
    "T05 chantiers chauffagiste.xlsx",
    "T06 fleurs entreprise.pptx",
    "T07 coach.pptx",
)
def RET(*x):
    return {"reprise": "corriger", "a_retirer": list(x)}
GESTES = [
    G(T1, "prix", "La seconde facture est de 460 €, corrige.", [S("⇥420,00 €", "⇥460,00 €"), S("1 284,00 €", "1 324,00 €")]),
    G(
        T1,
        "ligne",
        "Ajoute la F-2026-335 du 18 décembre, 210 €.",
        [
            A("F-2026-327⇥02/12/2026⇥420,00 €", "F-2026-335⇥18/12/2026⇥210,00 €"),
            S("deux factures en attente", "trois factures en attente"),
            S("ces deux factures", "ces trois factures"),
            S("1 284,00 €", "1 494,00 €"),
        ],
    ),
    G(
        T1,
        "autre",
        "La même lettre pour M. Paul Garcin, Papeterie des Halles, 8 rue Carnot, 84000 Avignon.",
        [
            S("Librairie Le Marque-Page", "Papeterie des Halles"),
            S("Mme Sylvie Noguès", "M. Paul Garcin"),
            S("3 place Pie, 84000 Avignon", "8 rue Carnot, 84000 Avignon"),
            S("Madame,", "Monsieur,"),
        ],
        AUTRE,
    ),
    G(
        T1,
        "retirer",
        "Elle a réglé la première, enlève-la.",
        [
            R("F-2026-311⇥12/11/2026⇥864,00 €"),
            S("deux factures en attente", "une facture en attente"),
            S("ces deux factures restent à régler, pour un total de 1 284,00 € TTC", "cette facture reste à régler, soit 420,00 € TTC"),
            S("Total⇥⇥1 284,00 €", "Total⇥⇥420,00 €"),
        ],
        RET("F-2026-311 12/11/2026 864,00 €"),
    ),
    G(T1, "gros", "Agrandis un peu, elle voit mal.", [], GROS),
    G(T2, "prix", "Mardi soir, Samir est en réserve.", [L("Samir⇥Réserve⇥Comptoir⇥⇥Comptoir⇥Comptoir⇥", "Samir⇥Réserve⇥Comptoir⇥⇥Réserve⇥Comptoir⇥")]),
    G(T2, "ligne", "Ajoute Nadège : comptoir lundi matin et mercredi soir.", [A("Lucie⇥⇥⇥Comptoir⇥⇥Réserve⇥Comptoir", "Nadège⇥Comptoir⇥⇥⇥⇥⇥Comptoir")]),
    G(T2, "retirer", "Lucie est partie, enlève-la.", [R("Lucie⇥⇥⇥Comptoir⇥⇥Réserve⇥Comptoir")], RET("Lucie")),
    G(T2, "couleur", "Mets les jours en orange plutôt qu’en bleu.", [], COULEUR("orange")),
    G(T3, "prix", "Le savon passe à 7 €.", [S("6,50 €", "7,00 €")]),
    G(T3, "ligne", "Ajoute un format invité : 25 g, 2 €.", [A("Coffret⇥4 × 100 g⇥24,00 €", "Invité⇥25 g⇥2,00 €")]),
    G(
        T3,
        "colonne",
        "Ajoute une colonne avec le temps de séchage : six semaines, huit semaines, six semaines.",
        [C("Format⇥Poids⇥Prix", ["Séchage", "six semaines", "huit semaines", "six semaines"])],
    ),
    G(T3, "gros", "En plus grand, c’est pour poser sur le stand.", [], GROS),
    G(
        T4,
        "prix",
        "Les fenêtres sont à 820 €.",
        [S("| 780,00 €", "| 820,00 €"), S("2 106,00 €", "2 214,00 €")],
        calcul={
            "Devis": {
                "Fenêtre deux vantaux": {"Total HT": 2214},
                "Total TTC": {"Total HT": (2232.5 + 2214 + 672) * 1.1},
                "Acompte 40 %": {"Total HT": round((2232.5 + 2214 + 672) * 0.44, 2)},
            }
        },
    ),
    G(
        T4,
        "ligne",
        "Ajoute l’évacuation de l’ancienne porte, 120 €, sans remise.",
        [
            A("Pose et réglages | 14 | 48,00 € | 0 % | 672,00 €", "Évacuation de l’ancienne porte | 1 | 120,00 € | 0 % | 120,00 €"),
            S("5 010,50 €", "5 130,50 €"),
        ],
        formules=[S("| 0 % | 120,00 €", "| 0 % | =B12*C12*(1-D12)")],
        calcul={"Devis": {"Évacuation de l’ancienne porte": {"Total HT": 120}, "Total HT": {"Total HT": 5130.5}, "Total TTC": {"Total HT": 5643.55}}},
    ),
    G(
        T4,
        "retirer",
        "Il pose lui-même, enlève la pose.",
        [R("Pose et réglages | 14 | 48,00 € | 0 % | 672,00 €"), S("5 010,50 €", "4 338,50 €")],
        RET("Pose et réglages"),
        calcul={"Devis": {"Total HT": {"Total HT": 4338.5}, "Total TTC": {"Total HT": 4772.35}}},
    ),
    G(
        T4,
        "autre",
        "Le même devis pour M. Jean Calmels, 22 avenue Gambetta, 46100 Figeac, numéro 2027-09.",
        [S("Mme Aline Bories", "M. Jean Calmels"), S("5 quai Bessières, 46100 Figeac", "22 avenue Gambetta, 46100 Figeac"), S("2027-08", "2027-09")],
        AUTRE,
    ),
    G(
        T5,
        "ligne",
        "Ajoute le chantier Boulangerie Roche, du 18 au 20 janvier.",
        [
            L(" |  |  |  |  |  |  | ", "Boulangerie Roche | 18/01/2027 | 20/01/2027 | 3 | 0 % |  |  | "),
            A("Boulangerie Roche | 18/01/2027 | 20/01/2027 | 3 | 0 % |  |  | ", " |  |  |  |  |  |  | "),
            S("| 82 |", "| 85 |"),
        ],
        formules=[S("| 20/01/2027 | 3 |", "| 20/01/2027 | =C6-B6+1 |")],
        calcul={"Chantiers": {"Boulangerie Roche": {"Jours": 3, "Avancement": 0}, "Dernier jour": {"Jours": 85}, "Hôtel Bellevue": {"Jours": 39}}},
    ),
    G(
        T5,
        "ligne2",
        "Ajoute Karim dans l’équipe, 06 00 00 00 34.",
        [
            S(
                "Hôtel Bellevue | 2026-12-01 00:00:00 | 2027-01-08 00:00:00 | 39 | 90 % |  |  | ",
                "Hôtel Bellevue | 2026-12-01 00:00:00 | 2027-01-08 00:00:00 | 39 | 90 % |  | Karim | 0600000034",
            )
        ],
        calcul={"Chantiers": {"Dernier jour": {"Jours": 82}}},
    ),
    G(
        T5,
        "retirer",
        "Le gymnase est fini, enlève-le.",
        [
            L(
                "Gymnase | 2027-01-04 00:00:00 | 2027-01-22 00:00:00 | 19 | 40 % |  | Omar | 0600000031",
                "Mme Vidal | 2027-01-11 00:00:00 | 2027-01-15 00:00:00 | 5 | 0 % |  | Omar | 0600000031",
            ),
            L(
                "Mme Vidal | 2027-01-11 00:00:00 | 2027-01-15 00:00:00 | 5 | 0 % |  | Vincent | 0600000032",
                "École Jaurès | 2027-02-08 00:00:00 | 2027-02-26 00:00:00 | 19 | 0 % |  | Vincent | 0600000032",
            ),
            L(
                "École Jaurès | 2027-02-08 00:00:00 | 2027-02-26 00:00:00 | 19 | 0 % |  | Théo | 0600000033",
                "Hôtel Bellevue | 2026-12-01 00:00:00 | 2027-01-08 00:00:00 | 39 | 90 % |  | Théo | 0600000033",
            ),
            R("Hôtel Bellevue | 2026-12-01 00:00:00 | 2027-01-08 00:00:00 | 39 | 90 % |  |  | "),
            S("| 82 |", "| 63 |"),
        ],
        RET("Gymnase"),
        calcul={"Chantiers": {"Mme Vidal": {"Jours": 5}, "Dernier jour": {"Jours": 63}}},
    ),
    G(
        T5,
        "prix",
        "Mme Vidal est à la moitié.",
        [S("2027-01-15 00:00:00 | 5 | 0 %", "2027-01-15 00:00:00 | 5 | 50 %")],
        calcul={"Chantiers": {"Mme Vidal": {"Avancement": 0.5, "Jours": 5}}},
    ),
    G(T6, "prix", "L’abonnement passe à 90 €.", [S("85 € par mois", "90 € par mois")]),
    G(T6, "ligne", "Ajoute le lycée Carnot, depuis 2026.", [A("Clinique du Parc⇥2024", "Lycée Carnot⇥2026")]),
    G(T6, "ligne2", "Dans l’abonnement, ajoute « reprise du bouquet fané ».", [A("85 € par mois", "Reprise du bouquet fané")]),
    G(T6, "retirer", "La page des clients, enlève-la.", [("D", 3)], RET("Ils nous font confiance")),
    G(T7, "prix", "Forme passe à 85 €.", [S("80 €", "85 €")]),
    G(
        T7,
        "offre",
        "Ajoute un quatrième programme, Duo, 120 € : à deux, une séance par semaine.",
        [S("Mes trois programmes", "Mes quatre programmes"), A("plan sur douze semaines", "Duo", "120 €", "à deux", "une séance par semaine")],
    ),
    G(
        T7,
        "retirer",
        "Enlève Marathon.",
        [S("Mes trois programmes", "Mes deux programmes"), R("Marathon", "150 €", "quatre séances par semaine", "plan sur douze semaines")],
        RET("Marathon", "150 €", "quatre séances par semaine", "plan sur douze semaines"),
    ),
]
