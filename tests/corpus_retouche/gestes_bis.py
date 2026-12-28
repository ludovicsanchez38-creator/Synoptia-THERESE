"""Les gestes des neuf fichiers écrits après les corrections."""

from tests.corpus_retouche.gestes import AUTRE, COULEUR, GROS, A, C, R, S
from tests.corpus_retouche.gestes import Geste as G

V1, V2, V3, Y1, Y2, Y3, Y4, Q1, Q2 = (
    "V01 salle tilleuls.docx",
    "V02 menu ginette.docx",
    "V03 rapport serrurier.docx",
    "Y01 heures aide.xlsx",
    "Y02 marches maraichere.xlsx",
    "Y03 adherents poterie.xlsx",
    "Y04 fiche traiteur.xlsx",
    "Q01 formules velos.pptx",
    "Q02 toit couvreur.pptx",
)


def RET(*x):
    return {"reprise": "corriger", "a_retirer": list(x)}


GESTES = [
    G(V1, "prix", "La salle passe à 450 €, refais le total et l’arrhes.", [S("⇥420,00 €", "⇥450,00 €"), S("510,00 €", "540,00 €"), S("255,00 €", "270,00 €")]),
    G(
        V1,
        "ligne",
        "Ajoute la sono dans le tableau, 60 €, et refais les comptes.",
        [A("Ménage⇥sols et sanitaires⇥90,00 €", "Sono⇥deux enceintes et un micro⇥60,00 €"), S("510,00 €", "570,00 €"), S("255,00 €", "285,00 €")],
    ),
    G(
        V1,
        "autre",
        "La même pour M. Hugo Vernet, du 12 au 13 juin.",
        [
            S("Mme Louise Astier", "M. Hugo Vernet"),
            S("Louise Astier", "Hugo Vernet"),
            S("La locataire", "Le locataire"),
            S("samedi 5 juin", "samedi 12 juin"),
            S("dimanche 6 juin", "dimanche 13 juin"),
        ],
        AUTRE,
    ),
    G(
        V1,
        "offre",
        "Ajoute un article sur les déchets : chacun repart avec ses poubelles.",
        [A("La musique s’arrête à 1 h du matin.", "Article 5 - Les déchets", "Chacun repart avec ses poubelles.")],
    ),
    G(
        V1,
        "retirer",
        "Enlève l’article sur la caution.",
        [
            R("Article 3 - La caution", "Un chèque de 800,00 € est remis avec les clés, et rendu après l’état des lieux."),
            S("Article 4 - Le bruit", "Article 3 - Le bruit"),
        ],
        RET("Article 3 - La caution", "Un chèque de 800,00 € est remis avec les clés, et rendu après l’état des lieux."),
    ),
    G(V1, "gros", "On voudrait des lettres plus grandes.", [], GROS),
    G(V2, "prix", "La truite passe à 17 € et le menu à 25 €.", [S("Truite aux amandes ........ 16 €", "Truite aux amandes ........ 17 €"), S("24 €", "25 €")]),
    G(V2, "ligne", "Ajoute une blanquette de veau à 15 € dans les plats.", [A("Truite aux amandes ........ 16 €", "Blanquette de veau ........ 15 €")]),
    G(V2, "retirer", "Plus de Tatin, enlève-la.", [R("Tarte Tatin ........ 7 €")], RET("Tarte Tatin ........ 7 €")),
    G(V2, "couleur", "Le rouge, passe-le en vert olive.", [], COULEUR("vert olive")),
    G(V2, "gros", "C’est illisible depuis la table.", [], GROS),
    G(V3, "prix", "La porte est à 690 €, corrige le total.", [S("640 €", "690 €"), S("725 € HT", "775 € HT"), S("797,50 €", "852,50 €")]),
    G(V3, "ligne", "Ajoute la porte du garage, état bon, rien à faire.", [A("Cave⇥⇥À refaire⇥Porte neuve, 640 €", "Garage⇥⇥Bon⇥Rien à faire")]),
    G(V3, "ligne2", "Dans ce qui est à prévoir, ajoute « boîte aux lettres à refixer ».", [A("pose en une journée", "Boîte aux lettres à refixer")]),
    G(
        V3,
        "colonne",
        "Ajoute une colonne Date, le 20 janvier pour le local vélos, le 2 février pour la cave.",
        [C("Porte⇥Photo⇥État⇥Travaux", ["Date", "", "20 janvier", "2 février"])],
    ),
    G(
        Y1,
        "ligne",
        "Ajoute vendredi 15 : repas, une heure.",
        [
            A("2027-01-13 00:00:00 | Courses | 1.5 | 35,25 €", "15/01/2027 | Repas | 1 | 23,50 €"),
            S("Semaine |  | 3.5 | 82,25 €", "Semaine |  | 4.5 | 105,75 €"),
        ],
        formules=[S("| Repas | 1 | 23,50 €\nSemaine |  | 4.5 | 105,75 €\n2027-01-11", "| Repas | 1 | 23,50 €\nSemaine |  | 4.5 | 105,75 €\n2027-01-11")],
        calcul={"Janvier": {"Semaine#2": {"Heures": 4.5, "Montant": 105.75}}},
    ),
    G(
        Y1,
        "prix",
        "Le taux passe à 24 €.",
        [S("Taux horaire |  |  | 23,50 €", "Taux horaire |  |  | 24,00 €")],
        calcul={"Janvier": {"Repas": {"Montant": 24}, "Semaine#2": {"Montant": 84}, "Semaine#1": {"Montant": 108}}},
    ),
    G(
        Y1,
        "retirer",
        "Le 6 janvier, elle n’est pas venue : enlève.",
        [R("2027-01-06 00:00:00 | Courses | 1.5 | 35,25 €"), S("Semaine |  | 4.5 | 105,75 €", "Semaine |  | 3 | 70,50 €")],
        RET("06/01/2027 | Courses | 1,5 | 35,25 €"),
        calcul={"Janvier": {"Repas": {"Montant": 23.5}, "Semaine#2": {"Montant": 82.25}, "Semaine#1": {"Montant": 70.5}}},
    ),
    G(
        Y2,
        "ligne",
        "Ajoute 18 melons à 3 € au marché du mercredi.",
        [
            A("Courgettes | 21 | 2,60 € | 54,60 €", "Melons | 18 | 3,00 € | 54,00 €"),
            S("Total |  |  | 224,20 €", "Total |  |  | 278,20 €"),
            S("598,80 €", "652,80 €"),
        ],
        formules=[S("| 18 | 3,00 € | 54,00 €", "| 18 | 3,00 € | =B5*C5")],
        calcul={
            "Marchés": {
                "Courgettes": {"Recette": 54.6},
                "Total de la semaine": {"Recette": 652.8},
                "Total#1": {"Recette": 278.2},
                "Total#2": {"Recette": 374.6},
            }
        },
    ),
    G(
        Y2,
        "ligne2",
        "Samedi j’ai aussi vendu 12 aubergines à 2,40 €.",
        [
            A("Melons | 25 | 3,00 € | 75,00 €", "Aubergines | 12 | 2,40 € | 28,80 €"),
            S("Total |  |  | 374,60 €", "Total |  |  | 403,40 €"),
            S("598,80 €", "627,60 €"),
        ],
        calcul={
            "Marchés": {
                "Aubergines": {"Recette": 28.8},
                "Total de la semaine": {"Recette": 627.6},
                "Total#1": {"Recette": 224.2},
                "Total#2": {"Recette": 403.4},
            }
        },
    ),
    G(
        Y2,
        "colonne",
        "Ajoute une colonne Invendus, vide.",
        [S("Légume | Quantité | Prix | Recette", "Légume | Quantité | Prix | Recette | Invendus")],
        calcul={"Marchés": {"Total de la semaine": {"Recette": 598.8}}},
    ),
    G(
        Y3,
        "ligne",
        "Ajoute M. Faure, cours du jeudi, il a payé 80 €, je n’ai pas son téléphone.",
        [
            A("Mme Delmas | 0600000013 |  | Lundi | 0,00 € | 240,00 €", "M. Faure |  |  | Jeudi | 80,00 € | 160,00 €"),
            S("Total |  |  |  | 600,00 € | 360,00 €", "Total |  |  |  | 680,00 € | 520,00 €"),
        ],
        formules=[S("| 80,00 € | 160,00 €", "| 80,00 € | =240-E7")],
        calcul={"Adhérents": {"M. Faure": {"Payé": 80, "Reste": 160}, "M. Escande": {"Payé": 240, "Reste": 0}, "Total": {"Payé": 680, "Reste": 520}}},
    ),
    G(
        Y3,
        "retirer",
        "M. Chastel arrête, enlève-le.",
        [R("M. Chastel | 0600000012 |  | Jeudi | 240,00 € | 0,00 €"), S("600,00 €", "360,00 €")],
        RET("M. Chastel"),
        calcul={"Adhérents": {"Mme Delmas": {"Reste": 240}, "Total": {"Payé": 360, "Reste": 360}}},
    ),
    G(
        Y3,
        "couleur",
        "Surligne ceux du lundi en vert.",
        [],
        {"reprise": "corriger", "a_colorer": [{"colonne": "Cours", "valeur": "Lundi", "couleur": "vert", "surligner": True}]},
    ),
    G(
        Y4,
        "colonne",
        "Ajoute le fournisseur juste après l’ingrédient : boucherie, primeur, cave, boucherie.",
        [
            S("Ingrédient |", "Ingrédient | Fournisseur |"),
            S("Bœuf |", "Bœuf | Boucherie |"),
            S("Carottes |", "Carottes | Primeur |"),
            S("Vin rouge |", "Vin rouge | Cave |"),
            S("Lardons |", "Lardons | Boucherie |"),
            S("Total |", "Total |  |"),
            S("Prix de vente TTC pour 6 |", "Prix de vente TTC pour 6 |  |"),
        ],
        calcul={"Fiche": {"Bœuf": {"Coût": 18.27}, "Total": {"Coût": 26.586, "Part": 1}, "Prix de vente TTC pour 6": {"Coût": 87.7338}}},
    ),
    G(
        Y4,
        "ligne",
        "J’ai oublié les oignons : 300 g à 2,20 € le kilo.",
        [A("Lardons | 0.2 | 9,50 € | 2,00 € | 7,5 %", "Oignons | 0.3 | 2,20 € | 0,69 € | 2,5 %")],
        formules=[S("| 0,69 € | 2,5 %", "| =B6*C6*(1+Réglages!B2) | =D6/D7")],
        calcul={"Fiche": {"Oignons": {"Coût": 0.693}, "Total": {"Coût": 27.279, "Part": 1}, "Prix de vente TTC pour 6": {"Coût": 27.279 * 3.3}}},
    ),
    G(Y4, "prix", "Le bœuf est à 15,20 € le kilo.", [S("| 14,50 €", "| 15,20 €")], calcul={"Fiche": {"Bœuf": {"Prix au kg": 15.2, "Coût": 1.2 * 15.2 * 1.05}}}),
    G(Q1, "prix", "La journée passe à 45 €.", [S("42 €", "45 €")]),
    G(
        Q1,
        "offre",
        "Ajoute une troisième formule, la semaine : vélo électrique et sacoches, 190 €.",
        [S("Deux formules", "Trois formules"), A("42 €", "La semaine", "Vélo électrique et sacoches", "190 €")],
    ),
    G(Q1, "retirer", "La dernière page ne sert plus.", [("D", 3)], RET("Réserver 04 50 00 60 60 ouvert tous les jours d’avril à octobre")),
    G(
        Q2,
        "offre",
        "Ajoute un quatrième rendez-vous, le 9 avril : réception du chantier.",
        [S("Votre toit en trois rendez-vous", "Votre toit en quatre rendez-vous"), A("Début du chantier", "9 avril", "Réception du chantier")],
    ),
    G(
        Q2,
        "ligne",
        "Ajoute les gouttières, 24 m, 960 €, et refais le total.",
        [A("Zinguerie⇥24 m⇥1 680 €", "Gouttières⇥24 m⇥960 €"), S("14 580 €", "15 540 €")],
    ),
    G(Q2, "prix", "L’isolation est à 3 200 €.", [S("3 010 €", "3 200 €"), S("14 580 €", "14 770 €")]),
]
