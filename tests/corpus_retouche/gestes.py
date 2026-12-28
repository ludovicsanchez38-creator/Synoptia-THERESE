"""Les gestes du quotidien, fichier par fichier : la phrase, ce que le modèle recopie (la lecture du fichier, avec ces seules différences), et ce qui doit en sortir.

S(ancien, neuf) : partout. L(ligne, ligne) : une ligne entière. A(ligne, *neuves) : après elle. R(ligne) : elle s'en va. C(première ligne, valeurs) : une colonne de plus à droite.
Dans les lignes, « > » entouré d'espaces ne sert pas : la tabulation des tableaux Word et PowerPoint s'écrit ⇥, la barre des classeurs reste « | »."""

from dataclasses import dataclass, field


@dataclass
class Geste:
    fichier: str
    genre: str
    message: str
    edits: list
    champs: dict = field(default_factory=lambda: {"reprise": "corriger"})
    #: Classeur : ce que la feuille doit donner une fois recalculée, {feuille: {intitulé de ligne: {colonne: valeur}}}.
    calcul: dict = field(default_factory=dict)
    #: Classeur : la ligne ou la colonne neuve écrite en formules plutôt qu'en valeurs (seconde façon du modèle).
    formules: list = field(default_factory=list)
    #: Ce que la mesure tolère, dit en clair (un numéro d'article qui suit, par exemple).
    note: str = ""

    @property
    def nom(self):
        return f"{self.fichier.split()[0]}-{self.genre}"


def S(a, b):
    return ("S", a, b)


def L(a, b):
    return ("L", a, b)


def A(a, *b):
    return ("A", a, *b)


def R(*a):
    return ("R", *a)


def C(a, vals):
    return ("C", a, vals)


AUTRE, COULEUR, GROS = (
    {"reprise": "autre_destinataire"},
    lambda c: {"reprise": "corriger", "couleur_generale": c},
    {"reprise": "corriger", "texte_plus_grand": True},
)
G = Geste
W = {
    k: v
    for k, v in (
        ("W01", "W01 devis plombier.docx"),
        ("W02", "W02 contrat couvreur.docx"),
        ("W03", "W03 tarifs osteopathe.docx"),
        ("W04", "W04 mariage fleuriste.docx"),
        ("W05", "W05 depliant auto-ecole.docx"),
        ("W06", "W06 fiche electricien.docx"),
        ("W07", "W07 commande boulangere.docx"),
        ("W08", "W08 formule photographe.docx"),
        ("W09", "W09 entretien paysagiste.docx"),
        ("W10", "W10 tarifs coiffeuse.docx"),
        ("X01", "X01 chiffrage plombier.xlsx"),
        ("X02", "X02 couts boulangere.xlsx"),
        ("X03", "X03 planning garage.xlsx"),
        ("X04", "X04 factures peintre.xlsx"),
        ("X05", "X05 reservations gite.xlsx"),
        ("X06", "X06 stock fleuriste.xlsx"),
        ("X07", "X07 recettes taxi.xlsx"),
        ("X08", "X08 debit menuisier.xlsx"),
        ("X09", "X09 caisse apicultrice.csv"),
        ("P01", "P01 finitions menuisiere.pptx"),
        ("P02", "P02 architecte interieur.pptx"),
        ("P03", "P03 prix gite.pptx"),
        ("P04", "P04 paniers charcutier.pptx"),
        ("P05", "P05 services pressing.pptx"),
        ("P06", "P06 etapes macon.pptx"),
        ("P07", "P07 soins institut.pptx"),
    )
}
m1 = "Main-d’œuvre, compagnon⇥16⇥h⇥52,00 €⇥832,00 €"

GESTES = [
    # --- Word -----------------------------------------------------------------------
    G(
        W["W01"],
        "prix",
        "Le mitigeur est passé à 189 € pièce, corrige le devis et les totaux.",
        [
            L("Mitigeur thermostatique de douche⇥2⇥u⇥172,00 €⇥344,00 €", "Mitigeur thermostatique de douche⇥2⇥u⇥189,00 €⇥378,00 €"),
            S("3 644,00 €", "3 678,00 €"),
            S("364,40 €", "367,80 €"),
            S("4 008,40 €", "4 045,80 €"),
            S("1 202,52 €", "1 213,74 €"),
        ],
    ),
    G(
        W["W01"],
        "ligne",
        "Ajoute un receveur extra-plat 90 × 90 à 265 € sous le mitigeur, et refais les totaux.",
        [
            A("Mitigeur thermostatique de douche⇥2⇥u⇥172,00 €⇥344,00 €", "Receveur extra-plat 90 × 90⇥1⇥u⇥265,00 €⇥265,00 €"),
            S("3 644,00 €", "3 909,00 €"),
            S("364,40 €", "390,90 €"),
            S("4 008,40 €", "4 299,90 €"),
            S("1 202,52 €", "1 289,97 €"),
        ],
    ),
    G(
        W["W01"],
        "colonne",
        "Ajoute une colonne TVA à droite, 10 % sur chaque ligne.",
        [C("Désignation⇥Qté⇥Unité⇥PU HT⇥Total HT", ["TVA", "", "10 %", "10 %", "", "10 %", "10 %", "10 %", "", "", ""])],
    ),
    G(
        W["W01"],
        "autre",
        "Fais le même devis pour M. Alain Corre, 14 rue Jean-Jaurès, 29200 Brest, daté du 18 janvier.",
        [
            L("Client : Mme Soizic Le Goff, 3 rue de Siam, 29200 Brest", "Client : M. Alain Corre, 14 rue Jean-Jaurès, 29200 Brest"),
            L("Brest, le 11 janvier 2027", "Brest, le 18 janvier 2027"),
        ],
        AUTRE,
    ),
    G(
        W["W01"],
        "retirer",
        "Enlève la dépose de l’ancien ballon, il la fait lui-même. Refais les totaux.",
        [
            R("Dépose et évacuation de l’ancien ballon⇥1⇥forfait⇥145,00 €⇥145,00 €"),
            S("3 644,00 €", "3 499,00 €"),
            S("364,40 €", "349,90 €"),
            S("4 008,40 €", "3 848,90 €"),
            S("1 202,52 €", "1 154,67 €"),
        ],
        {"reprise": "corriger", "a_retirer": ["Dépose et évacuation de l’ancien ballon 1 forfait 145,00 € 145,00 €"]},
    ),
    G(W["W01"], "couleur", "Mets-le en vert foncé plutôt.", [], COULEUR("vert foncé")),
    G(W["W01"], "gros", "Écris plus gros, elle n’a plus de bons yeux.", [], GROS),
    G(
        W["W02"],
        "prix",
        "Le chantier passe à 15 400 € HT, refais tous les montants du contrat.",
        [S("14 850,00 €", "15 400,00 €"), S("16 335,00 €", "16 940,00 €"), S("4 900,50 €", "5 082,00 €"), S("11 434,50 €", "11 858,00 €")],
    ),
    G(
        W["W02"],
        "ligne",
        "Ajoute « dépose de l’antenne » dans ce que fait l’entreprise.",
        [
            L("nettoyage du jardin en fin de chantier.", "nettoyage du jardin en fin de chantier ;"),
            A("nettoyage du jardin en fin de chantier ;", "dépose de l’ancienne antenne."),
        ],
    ),
    G(
        W["W02"],
        "offre",
        "Ajoute un article sur la garantie après l’assurance : les fuites sont reprises gratuitement pendant dix ans.",
        [
            A(
                "L’entreprise est couverte par une assurance décennale n° 45-778-XB.",
                "7. Garantie",
                "Toute fuite signalée dans les dix ans est reprise gratuitement.",
            ),
            S("7. Résiliation", "8. Résiliation"),
            S("8. Litiges", "9. Litiges"),
        ],
    ),
    G(
        W["W02"],
        "autre",
        "Le même contrat pour Mme Jeanne Vialle, 8 rue du Pont, 19000 Tulle.",
        [
            S("M. Étienne Roubeyrie, 5 impasse des Chênes, 19150 Laguenne", "Mme Jeanne Vialle, 8 rue du Pont, 19000 Tulle"),
            S("Étienne Roubeyrie", "Jeanne Vialle"),
        ],
        AUTRE,
    ),
    G(
        W["W02"],
        "retirer",
        "Enlève l’article sur l’assurance.",
        [
            R("6. Assurance", "L’entreprise est couverte par une assurance décennale n° 45-778-XB."),
            S("7. Résiliation", "6. Résiliation"),
            S("8. Litiges", "7. Litiges"),
        ],
        {"reprise": "corriger", "a_retirer": ["6. Assurance", "L’entreprise est couverte par une assurance décennale n° 45-778-XB."]},
    ),
    G(W["W02"], "gros", "écris plus gros stp", [], GROS),
    G(W["W02"], "couleur", "Passe-le en bleu marine.", [], COULEUR("bleu marine")),
    G(
        W["W03"],
        "prix",
        "La consultation de suivi passe à 58 €, et le forfait à 160 €.",
        [S("Consultation de suivi⇥55 €", "Consultation de suivi⇥58 €"), S("150 €", "160 €")],
    ),
    G(W["W03"], "ligne", "Ajoute les femmes enceintes à 60 €, sous le nourrisson.", [A("Nourrisson, jusqu’à un an⇥50 €", "Femme enceinte⇥60 €")]),
    G(
        W["W03"],
        "retirer",
        "Je ne vais plus à domicile, enlève cette partie.",
        [R("À DOMICILE", "Dans Rodez⇥75 €", "Jusqu’à 20 km⇥85 €")],
        {"reprise": "corriger", "a_retirer": ["À DOMICILE", "Dans Rodez 75 €", "Jusqu’à 20 km 85 €"]},
    ),
    G(W["W03"], "gros", "Plus gros, c’est pour la salle d’attente.", [], GROS),
    G(W["W03"], "couleur", "Mets les titres et les prix dans un bleu foncé, pas en vert.", [], COULEUR("bleu foncé")),
    G(
        W["W04"],
        "prix",
        "Les centres de table sont à 48 € pièce maintenant, refais le total et l’acompte.",
        [S("540,00 €", "576,00 €"), S("1 230,00 €", "1 266,00 €"), S("492,00 €", "506,40 €")],
    ),
    G(
        W["W04"],
        "ligne",
        "Ajoute six boutonnières pour 48 €, avant le total, et recalcule.",
        [A("Arche de la cérémonie⇥1⇥390,00 €", "Boutonnières⇥6⇥48,00 €"), S("1 230,00 €", "1 278,00 €"), S("492,00 €", "511,20 €")],
    ),
    G(
        W["W04"],
        "autre",
        "La même proposition pour Mlle Sarah Benayoun et M. Tom Keller, le 12 juin 2027.",
        [S("Mlle Anaïs Bourreau et M. Hugo Lemesle, le 22 mai 2027", "Mlle Sarah Benayoun et M. Tom Keller, le 12 juin 2027")],
        AUTRE,
    ),
    G(
        W["W04"],
        "retirer",
        "Ils ne veulent plus de l’arche, enlève-la et recalcule.",
        [R("Arche de la cérémonie⇥1⇥390,00 €"), S("1 230,00 €", "840,00 €"), S("492,00 €", "336,00 €")],
        {"reprise": "corriger", "a_retirer": ["Arche de la cérémonie 1 390,00 €"]},
    ),
    G(
        W["W04"],
        "colonne",
        "Ajoute une colonne avec la couleur : blanc partout, sauf l’arche en vert.",
        [C("Pièce⇥Nombre⇥Prix TTC", ["Couleur", "blanc", "blanc", "blanc", "vert", ""])],
    ),
    G(W["W05"], "prix", "L’heure de conduite en plus passe à 57 €, le forfait 20 h à 1 240 €.", [S("54 €", "57 €"), S("1 190 €", "1 240 €")]),
    G(W["W05"], "ligne", "Ajoute un forfait 40 h à 2 090 € dans le permis B.", [A("Forfait 30 h : 1 640 €", "Forfait 40 h : 2 090 €")]),
    G(
        W["W05"],
        "offre",
        "Ajoute le permis moto : formation A2, 20 h, 890 €, et la passerelle vers le permis A, 7 h, 290 €.",
        [A("Passerelle vers la boîte manuelle, 7 h : 420 €", "Permis moto", "Formation A2, 20 h : 890 €", "Passerelle vers le permis A, 7 h : 290 €")],
    ),
    G(
        W["W05"],
        "retirer",
        "On arrête la conduite accompagnée, enlève-la.",
        [R("Conduite accompagnée", "Formation initiale : 1 290 €", "Rendez-vous pédagogique : 80 €")],
        {"reprise": "corriger", "a_retirer": ["Conduite accompagnée", "Formation initiale : 1 290 €", "Rendez-vous pédagogique : 80 €"]},
    ),
    G(W["W05"], "gros", "Plus gros, on n’arrive pas à lire.", [], GROS),
    G(
        W["W06"],
        "autre",
        "Remplis la même fiche pour Mme Odette Lacan, 12 rue Villegoudou, 81100 Castres, visite du 14 décembre.",
        [
            L("Client : M. Paul Estève", "Client : Mme Odette Lacan"),
            L("Adresse : 7 chemin de la Borie, 81100 Castres", "Adresse : 12 rue Villegoudou, 81100 Castres"),
            L("Date de la visite : 8 décembre 2026", "Date de la visite : 14 décembre 2026"),
        ],
        AUTRE,
    ),
    G(
        W["W06"],
        "ligne",
        "Ajoute la VMC dans les points contrôlés : conforme, filtre nettoyé.",
        [A("Chauffe-eau⇥non⇥résistance à remplacer", "VMC⇥oui⇥filtre nettoyé")],
    ),
    G(W["W06"], "prix", "C’était 165 € TTC, dont 15 € de TVA.", [S("148,50 €", "165,00 €"), S("13,50 €", "15,00 €")]),
    G(W["W07"], "prix", "Le croissant passe à 0,90 €.", [L("Viennoiseries⇥Croissant⇥0,85 €⇥30⇥30⇥45", "Viennoiseries⇥Croissant⇥0,90 €⇥30⇥30⇥45")]),
    G(
        W["W07"],
        "ligne",
        "Ajoute la brioche au sucre dans les viennoiseries, 1,10 €, 10 le lundi, 10 le mercredi, 20 le vendredi.",
        [A("⇥Pain au chocolat⇥0,90 €⇥30⇥30⇥45", "⇥Brioche au sucre⇥1,10 €⇥10⇥10⇥20")],
    ),
    G(
        W["W07"],
        "colonne",
        "On livre aussi le samedi : ajoute la colonne, vide.",
        [C("Famille⇥Produit⇥Prix HT⇥Lundi⇥Mercredi⇥Vendredi", ["Samedi", "", "", "", "", "", "", ""])],
    ),
    G(
        W["W07"],
        "autre",
        "Le même bon pour le Camping du Causse, avec les quantités à remplir.",
        [
            L("Client : Hôtel des Remparts", "Client : Camping du Causse"),
            S("⇥40⇥40⇥60", "⇥⇥⇥"),
            S("⇥4⇥⇥6", "⇥⇥⇥"),
            S("2,90 €⇥⇥2⇥", "2,90 €⇥⇥⇥"),
            S("⇥30⇥30⇥45", "⇥⇥⇥"),
            S("14,50 €⇥⇥⇥2", "14,50 €⇥⇥⇥"),
            S("16,00 €⇥⇥⇥1", "16,00 €⇥⇥⇥"),
        ],
        {"reprise": "vider"},
    ),
    G(
        W["W07"],
        "retirer",
        "On n’a plus de pain de mie, enlève-le.",
        [R("⇥Pain de mie⇥2,90 €⇥⇥2⇥")],
        {"reprise": "corriger", "a_retirer": ["Pain de mie 2,90 € 2"]},
    ),
    G(
        W["W08"],
        "prix",
        "La formule passe à 2 050 €, recalcule l’acompte et le solde.",
        [S("1 950 €", "2 050 €"), S("585 €", "615 €"), S("1 365 €", "1 435 €")],
    ),
    G(W["W08"], "ligne", "Ajoute l’option drone, trente minutes, 250 €.", [A("Album parents, 20 pages⇥180 €", "Drone, trente minutes⇥250 €")]),
    G(
        W["W08"],
        "autre",
        "La même pour Zoé et Karim, mariage le 4 septembre 2027, réservé jusqu’au 28 février.",
        [S("Léa et Bastien", "Zoé et Karim"), S("3 juillet 2027", "4 septembre 2027"), S("31 janvier 2027", "28 février 2027")],
        AUTRE,
    ),
    G(W["W08"], "gros", "Tu peux écrire plus gros ?", [], GROS),
    G(W["W08"], "couleur", "Mets tout ça en bordeaux.", [], COULEUR("bordeaux")),
    G(W["W09"], "prix", "Le forfait passe à 4 200 €, donc 350 € par mois.", [S("3 960,00 €", "4 200,00 €"), S("330,00 €", "350,00 €")]),
    G(
        W["W09"],
        "ligne",
        "Ajoute l’arrosage au calendrier : deux passages par mois de juin à août.",
        [A("Désherbage⇥⇥⇥1⇥1⇥1⇥1⇥1⇥1⇥1⇥⇥⇥", "Arrosage⇥⇥⇥⇥⇥⇥2⇥2⇥2⇥⇥⇥⇥")],
    ),
    G(
        W["W09"],
        "colonne",
        "Ajoute une colonne Total au calendrier.",
        [C("Travaux⇥Jan⇥Fév⇥Mar⇥Avr⇥Mai⇥Juin⇥Juil⇥Août⇥Sep⇥Oct⇥Nov⇥Déc", ["Total", "14", "2", "7", "5"])],
    ),
    G(
        W["W09"],
        "retirer",
        "Enlève la page du calendrier, elle est à part maintenant.",
        [
            R(
                "Calendrier des passages",
                "Travaux⇥Jan⇥Fév⇥Mar⇥Avr⇥Mai⇥Juin⇥Juil⇥Août⇥Sep⇥Oct⇥Nov⇥Déc",
                "Tonte⇥⇥⇥1⇥2⇥2⇥2⇥2⇥2⇥1⇥1⇥⇥",
                "Taille des haies⇥⇥⇥⇥⇥1⇥⇥⇥⇥1⇥⇥⇥",
                "Désherbage⇥⇥⇥1⇥1⇥1⇥1⇥1⇥1⇥1⇥⇥⇥",
                "Ramassage des feuilles⇥⇥⇥⇥⇥⇥⇥⇥⇥⇥2⇥2⇥1",
            )
        ],
        {
            "reprise": "corriger",
            "a_retirer": [
                "Calendrier des passages",
                "Travaux Jan Fév Mar Avr Mai Juin Juil Août Sep Oct Nov Déc",
                "Tonte 1 2 2 2 2 2 1 1",
                "Taille des haies 1 1",
                "Désherbage 1 1 1 1 1 1 1",
                "Ramassage des feuilles 2 2 1",
            ],
        },
    ),
    G(W["W10"], "prix", "Le balayage passe à 79 € et la barbe seule à 16 €.", [L("Balayage⇥75 €⇥⇥Barbe seule⇥15 €", "Balayage⇥79 €⇥⇥Barbe seule⇥16 €")]),
    G(W["W10"], "ligne", "Ajoute chez les hommes la coupe étudiant à 20 €.", [L("Soin profond⇥18 €⇥⇥⇥", "Soin profond⇥18 €⇥⇥Coupe étudiant⇥20 €")]),
    G(W["W10"], "ligne2", "Ajoute chez les femmes le lissage à 110 €.", [A("Soin profond⇥18 €⇥⇥⇥", "Lissage⇥110 €⇥⇥⇥")]),
    G(W["W10"], "gros", "Écris plus gros, c’est pour la vitrine.", [], GROS),
    G(W["W10"], "couleur", "Le violet, je n’aime plus : en vert sapin.", [], COULEUR("vert sapin")),
    # --- Excel ----------------------------------------------------------------------
    G(
        W["X01"],
        "prix",
        "Le mitigeur est à 189 €, pas 172.",
        [
            L("Mitigeur de douche | 2 | u | 172,00 € | 10 % | 344,00 €", "Mitigeur de douche | 2 | u | 189,00 € | 10 % | 378,00 €"),
            S("1 498,00 €", "1 532,00 €"),
            S("3 833,00 €", "3 867,00 €"),
            S("364,40 €", "367,80 €"),
            S("4 235,20 €", "4 272,60 €"),
        ],
        calcul={
            "Chiffrage": {
                "Mitigeur de douche": {"PU HT": 189, "Total HT": 378},
                "Sous-total salle d’eau": {"Total HT": 1532},
                "Total HT": {"Total HT": 3867},
                "TVA 10 %": {"Total HT": 367.8},
                "TVA 20 %": {"Total HT": 37.8},
                "Total TTC": {"Total HT": 4272.6},
            }
        },
    ),
    G(
        W["X01"],
        "ligne",
        "Ajoute un receveur 90 × 90 dans la salle d’eau, à 265 €, TVA 10 %.",
        [
            A("Miroir éclairant | 1 | u | 189,00 € | 20 % | 189,00 €", "Receveur 90 × 90 | 1 | u | 265,00 € | 10 % | 265,00 €"),
            S("1 498,00 €", "1 763,00 €"),
            S("3 833,00 €", "4 098,00 €"),
            S("364,40 €", "390,90 €"),
            S("4 235,20 €", "4 526,70 €"),
        ],
        formules=[S("| 265,00 € | 10 % | 265,00 €", "| 265,00 € | 10 % | =B14*D14")],
        calcul={
            "Chiffrage": {
                "Receveur 90 × 90": {"Total HT": 265},
                "Sous-total eau chaude": {"Total HT": 2335},
                "Sous-total salle d’eau": {"Total HT": 1763},
                "Total HT": {"Total HT": 4098},
                "TVA 10 %": {"Total HT": 390.9},
                "TVA 20 %": {"Total HT": 37.8},
                "Total TTC": {"Total HT": 4526.7},
            }
        },
    ),
    G(
        W["X01"],
        "colonne",
        "Ajoute une colonne Total TTC à droite.",
        [
            C(
                "Poste | Qté | Unité | PU HT | TVA | Total HT",
                ["Total TTC", "", "2 409,00 €", "159,50 €", "", "", "378,40 €", "146,30 €", "915,20 €", "226,80 €", ""],
            )
        ],
        formules=[
            S("| 2 409,00 €", "| =F5*(1+E5)"),
            S("| 159,50 €", "| =F6*(1+E6)"),
            S("| 378,40 €", "| =F9*(1+E9)"),
            S("| 146,30 €", "| =F10*(1+E10)"),
            S("| 915,20 €", "| =F11*(1+E11)"),
            S("| 226,80 €", "| =F12*(1+E12)"),
        ],
        calcul={"Chiffrage": {"Miroir éclairant": {"Total HT": 189, "Total TTC": 226.8}, "Main-d’œuvre": {"Total TTC": 915.2}, "Total HT": {"Total HT": 3833}}},
    ),
    G(
        W["X01"],
        "retirer",
        "Enlève la dépose du ballon.",
        [
            R("Dépose de l’ancien ballon | 1 | forfait | 145,00 € | 10 % | 145,00 €"),
            S("2 335,00 €", "2 190,00 €"),
            S("3 833,00 €", "3 688,00 €"),
            S("364,40 €", "349,90 €"),
            S("4 235,20 €", "4 075,70 €"),
        ],
        {"reprise": "corriger", "a_retirer": ["Dépose de l’ancien ballon"]},
        calcul={
            "Chiffrage": {
                "Sous-total eau chaude": {"Total HT": 2190},
                "Sous-total salle d’eau": {"Total HT": 1498},
                "Total HT": {"Total HT": 3688},
                "TVA 10 %": {"Total HT": 349.9},
                "Total TTC": {"Total HT": 4075.7},
            }
        },
    ),
    G(
        W["X01"],
        "retirer2",
        "Enlève la dépose du ballon.",
        [
            R("Dépose de l’ancien ballon | 1 | forfait | 145,00 € | 10 % | 145,00 €"),
            S("2 335,00 €", "2 190,00 €"),
            S("3 833,00 €", "3 688,00 €"),
            S("364,40 €", "349,90 €"),
            S("4 235,20 €", "4 075,70 €"),
        ],
        {"reprise": "corriger", "a_retirer": ["Dépose de l’ancien ballon | 1 | forfait | 145,00 € | 10 % | 145,00 €"]},
        calcul={
            "Chiffrage": {
                "Sous-total eau chaude": {"Total HT": 2190},
                "Sous-total salle d’eau": {"Total HT": 1498},
                "Total HT": {"Total HT": 3688},
                "TVA 10 %": {"Total HT": 349.9},
                "Total TTC": {"Total HT": 4075.7},
            }
        },
    ),
    G(W["X01"], "autre", "Le même chiffrage pour M. Corre.", [S("Chiffrage salle d’eau, Mme Le Goff", "Chiffrage salle d’eau, M. Corre")], AUTRE),
    G(W["X01"], "couleur", "Mets-le en vert.", [], COULEUR("vert")),
    G(
        W["X02"],
        "prix",
        "Le croissant passe à 0,95 €.",
        [
            L(
                "Viennoiseries | Croissant | 0,24 € | 0.7 | 0,28 € | 0,52 € | 0,85 € | 0,33 € | 38,8 %",
                "Viennoiseries | Croissant | 0,24 € | 0.7 | 0,28 € | 0,52 € | 0,95 € | 0,43 € | 45,3 %",
            ),
            S("2,57 € | 42,7 %", "2,59 € | 43,6 %"),
        ],
        calcul={
            "Coût de revient": {
                "Croissant": {"Prix HT": 0.95, "Marge": 0.43, "Marge %": 0.43 / 0.95},
                "Moyenne": {"Marge": (0.38 + 1.88 + 1.32 + 0.43 + 0.31 + 7 + 6.8) / 7},
            }
        },
    ),
    G(
        W["X02"],
        "prix2",
        "Le coût horaire est maintenant de 26 €.",
        [S("Coût horaire | 24,00 €", "Coût horaire | 26,00 €")],
        calcul={
            "Coût de revient": {
                "Pain de mie": {"Main-d’œuvre": 2 * 26 / 60, "Marge": 2.9 - 0.78 - 2 * 26 / 60},
                "Pastis quercynois": {"Marge": 16 - 4.4 - 12 * 26 / 60},
            }
        },
    ),
    G(
        W["X02"],
        "ligne",
        "Ajoute la brioche au sucre dans les viennoiseries : 0,42 € de matières, une minute, vendue 1,60 €.",
        [
            A(
                " | Pain au chocolat | 0,31 € | 0.7 | 0,28 € | 0,59 € | 0,90 € | 0,31 € | 34,4 %",
                " | Brioche au sucre | 0,42 € | 1 | 0,40 € | 0,82 € | 1,60 € | 0,78 € | 48,8 %",
            ),
            S("2,57 € | 42,7 %", "2,35 € | 43,5 %"),
        ],
        formules=[S("| 0,42 € | 1 | 0,40 € | 0,82 € | 1,60 € | 0,78 € | 48,8 %", "| 0,42 € | 1 | =D9*$F$1/60 | =C9+E9 | 1,60 € | =G9-F9 | =H9/G9")],
        calcul={
            "Coût de revient": {
                "Brioche au sucre": {"Main-d’œuvre": 0.4, "Coût": 0.82, "Marge": 0.78, "Marge %": 0.78 / 1.6},
                "Moyenne": {"Marge": (0.38 + 1.88 + 1.32 + 0.33 + 0.31 + 0.78 + 7 + 6.8) / 8},
            }
        },
    ),
    G(
        W["X02"],
        "ligne2",
        "Ajoute l’éclair au café dans les pâtisseries : 0,75 € de matières, trois minutes, vendu 2,60 €.",
        [
            A(
                " | Pastis quercynois | 4,40 € | 12 | 4,80 € | 9,20 € | 16,00 € | 6,80 € | 42,5 %",
                " | Éclair au café | 0,75 € | 3 | 1,20 € | 1,95 € | 2,60 € | 0,65 € | 25,0 %",
            ),
            S("2,57 € | 42,7 %", "2,33 € | 40,5 %"),
        ],
        formules=[S("| 0,75 € | 3 | 1,20 € | 1,95 € | 2,60 € | 0,65 € | 25,0 %", "| 0,75 € | 3 | =D11*$F$1/60 | =C11+E11 | 2,60 € | =G11-F11 | =H11/G11")],
        calcul={
            "Coût de revient": {
                "Éclair au café": {"Main-d’œuvre": 1.2, "Marge": 0.65, "Marge %": 0.25},
                "Moyenne": {"Marge": (0.38 + 1.88 + 1.32 + 0.33 + 0.31 + 7 + 6.8 + 0.65) / 8},
            }
        },
    ),
    G(
        W["X02"],
        "colonne",
        "Ajoute à droite le prix TTC, TVA 5,5 %.",
        [
            C(
                "Famille | Produit | Matières | Minutes | Main-d’œuvre | Coût | Prix HT | Marge | Marge %",
                ["Prix TTC", "1,00 €", "4,01 €", "3,06 €", "0,90 €", "0,95 €", "15,30 €", "16,88 €", ""],
            )
        ],
        formules=[
            S("| 1,00 €\n", "| =G4*1.055\n"),
            S("| 4,01 €", "| =G5*1.055"),
            S("| 3,06 €", "| =G6*1.055"),
            S("| 34,4 % | 0,95 €", "| 34,4 % | =G8*1.055"),
            S("| 38,8 % | 0,90 €", "| 38,8 % | =G7*1.055"),
            S("| 15,30 €", "| =G9*1.055"),
            S("| 16,88 €", "| =G10*1.055"),
        ],
        calcul={"Coût de revient": {"Tarte aux pommes": {"Prix TTC": 14.5 * 1.055, "Marge": 7}, "Moyenne": {"Marge": 2.574285}}},
    ),
    G(
        W["X03"],
        "ligne",
        "Ajoute Hugo Serres, lundi et mardi de 8 h à 12 h.",
        [
            A(
                "Mélina Fabre |  |  | 09:00 | 18:00 | 09:00 | 18:00 | 09:00 | 18:00 | 09:00 | 18:00 | 09:00 | 12:00 |  | 39:00",
                "Hugo Serres | 08:00 | 12:00 | 08:00 | 12:00 |  |  |  |  |  |  |  |  |  | 8:00",
            ),
            S("119:00", "127:00"),
        ],
        formules=[S("| 8:00", "| =(C7-B7)+(E7-D7)")],
        calcul={"Semaine 3": {"Hugo Serres": {"Heures": 8 / 24}, "Total atelier": {"Heures": 127 / 24}, "Mélina Fabre": {"Heures": 39 / 24}}},
    ),
    G(
        W["X03"],
        "prix",
        "Corentin finit à 17 h jeudi, pas 16 h.",
        [
            S(
                "Corentin Oliveres | 08:00 | 16:00 | 08:00 | 16:00 |  |  | 08:00 | 16:00 | 08:00 | 16:00 | 09:00 | 12:00 |  | 35:00",
                "Corentin Oliveres | 08:00 | 16:00 | 08:00 | 16:00 |  |  | 08:00 | 17:00 | 08:00 | 16:00 | 09:00 | 12:00 |  | 36:00",
            ),
            S("119:00", "120:00"),
        ],
        calcul={"Semaine 3": {"Corentin Oliveres": {"Heures": 36 / 24}, "Total atelier": {"Heures": 120 / 24}}},
    ),
    G(
        W["X03"],
        "couleur",
        "Surligne la ligne de Mélina en jaune.",
        [],
        {"reprise": "corriger", "a_colorer": [{"colonne": "Mécanicien", "valeur": "Mélina Fabre", "couleur": "jaune", "surligner": True}]},
    ),
    G(
        W["X04"],
        "ligne",
        "Ajoute la facture F-206 de M. Vidal, 980 €, échéance le 20 février, pas payée.",
        [
            L("Total |  |  | 8 335,50 € |  |  |  |  |  | ", "F-206 | M. Vidal | 20/02/2027 | 980,00 € | non |  |  |  |  | "),
            A("F-206 | M. Vidal | 20/02/2027 | 980,00 € | non |  |  |  |  | ", "Total |  |  | 9 315,50 € |  |  |  |  |  | "),
            S("5 525,00 €", "6 505,00 €"),
        ],
        calcul={
            "Janvier": {
                "F-206": {"Montant TTC": 980},
                "Reste à encaisser": {"Montant TTC": 6505},
                "Total": {"Montant TTC": 9315.5},
                "Échafaudages Roc": {"Montant TTC#2": 890},
                "Reste à payer": {"Montant TTC#2": 1036.75},
            }
        },
    ),
    G(
        W["X04"],
        "ligne2",
        "Ajoute à ce que je dois : Quincaillerie Bor, 64,90 €, échéance le 5 février, pas payé.",
        [
            L(
                "F-204 | M. Bonnafous | 2027-02-05 00:00:00 | 410,00 € | non |  | Total |  | 1 549,15 € | ",
                "F-204 | M. Bonnafous | 2027-02-05 00:00:00 | 410,00 € | non |  | Quincaillerie Bor | 05/02/2027 | 64,90 € | non",
            ),
            L(
                "F-205 | Hôtel du Lac | 2027-02-12 00:00:00 | 2 190,00 € | oui |  | Reste à payer |  | 1 036,75 € | ",
                "F-205 | Hôtel du Lac | 2027-02-12 00:00:00 | 2 190,00 € | oui |  | Total |  | 1 614,05 € | ",
            ),
            L("Total |  |  | 8 335,50 € |  |  |  |  |  | ", "Total |  |  | 8 335,50 € |  |  | Reste à payer |  | 1 101,65 € | "),
        ],
        calcul={
            "Janvier": {
                "Quincaillerie Bor": {"Montant TTC#2": 64.9},
                "Reste à payer": {"Montant TTC#2": 1101.65},
                "Reste à encaisser": {"Montant TTC": 5525},
                "F-205": {"Montant TTC": 2190},
            }
        },
    ),
    G(
        W["X04"],
        "ligne3",
        "Ajoute à ce que je dois : Quincaillerie Bor, 64,90 €, échéance le 5 février, pas payé.",
        [
            A(
                "F-203 | École Pasteur | 2027-01-31 00:00:00 | 3 275,00 € | non |  | Carburant Avia | 2027-01-31 00:00:00 | 146,75 € | non",
                " |  |  |  |  |  | Quincaillerie Bor | 05/02/2027 | 64,90 € | non",
            ),
            S("1 549,15 €", "1 614,05 €"),
            S("1 036,75 €", "1 101,65 €"),
        ],
        calcul={
            "Janvier": {
                "Quincaillerie Bor": {"Montant TTC#2": 64.9},
                "Reste à payer": {"Montant TTC#2": 1101.65},
                "Reste à encaisser": {"Montant TTC": 5525},
                "F-205": {"Montant TTC": 2190},
            }
        },
    ),
    G(
        W["X04"],
        "prix",
        "La facture de Bonnafous est de 460 €.",
        [S("| 410,00 €", "| 460,00 €"), S("8 335,50 €", "8 385,50 €"), S("5 525,00 €", "5 575,00 €")],
        calcul={
            "Janvier": {
                "F-204": {"Montant TTC": 460},
                "Total": {"Montant TTC": 8385.5},
                "Reste à encaisser": {"Montant TTC": 5575},
                "Reste à payer": {"Montant TTC#2": 1036.75},
            }
        },
    ),
    G(
        W["X04"],
        "couleur",
        "Mets en rouge les factures pas payées.",
        [],
        {"reprise": "corriger", "a_colorer": [{"colonne": "Payé", "valeur": "non", "couleur": "rouge"}]},
    ),
    G(
        W["X04"],
        "retirer",
        "Enlève la facture de Mme Ricard.",
        [
            L(
                "F-202 | Mme Ricard | 2027-01-15 00:00:00 | 620,50 € | oui |  | Échafaudages Roc | 2027-01-20 00:00:00 | 890,00 € | non",
                "F-203 | École Pasteur | 2027-01-31 00:00:00 | 3 275,00 € | non |  | Échafaudages Roc | 2027-01-20 00:00:00 | 890,00 € | non",
            ),
            L(
                "F-203 | École Pasteur | 2027-01-31 00:00:00 | 3 275,00 € | non |  | Carburant Avia | 2027-01-31 00:00:00 | 146,75 € | non",
                "F-204 | M. Bonnafous | 2027-02-05 00:00:00 | 410,00 € | non |  | Carburant Avia | 2027-01-31 00:00:00 | 146,75 € | non",
            ),
            L(
                "F-204 | M. Bonnafous | 2027-02-05 00:00:00 | 410,00 € | non |  | Total |  | 1 549,15 € | ",
                "F-205 | Hôtel du Lac | 2027-02-12 00:00:00 | 2 190,00 € | oui |  | Total |  | 1 549,15 € | ",
            ),
            L(
                "F-205 | Hôtel du Lac | 2027-02-12 00:00:00 | 2 190,00 € | oui |  | Reste à payer |  | 1 036,75 € | ",
                "Total |  |  | 7 715,00 € |  |  | Reste à payer |  | 1 036,75 € | ",
            ),
            R("Total |  |  | 8 335,50 € |  |  |  |  |  | "),
        ],
        {"reprise": "corriger", "a_retirer": ["F-202 Mme Ricard"]},
        calcul={
            "Janvier": {
                "Total": {"Montant TTC": 7715},
                "Reste à encaisser": {"Montant TTC": 5525},
                "Reste à payer": {"Montant TTC#2": 1036.75},
                "Échafaudages Roc": {"Montant TTC#2": 890},
            }
        },
    ),
    G(
        W["X05"],
        "prix",
        "La Grange passe à 125 € la nuit.",
        [L("La Grange | 118,00 €", "La Grange | 125,00 €")],
        calcul={
            "Réservations": {"Famille Audouin": {"Prix la nuit": 125, "Total": 920}},
            "Bilan": {"La Grange": {"Recette": 16 * 125 + 135}, "Total": {"Recette": 16 * 125 + 135 + 297 + 189}},
        },
    ),
    G(
        W["X05"],
        "ligne",
        "Ajoute Julie Mercadier, trois nuits au Lavoir à partir du 20 mars, 06 11 00 00 06.",
        [
            A(
                "2027-03-13 00:00:00 | Famille Nadal | La Grange | 4 | 118,00 € | 45,00 € | 517,00 € | 0611000005",
                "20/03/2027 | Julie Mercadier | Le Lavoir | 3 | 72,00 € | 45,00 € | 261,00 € | 0611000006",
            ),
            S("Le Lavoir | 2 | 189,00 €", "Le Lavoir | 5 | 450,00 €"),
            S("Total | 21 | 2 509,00 €", "Total | 24 | 2 770,00 €"),
        ],
        formules=[S("| 3 | 72,00 € | 45,00 € | 261,00 € |", "| 3 | =VLOOKUP(C7,Tarifs!$A$2:$B$4,2,FALSE) | =menage | =D7*E7+F7 |")],
        calcul={
            "Réservations": {"Julie Mercadier": {"Prix la nuit": 72, "Ménage": 45, "Total": 261}},
            "Bilan": {"Le Lavoir": {"Nuits": 5, "Recette": 450}, "Total": {"Nuits": 24, "Recette": 2770}},
        },
    ),
    G(
        W["X05"],
        "offre",
        "J’ouvre un quatrième logement, Le Grenier, à 95 € la nuit : ajoute-le aux tarifs et au bilan.",
        [A("Le Lavoir | 72,00 €", "Le Grenier | 95,00 €"), A("Le Lavoir | 2 | 189,00 €", "Le Grenier | 0 | 0,00 €")],
        formules=[
            S(
                "Le Grenier | 0 | 0,00 €",
                "Le Grenier | =SUMIF(Réservations!$C$2:$C$6,A5,Réservations!$D$2:$D$6) | =SUMIF(Réservations!$C$2:$C$6,A5,Réservations!$G$2:$G$6)",
            )
        ],
        calcul={
            "Tarifs": {"Le Grenier": {"Prix la nuit": 95}, "Ménage": {"Prix la nuit": 45}},
            "Bilan": {"Le Grenier": {"Nuits": 0, "Recette": 0}, "Total": {"Nuits": 21, "Recette": 2509}},
            "Réservations": {"Inès Carrère": {"Total": 189}},
        },
    ),
    G(
        W["X06"],
        "ligne",
        "Ajoute le ruban satin, référence RUB-06, 40 pièces à 1,20 €, seuil 15.",
        [
            A("VAS-05 | Vase verre 25 cm | 31 | 5,50 € | 170,50 € | 10", "RUB-06 | Ruban satin | 40 | 1,20 € | 48,00 € | 15"),
            S("Total |  | 93 |  | 552,60 € | ", "Total |  | 133 |  | 600,60 € | "),
        ],
        formules=[S("| 40 | 1,20 € | 48,00 € | 15", "| 40 | 1,20 € | =C9*D9 | 15")],
        calcul={"Stock": {"RUB-06": {"Valeur": 48}, "Total": {"Quantité": 133, "Valeur": 600.6}}},
    ),
    G(
        W["X06"],
        "prix",
        "La pivoine est à 10,40 € l’achat.",
        [
            L("PIV-01 | Pivoine, botte de 5 | 14 | 9,80 € | 137,20 € | 6", "PIV-01 | Pivoine, botte de 5 | 14 | 10,40 € | 145,60 € | 6"),
            S("552,60 €", "561,00 €"),
        ],
        calcul={"Stock": {"PIV-01": {"Prix achat": 10.4, "Valeur": 145.6}, "Total": {"Valeur": 561}}},
    ),
    G(
        W["X06"],
        "colonne",
        "Ajoute une colonne Fournisseur à droite : Rungis partout, Verrerie Sud pour le vase.",
        [C("Référence | Article | Quantité | Prix achat | Valeur | Seuil", ["Fournisseur", "Rungis", "Rungis", "Rungis", "Rungis", "Verrerie Sud", ""])],
        calcul={"Stock": {"Total": {"Quantité": 93, "Valeur": 552.6}}},
    ),
    G(
        W["X07"],
        "colonne",
        "Ajoute juillet : 2 610 pour la gare, 2 655 pour le médical, 1 380 en ville, 1 620 de mariages.",
        [
            L("Course | Jan | Fév | Mar | Avr | Mai | Juin | Total | Part", "Course | Jan | Fév | Mar | Avr | Mai | Juin | Juil | Total | Part"),
            S("| 2 540 € | 12 585 € | 33,4 %", "| 2 540 € | 2 610 € | 15 195 € | 33,1 %"),
            S("| 2 700 € | 15 750 € | 41,8 %", "| 2 700 € | 2 655 € | 18 405 € | 40,1 %"),
            S("| 1 310 € | 6 440 € | 17,1 %", "| 1 310 € | 1 380 € | 7 820 € | 17,0 %"),
            S("| 1 440 € | 2 880 € | 7,6 %", "| 1 440 € | 1 620 € | 4 500 € | 9,8 %"),
            S("| 7 990 € | 37 655 € | 100,0 %", "| 7 990 € | 8 265 € | 45 920 € | 100,0 %"),
            S("Moyenne par mois |  |  |  |  |  |  | 6 276 € | ", "Moyenne par mois |  |  |  |  |  |  |  | 6 560 € | "),
            S("Taxi Lorenzi, recettes 2026 |", "Taxi Lorenzi, recettes 2026 |  |"),
            ("VIDE", " |  |  |  |  |  |  |  | ", " |  |  |  |  |  |  |  |  | "),
        ],
        calcul={
            "Recettes 2026": {
                "Gare et aéroport": {"Juil": 2610, "Total": 15195, "Part": 15195 / 45920},
                "Total": {"Juil": 8265, "Total": 45920},
                "Moyenne par mois": {"Total": 6560},
            }
        },
    ),
    G(
        W["X07"],
        "ligne",
        "Ajoute une ligne Colis avant les mariages : 120, 140, 95, 160, 210, 230.",
        [
            A(
                "Ville | 940 € | 870 € | 1 010 € | 1 080 € | 1 230 € | 1 310 € | 6 440 € | 17,1 %",
                "Colis | 120 € | 140 € | 95 € | 160 € | 210 € | 230 € | 955 € | 2,5 %",
            ),
            S(
                "Total | 5 410 € | 5 270 € | 5 715 € | 6 140 € | 7 130 € | 7 990 € | 37 655 €",
                "Total | 5 530 € | 5 410 € | 5 810 € | 6 300 € | 7 340 € | 8 220 € | 38 610 €",
            ),
            S("6 276 €", "6 435 €"),
        ],
        formules=[S("| 230 € | 955 € | 2,5 %", "| 230 € | =SUM(B7:G7) | =H7/$H$9")],
        calcul={
            "Recettes 2026": {
                "Colis": {"Total": 955, "Part": 955 / 38610},
                "Total": {"Jan": 5530, "Juin": 8220, "Total": 38610, "Part": 1},
                "Moyenne par mois": {"Total": 6435},
            }
        },
    ),
    G(
        W["X07"],
        "prix",
        "En mars, les mariages ont fait 260 €, pas zéro.",
        [
            L(
                "Mariages | 0 € | 180 € | 0 € | 360 € | 900 € | 1 440 € | 2 880 € | 7,6 %",
                "Mariages | 0 € | 180 € | 260 € | 360 € | 900 € | 1 440 € | 3 140 € | 8,3 %",
            )
        ],
        calcul={"Recettes 2026": {"Mariages": {"Mar": 260, "Total": 3140}, "Total": {"Mar": 5975, "Total": 37915}}},
    ),
    G(
        W["X08"],
        "ligne",
        "Ajoute deux traverses de 900 sur 80 en chêne, sous les tablettes.",
        [
            L("Sous-total |  |  |  | 5.516 |  |  | Vis et colle | 18,00 €", "Traverse | 2 | 900 | 80 | 0.144 | chêne |  | Vis et colle | 18,00 €"),
            L(" |  |  |  |  |  |  | Total | 111,00 €", "Sous-total |  |  |  | 5.66 |  |  | Total | 111,00 €"),
            A("Sous-total |  |  |  | 5.66 |  |  | Total | 111,00 €", " |  |  |  |  |  |  |  | "),
            S("11.3886", "11.5326"),
            S("13.09689", "13.26249"),
            S("890,59 €", "901,85 €"),
        ],
        formules=[S("| 80 | 0.144 |", "| 80 | =B7*C7*D7/1000000 |")],
        calcul={
            "Débit": {
                "Traverse": {"Surface m²": 0.144},
                "Surface totale": {"Surface m²": 11.5326},
                "Prix du bois": {"Surface m²": 11.5326 * 1.15 * 68},
                "Vis et colle": {"Prix": 18},
                "Coulisses, 3 paires": {"Prix": 57},
            }
        },
    ),
    G(
        W["X08"],
        "ligne2",
        "Ajoute la colle à bois, 12,50 €, dans la quincaillerie.",
        [
            L(" |  |  |  |  |  |  | Total | 111,00 €", " |  |  |  |  |  |  | Colle à bois | 12,50 €"),
            L("Fond | 1 | 2200 | 1850 | 4.07 | peuplier |  |  | ", "Fond | 1 | 2200 | 1850 | 4.07 | peuplier |  | Total | 123,50 €"),
        ],
        calcul={"Débit": {"Colle à bois": {"Prix": 12.5}, "Surface totale": {"Surface m²": 11.3886}, "Fond": {"Surface m²": 4.07}}},
    ),
    G(
        W["X08"],
        "ligne3",
        "Ajoute deux traverses de 900 sur 80 en chêne, sous les tablettes.",
        [
            A("Tablette | 10 | 900 | 300 | 2.7 | chêne |  | Coulisses, 3 paires | 57,00 €", "Traverse | 2 | 900 | 80 | 0.144 | chêne |  |  | "),
            S("5.516", "5.66"),
            S("11.3886", "11.5326"),
            S("13.09689", "13.26249"),
            S("890,59 €", "901,85 €"),
        ],
        formules=[S("| 80 | 0.144 |", "| 80 | =B7*C7*D7/1000000 |")],
        calcul={
            "Débit": {
                "Traverse": {"Surface m²": 0.144},
                "Surface totale": {"Surface m²": 11.5326},
                "Prix du bois": {"Surface m²": 11.5326 * 1.15 * 68},
                "Vis et colle": {"Prix": 18},
                "Coulisses, 3 paires": {"Prix": 57},
            }
        },
    ),
    G(
        W["X08"],
        "prix",
        "Les charnières coûtent 39 €.",
        [S("Charnières, 8 | 36,00 €", "Charnières, 8 | 39,00 €"), S("Total | 111,00 €", "Total | 114,00 €")],
        calcul={"Débit": {"Charnières, 8": {"Prix": 39}, "Surface totale": {"Surface m²": 11.3886}}},
    ),
    G(
        W["X09"],
        "prix",
        "Le pain d’épices est à 6,50 €.",
        [L("03/01/2027 | Pain d’épices | 9 | 6,00 | 54,00", "03/01/2027 | Pain d’épices | 9 | 6,50 | 58,50")],
    ),
    G(
        W["X09"],
        "ligne",
        "Ajoute la vente du 4 : cinq pots de gelée royale à 24 €.",
        [A("03/01/2027 | Bougie en cire | 4 | 7,90 | 31,60", "04/01/2027 | Gelée royale | 5 | 24,00 | 120,00")],
    ),
    # --- PowerPoint -----------------------------------------------------------------
    G(W["P01"], "prix", "La finition huilée passe à 650 €.", [S("620 €", "650 €")]),
    G(
        W["P01"],
        "offre",
        "Ajoute une quatrième finition, Cérusée, 890 € : veines blanchies, vernis mat.",
        [A("Garantie cinq ans", "Cérusée", "890 €", "Veines blanchies", "Vernis mat")],
    ),
    G(
        W["P01"],
        "retirer",
        "Enlève la dernière diapo.",
        [("D", 3)],
        {"reprise": "corriger", "a_retirer": ["On en parle ? Aurore Lescure, 05 65 00 77 88 aurore@exemple.invalid"]},
    ),
    G(W["P01"], "couleur", "Mets-la dans les verts.", [], COULEUR("vert")),
    G(W["P01"], "gros", "Écris plus gros, on ne voit rien au fond.", [], GROS),
    G(W["P02"], "prix", "La visite conseil passe à 190 €.", [S("180 €", "190 €")]),
    G(W["P02"], "ligne", "Ajoute la décoration dans le calendrier : une semaine, 640 €.", [A("Chantier⇥2 mois⇥2 700 €", "Décoration⇥1 semaine⇥640 €")]),
    G(W["P02"], "ligne2", "Ajoute « Une liste d’achats : 90 € » à ce que je fais.", [A("Le suivi du chantier : 9 % des travaux", "Une liste d’achats : 90 €")]),
    G(
        W["P02"],
        "retirer",
        "Enlève la diapositive avant après.",
        [("D", 3)],
        {"reprise": "corriger", "a_retirer": ["Avant, après", "Cuisine de 1974, fermée", "Cuisine ouverte, 14 m²"]},
    ),
    G(W["P03"], "prix", "Le Moulin passe à 820 € en haute saison, corrige le total.", [S("790 €", "820 €"), S("2 330 €", "2 360 €")]),
    G(
        W["P03"],
        "ligne",
        "Ajoute La Bergerie : 390, 510 et 690 €, avant le total, et refais-le.",
        [A("Le Cabanon⇥310 €⇥420 €⇥560 €", "La Bergerie⇥390 €⇥510 €⇥690 €"), S("1 300 €⇥1 730 €⇥2 330 €", "1 690 €⇥2 240 €⇥3 020 €")],
    ),
    G(W["P03"], "autre", "La même pour le Mas des Oliviers, à Nyons.", [S("Le Mas des Cigales, Uzès", "Le Mas des Oliviers, Nyons")], AUTRE),
    G(W["P04"], "prix", "Le Gourmand passe à 56 €.", [S("54 €", "56 €")]),
    G(
        W["P04"],
        "offre",
        "Ajoute un cinquième panier, Le Végétarien, 35 € : tapenades, terrine de légumes, fromages.",
        [S("Quatre paniers à offrir", "Cinq paniers à offrir"), A("98 €", "5", "Le Végétarien", "Tapenades, terrine de légumes, fromages", "35 €")],
    ),
    G(
        W["P04"],
        "retirer",
        "Retire Le Familial, on ne le fait plus.",
        [S("Quatre paniers à offrir", "Trois paniers à offrir"), R("3", "Le Familial", "Terrines, rillettes, boudin blanc", "46 €"), L("4", "3")],
        {"reprise": "corriger", "a_retirer": ["Le Familial", "Terrines, rillettes, boudin blanc", "46 €"]},
    ),
    G(W["P05"], "prix", "Le costume est à 18,50 €.", [S("17,50 €", "18,50 €")]),
    G(W["P05"], "offre", "Ajoute les rideaux, 12 € le mètre, lavés et reposés.", [A("29 €", "Rideaux", "lavés et reposés, le mètre", "12 €")]),
    G(W["P05"], "couleur", "Mets-la en bordeaux.", [], COULEUR("bordeaux")),
    G(W["P06"], "prix", "L’extension est à 54 500 €.", [S("52 000 €", "54 500 €")]),
    G(
        W["P06"],
        "offre",
        "Ajoute une cinquième étape, Garantie, dix ans : on revient si besoin.",
        [S("Votre extension en quatre étapes", "Votre extension en cinq étapes"), A("Remise des clés", "Garantie", "5", "10 ans", "On revient si besoin")],
    ),
    G(W["P06"], "retirer", "Enlève la diapo du budget.", [("D", 3)], {"reprise": "corriger", "a_retirer": ["Où va votre budget"]}),
    G(W["P07"], "prix", "Le soin hydratant passe à 65 €.", [S("62 €", "65 €")]),
    G(W["P07"], "ligne", "Ajoute un soin homme, 45 min, 45 €, dans le visage.", [A("Gommage, 30 min⇥29 €", "Soin homme, 45 min⇥45 €")]),
    G(
        W["P07"],
        "offre",
        "Ajoute un quatrième cadeau, Duo, 180 €, valable un an.",
        [S("Trois cadeaux à offrir", "Quatre cadeaux à offrir"), ("FIN", 3, "180 €", "Duo", "bon valable un an")],
    ),
]
